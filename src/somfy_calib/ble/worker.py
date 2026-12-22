"""The asyncio ↔ Qt bridge: a dedicated BLE thread owning its own event loop.

See docs/DESIGN.md for why this was chosen over ``qasync``. In short: Bleak's CoreBluetooth
callbacks can block for hundreds of milliseconds and the config-file flow deliberately
sleeps 1.8 s between steps. On a shared loop every one of those is a frozen window.

The contract is deliberately narrow. The GUI calls :meth:`BleWorker.submit` with a factory
that produces a coroutine, and observes Qt signals. Signals are queued across threads
automatically, so every handler runs on the GUI thread with no manual marshalling.

**The thread is a plain ``threading.Thread``, not a ``QThread``**, and that is deliberate.
``QThread`` exists to run a *Qt* event loop; this one runs an asyncio loop instead, so
``QThread.run`` had to be replaced wholesale and ``quit()`` was a documented no-op. It
contributed nothing but a hazard: destroying a ``QThread`` whose thread is still running
aborts the process, and the obvious escapes make things worse — ``terminate()`` is
``pthread_cancel``, which on a CPython thread can leave the GIL held and deadlock the whole
interpreter.

A daemon ``threading.Thread`` removes that failure class structurally: there is no C++
object to destroy, and the interpreter reaps daemon threads at exit without warning or
ceremony. Qt signals still queue correctly — queuing depends on the *receiver's* thread
affinity, not on the emitter being a ``QThread``.
"""

from __future__ import annotations

import asyncio
import logging
import threading
import traceback
from collections.abc import Awaitable, Callable
from functools import partial
from typing import Any

from PySide6.QtCore import QObject, Signal, SignalInstance
from shiboken6 import isValid

from .client import ConnectionState, LogEntry, LogLevel, SomfyClient
from .transport import BleakTransport

log = logging.getLogger(__name__)

TaskFactory = Callable[[SomfyClient], Awaitable[Any]]

#: How long the loop thread will wait for cancelled tasks to unwind before closing anyway.
#: Bounded on purpose: an unbounded drain turns a task that swallows ``CancelledError``
#: (or a Bleak teardown that never completes) into a thread that never exits.
TEARDOWN_GRACE_SECONDS = 1.0


class BleWorker(QObject):
    """Runs BLE work on a private thread and reports back through Qt signals.

    Signals
    -------
    log_entry
        One line of activity for the console panel.
    task_finished
        ``(task_name, result)`` — a submitted task completed.
    task_failed
        ``(task_name, message)`` — a submitted task raised.
    state_changed
        The connection state machine advanced.
    busy_changed
        True while any task is in flight, so the GUI can show progress and prevent
        overlapping BLE operations.
    disconnected
        The motor dropped the link without being asked to.
    """

    log_entry = Signal(object)
    task_finished = Signal(str, object)
    task_failed = Signal(str, str)
    state_changed = Signal(object)
    busy_changed = Signal(bool)
    disconnected = Signal()

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        # daemon=True: if anything ever wedges this thread, the interpreter reaps it at
        # exit instead of the process aborting.
        self._thread = threading.Thread(target=self._run_loop, name="somfy-ble", daemon=True)
        self._loop_ready = threading.Event()
        self._loop: asyncio.AbstractEventLoop | None = None
        self._transport = BleakTransport(on_disconnect=self._on_transport_disconnect)
        self._client = SomfyClient(self._transport, log_sink=self._emit_log, state_listener=self._publish_state)
        self._pending = 0
        self._loop_started = False
        self._shutting_down = False
        # Snapshot of the client's state, refreshed on the BLE thread and read by the GUI.
        # The GUI must never read SomfyClient.state directly: that property reaches
        # BleakClient.is_connected, which on macOS sends a message to a CBPeripheral owned
        # by another thread. CoreBluetooth offers no thread-safety guarantee there.
        self._state: ConnectionState = ConnectionState.DISCONNECTED
        self._auth_confirmed = False
        self._in_flight_interruptible = True
        self._stopping = False

    # ─── Lifecycle ──────────────────────────────────────────────────────────

    def start(self) -> None:
        """Start the BLE thread and its event loop. Idempotent."""
        if self._loop_started:
            return
        self._loop_started = True
        self._thread.start()
        # Block briefly until the loop exists, so a shutdown() arriving immediately after
        # start() cannot see `_loop is None` and skip the teardown entirely.
        if not self._loop_ready.wait(timeout=5.0):  # pragma: no cover - defensive
            log.warning("BLE event loop did not start within 5s")

    def _run_loop(self) -> None:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        self._loop = loop
        self._loop_ready.set()
        try:
            loop.run_forever()
        finally:
            try:
                # Give in-flight coroutines a chance to unwind so the radio is released —
                # but only a bounded one. An unbounded wait here is what turns a task that
                # swallows CancelledError (or a Bleak teardown that never completes) into a
                # thread that never exits.
                #
                # Order matters and is the whole point: **wait first, cancel second.**
                # shutdown() has already cancelled these tasks, and they are unwinding
                # through `finally` blocks that send the config-file CLOSE. Cancelling them
                # again here — which this used to do first — lands a second cancellation on
                # that CLOSE and kills it. `asyncio.shield` does not help: this loop
                # enumerates every task by identity, shielded ones included.
                #
                # Waiting first costs nothing, because tasks cancelled by shutdown() unwind
                # immediately; the second cancel is only for anything that ignored the first.
                pending = asyncio.all_tasks(loop)
                if pending:
                    loop.run_until_complete(asyncio.wait(pending, timeout=TEARDOWN_GRACE_SECONDS))
                    stragglers = [task for task in pending if not task.done()]
                    for task in stragglers:
                        task.cancel()
                    if stragglers:
                        loop.run_until_complete(asyncio.wait(stragglers, timeout=0.2))
            except Exception as exc:  # noqa: BLE001 - teardown must not prevent the exit
                log.debug("error draining BLE tasks: %s", exc)
            finally:
                loop.close()
                self._loop = None

    def shutdown(self, timeout_ms: int = 2000) -> None:
        """Disconnect cleanly and stop the thread. Safe to call more than once.

        In-flight work is cancelled *before* the disconnect is submitted. Without that, a
        quit during a config-file write would interleave a disconnect with the WriteData
        sequence — exactly the overlap :meth:`submit`'s single-in-flight rule exists to
        prevent, arriving through the one door that bypassed it.

        If the thread does not join in time it is simply left alone. It is a daemon thread,
        so the interpreter reaps it at exit; there is nothing to force and nothing to leak.
        """
        if not self._thread.is_alive():
            return
        self._shutting_down = True

        loop = self._loop
        if loop is None:  # pragma: no cover - start() blocks until _loop is set
            return

        if self._pending:
            log.debug("cancelling %d in-flight BLE task(s) before shutdown", self._pending)
            # Queued *before* the disconnect is submitted, and the ordering is load-bearing:
            # call_soon_threadsafe is FIFO, so the cancellation runs first and cannot cancel
            # the disconnect it is making room for. Do not reorder these two.
            loop.call_soon_threadsafe(self._cancel_running_tasks)

        try:
            future = asyncio.run_coroutine_threadsafe(self._client.disconnect(), loop)
            future.result(timeout=timeout_ms / 1000)
        except Exception as exc:  # noqa: BLE001 - shutdown must never raise
            log.debug("error during BLE shutdown: %s", exc)

        # Guarded: two threads calling shutdown() concurrently both captured `loop` above,
        # and the first to finish lets _run_loop close it — leaving the straggler to call
        # into a closed loop. The docstring promises this method is safe to call more than
        # once, so it has to be true concurrently too, not just sequentially.
        try:
            if not loop.is_closed():
                loop.call_soon_threadsafe(loop.stop)
        except RuntimeError as exc:  # closed between the check and the call
            log.debug("event loop already closed during shutdown: %s", exc)

        # Deliberately a shorter budget than the disconnect above: the two are sequential
        # and both block the GUI thread, so a generous pair adds up to a window that takes
        # seconds to disappear from the Dock.
        self._thread.join(timeout=min(timeout_ms, 2000) / 1000)
        if self._thread.is_alive():  # pragma: no cover - unreachable in normal operation
            log.warning("BLE thread did not stop; leaving it to be reaped at exit")

    def confirm_authentication(self) -> None:
        """Record that the user saw the motor jog. Called from the GUI thread.

        Touches only plain Python attributes on the client — never the transport — so it
        is safe off the BLE thread.
        """
        self._client.confirm_authentication()
        self._auth_confirmed = True

    def _cancel_running_tasks(self) -> None:
        """Cancel every task on the BLE loop. Runs on the BLE thread.

        Invoked via ``call_soon_threadsafe`` as a plain callback rather than as a task, so
        there is no current task to exclude.
        """
        for task in asyncio.all_tasks():
            task.cancel()

    # ─── Accessors ──────────────────────────────────────────────────────────

    @property
    def client(self) -> SomfyClient:
        """The motor client. Read state from it; never await it on the GUI thread."""
        return self._client

    @property
    def is_busy(self) -> bool:
        return self._pending > 0

    @property
    def in_flight_is_interruptible(self) -> bool:
        """False while an operation is running that should not be cancelled casually."""
        return self._pending == 0 or self._in_flight_interruptible

    @property
    def state(self) -> ConnectionState:
        """Last known connection state. Safe to read from the GUI thread."""
        return self._state

    @property
    def auth_confirmed(self) -> bool:
        """Whether Identify has confirmed the PIN. Safe to read from the GUI thread."""
        return self._auth_confirmed

    def refresh_state_snapshot(self) -> None:
        """Re-read the client's state and notify the GUI. Must be called from the BLE thread."""
        self._state = self._client.state
        self._auth_confirmed = self._client.auth_confirmed

    def _publish_state(self) -> None:
        """Refresh the snapshot and emit it. Used for intermediate states like CONNECTING,
        which would otherwise never be observable — the snapshot is only refreshed when a
        task *finishes*, so a transient state set during one is invisible."""
        self.refresh_state_snapshot()
        self._emit(self.state_changed, self._state)

    # ─── Task submission ────────────────────────────────────────────────────

    def submit(self, name: str, factory: TaskFactory, interruptible: bool = True) -> bool:
        """Schedule ``factory(client)`` on the BLE loop. Returns False if it was rejected.

        A task is rejected when the worker is not running, or when another task is already
        in flight — BLE operations on one connection must not overlap, and letting a second
        one start would interleave writes on the shared WriteData channel.

        ``interruptible=False`` marks a task that must not be cancelled casually. Cancelling
        a jog or a read costs nothing; cancelling a multi-step config *write* can leave the
        motor with a committed-but-unclosed configuration file, which neither a link
        teardown nor a power cycle necessarily repairs. The GUI consults
        :attr:`in_flight_is_interruptible` before quitting.
        """
        loop = self._loop
        if loop is None or self._shutting_down:
            self._emit_log(LogEntry(LogLevel.ERROR, "BLE worker is not running"))
            return False
        if self._pending:
            self._emit_log(
                LogEntry(LogLevel.WARN, f"Busy — '{name}' was not started", "Wait for the current operation.")
            )
            return False

        self._in_flight_interruptible = interruptible
        self._set_busy(1)
        asyncio.run_coroutine_threadsafe(self._run_task(name, factory), loop)
        return True

    def submit_stop(self) -> None:
        """Send STOP now, even while another task is in flight.

        Everything else waits its turn, but a STOP refused as "busy" leaves the blind moving.
        Overlapping is safe here: it is one write to a characteristic nothing else uses.
        """
        loop = self._loop
        if loop is None or self._shutting_down:
            self._emit_log(LogEntry(LogLevel.ERROR, "BLE worker is not running"))
            return
        asyncio.run_coroutine_threadsafe(self._run_stop(), loop)

    async def _run_stop(self) -> None:
        if self._stopping:
            return  # one is already on its way; two writes to one characteristic would clash
        self._stopping = True
        try:
            await self._client.stop()
        except Exception as exc:  # noqa: BLE001 - every failure becomes a signal, never a crash
            self._emit_log(LogEntry(LogLevel.ERROR, "STOP failed — the blind may still be moving", str(exc)))
            self._emit(self.task_failed, "stop", str(exc))
        finally:
            self._stopping = False

    async def _run_task(self, name: str, factory: TaskFactory) -> None:
        report: Callable[[], None] | None = None
        try:
            result = await factory(self._client)
        except Exception as exc:  # noqa: BLE001 - every failure becomes a signal, never a crash
            log.debug("task %s failed:\n%s", name, traceback.format_exc())
            message = str(exc)
            self._emit_log(LogEntry(LogLevel.ERROR, f"{name} failed", message))
            report = partial(self._emit, self.task_failed, name, message)
        else:
            report = partial(self._emit, self.task_finished, name, result)
        finally:
            # Free the slot *before* reporting. The GUI answers a finished jog by submitting
            # the next one, and it can do so before this coroutine runs another line — which
            # used to be rejected as busy, ending a held button at random.
            self._in_flight_interruptible = True
            self.refresh_state_snapshot()
            self._set_busy(-1)
            if report is not None:
                report()
            self._emit(self.state_changed, self._state)

    def _set_busy(self, delta: int) -> None:
        was_busy = self._pending > 0
        self._pending = max(0, self._pending + delta)
        if (self._pending > 0) != was_busy:
            self._emit(self.busy_changed, self._pending > 0)

    def _emit(self, signal: SignalInstance, *args: Any) -> None:
        """Emit a signal, unless this object has already been destroyed.

        A task unwinding on the BLE thread can outlive the worker during teardown, and Qt
        raises RuntimeError if you emit from a deleted object.

        The check is deliberately ``isValid`` rather than ``except RuntimeError``. Emits
        from :meth:`submit` happen on the *GUI* thread and are therefore direct
        connections, running the entire slot subtree — progress bar, stepper, every section
        and nav icon — inline. A blanket except would silently discard genuine GUI bugs
        raised anywhere in that subtree.
        """
        if not isValid(self):  # pragma: no cover - only during teardown races
            return
        signal.emit(*args)

    # ─── Callbacks from the BLE thread ──────────────────────────────────────

    def _emit_log(self, entry: LogEntry) -> None:
        self._emit(self.log_entry, entry)

    def _on_transport_disconnect(self) -> None:
        self._client.note_disconnected()
        self.refresh_state_snapshot()
        self._emit_log(LogEntry(LogLevel.WARN, "BLE connection lost"))
        self._emit(self.disconnected)
        self._emit(self.state_changed, ConnectionState.DISCONNECTED)


__all__ = ["BleWorker", "TaskFactory"]
