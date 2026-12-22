"""High-level Somfy motor client.

Sequences the multi-step operations (config-file read/write, the info sweep) on top of a
:class:`~somfy_calib.ble.transport.Transport`. Knows nothing about Qt and imports no BLE
library, so it can be driven end-to-end by a fake transport in tests.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from enum import Enum, auto

from ..protocol import commands as cmd
from ..protocol.config_files import (
    CONFIG_FILES,
    STATUS_POLL_ATTEMPTS,
    STATUS_POLL_DELAY_SECONDS,
    STEP_DELAY_SECONDS,
    ConfigFile,
    ConfigFileContents,
    FileMode,
    decode_config_file,
    encode_close,
    encode_open,
    encode_read,
    encode_write,
    is_status_success,
)
from ..protocol.device_info import DeviceInfo, build_device_info
from ..protocol.scanning import ScanResult, filter_results
from ..protocol.uuids import (
    CHAR_AUTH,
    CHAR_BATTERY_LEVEL,
    CHAR_BATTERY_POWER_STATE,
    CHAR_DEVICE_NAME,
    CHAR_FILE_STATUS,
    CHAR_FIRMWARE_VERSION,
    CHAR_HW_REVISION,
    CHAR_MANUFACTURER,
    CHAR_PNP_ID,
    CHAR_SW_REVISION,
    CHAR_WRITEDATA,
    CHAR_ZIGBEE_CHANNEL,
    CHAR_ZIGBEE_EUI64,
    CHAR_ZIGBEE_INSTALL_CODE,
    CHAR_ZIGBEE_PAN_ID,
    CHAR_ZIGBEE_ROLE,
    Confidence,
    describe_uuid,
)
from .transport import BleError, CharacteristicRecord, NotConnectedError, Transport

#: The order the reference's ``cmdInfo`` reads device information in (lines 1019-1154),
#: reproduced exactly. HW and SW revision come *before* manufacturer — an earlier version
#: of this list quietly reordered them while claiming to match.
INFO_READ_ORDER: tuple[str, ...] = (
    CHAR_DEVICE_NAME,
    CHAR_HW_REVISION,
    CHAR_SW_REVISION,
    CHAR_MANUFACTURER,
    CHAR_PNP_ID,
    CHAR_BATTERY_LEVEL,
    CHAR_BATTERY_POWER_STATE,
    CHAR_ZIGBEE_CHANNEL,
    CHAR_ZIGBEE_PAN_ID,
    CHAR_ZIGBEE_EUI64,
    CHAR_ZIGBEE_INSTALL_CODE,
    CHAR_FIRMWARE_VERSION,
)

#: Read in addition to the reference's sweep. ``cmdInfo`` never reads the Zigbee role
#: (``00020004``); the reference only lists it as a guess (line 47). It is included here
#: because it is free — a failed read is skipped — and knowing whether a motor reports
#: itself as coordinator is directly relevant to the "new motors are their own coordinator"
#: problem the Zigbee walkthrough exists for.
EXTRA_INFO_READS: tuple[str, ...] = (CHAR_ZIGBEE_ROLE,)


class LogLevel(Enum):
    """Severity of a line in the activity log."""

    INFO = auto()
    TX = auto()
    RX = auto()
    OK = auto()
    WARN = auto()
    ERROR = auto()


@dataclass(frozen=True)
class LogEntry:
    """One line of BLE activity, structured so the GUI can filter and colourise it."""

    level: LogLevel
    message: str
    detail: str = ""


LogSink = Callable[[LogEntry], None]


class ConnectionState(Enum):
    """The app's connection state machine.

    ``AUTHENTICATED`` deliberately means *the PIN write succeeded*, not *the PIN was
    correct* — the motor returns nothing from the auth write, so correctness can only be
    established by running Identify and seeing the motor jog. The GUI reflects that
    distinction rather than claiming more than it knows.
    """

    DISCONNECTED = auto()
    CONNECTING = auto()
    CONNECTED = auto()
    AUTHENTICATED = auto()


class SomfyClient:
    """Drives a Somfy Sonesse2 motor over an abstract BLE transport."""

    def __init__(
        self,
        transport: Transport,
        log_sink: LogSink | None = None,
        state_listener: Callable[[], None] | None = None,
    ) -> None:
        self._transport = transport
        self._log_sink = log_sink
        #: Called on the BLE thread whenever a *transient* state is entered, so the UI can
        #: observe states that do not coincide with a task completing.
        self._state_listener = state_listener
        self._state = ConnectionState.DISCONNECTED
        self._auth_confirmed = False

    # ─── State ──────────────────────────────────────────────────────────────

    @property
    def state(self) -> ConnectionState:
        if not self._transport.is_connected and self._state is not ConnectionState.CONNECTING:
            return ConnectionState.DISCONNECTED
        return self._state

    @property
    def is_authenticated(self) -> bool:
        return self.state is ConnectionState.AUTHENTICATED

    @property
    def auth_confirmed(self) -> bool:
        """True once Identify has been used to confirm the PIN actually took effect."""
        return self._auth_confirmed

    @property
    def address(self) -> str | None:
        return self._transport.address

    def note_disconnected(self) -> None:
        """Reset state after an unsolicited disconnect."""
        self._state = ConnectionState.DISCONNECTED
        self._auth_confirmed = False

    # ─── Logging ────────────────────────────────────────────────────────────

    def _log(self, level: LogLevel, message: str, detail: str = "") -> None:
        if self._log_sink is not None:
            self._log_sink(LogEntry(level, message, detail))

    def _log_command(self, command: cmd.Command) -> None:
        marker = "  [EXPERIMENTAL]" if command.confidence.is_experimental else ""
        # The auth payload is the PIN, and people paste this log into bug reports.
        payload = "(PIN hidden)" if command.uuid == CHAR_AUTH else command.payload.hex(" ").upper() or "(empty)"
        self._log(
            LogLevel.TX,
            f"{command.uuid[:8]}  {payload}",
            f"{command.description}{marker}",
        )

    # ─── Scan / connect ─────────────────────────────────────────────────────

    async def scan(self, duration: float = 6.0, somfy_only: bool = True) -> list[ScanResult]:
        """Scan for devices, optionally keeping only likely Somfy motors."""
        filtered, _total = await self.scan_with_total(duration, somfy_only)
        return filtered

    async def scan_with_total(self, duration: float = 6.0, somfy_only: bool = True) -> tuple[list[ScanResult], int]:
        """Scan, returning both the filtered results and the unfiltered device count.

        The GUI needs the total to say "3 of 24 devices shown". It previously obtained that
        by calling the transport directly, which silently bypassed all of this method's
        logging — leaving the activity log blank for the entire duration of a scan, in an
        app whose whole premise is that the log is the primary feedback channel.
        """
        self._log(LogLevel.INFO, f"Scanning for {duration:.0f}s…")
        results = await self._transport.scan(duration)
        filtered = filter_results(results, somfy_only)
        suffix = " (filtered to likely Somfy motors)" if somfy_only else ""
        self._log(LogLevel.OK, f"Found {len(filtered)} of {len(results)} devices{suffix}")
        return filtered, len(results)

    async def connect(self, address: str, timeout: float = 20.0) -> None:
        self._state = ConnectionState.CONNECTING
        self._auth_confirmed = False
        # Announce the transient state: the worker only refreshes its snapshot when a task
        # *finishes*, so without this CONNECTING is never observable by the UI.
        if self._state_listener is not None:
            self._state_listener()
        self._log(LogLevel.INFO, f"Connecting to {address}…")
        try:
            await self._transport.connect(address, timeout)
        except BleError:
            self._state = ConnectionState.DISCONNECTED
            raise
        self._state = ConnectionState.CONNECTED
        self._log(LogLevel.OK, "Connected", "Next: enter the PIN from the motor label and authenticate.")
        # macOS negotiates the MTU itself and gives no way to ask for more, but the value
        # it settled on is the first thing worth knowing if a config read comes back short.
        mtu = getattr(self._transport, "mtu", None)
        if mtu:
            self._log(LogLevel.INFO, f"Negotiated ATT MTU: {mtu} bytes")

        # Discovery is free, needs no authentication, and validates or refutes the entire
        # UUID table in one shot. Running it automatically means a log captured from a
        # failed session always contains it — which it would not if it depended on the user
        # thinking to press a button before things went wrong.
        try:
            await self.discover_services()
        except BleError as exc:
            self._log(LogLevel.WARN, "Could not enumerate services", str(exc))

    async def disconnect(self) -> None:
        await self._transport.disconnect()
        self.note_disconnected()
        self._log(LogLevel.INFO, "Disconnected")

    async def discover_services(self) -> dict[str, list[CharacteristicRecord]]:
        """List services and characteristics with their properties.

        The properties are the point. They settle, without guesswork, whether a write we
        are about to send is even legal on that characteristic — including whether
        write-with-response is permitted on the WriteData channel, which is the failure the
        reference explicitly warns about and the most likely cause of an empty config read.
        """
        services = await self._transport.services()
        for service_uuid, chars in services.items():
            self._log(LogLevel.RX, describe_uuid(service_uuid), service_uuid)
            for record in chars:
                properties = ", ".join(record.properties) or "no properties reported"
                self._log(LogLevel.RX, f"  {record.uuid[:8]}  {describe_uuid(record.uuid)}", f"    [{properties}]")
        return services

    # ─── Command dispatch ───────────────────────────────────────────────────

    async def send(self, command: cmd.Command, require_auth: bool = True) -> None:
        """Send one command, applying the reference's write-with-response fallback.

        ``bleWriteFlexible`` (reference lines 223-253) writes *with* response first and
        retries *without* on failure, because some Somfy endpoints error on the implicit
        read that a write-with-response triggers. That behaviour is reproduced here.

        The fallback is not free, and the log says so. A write-without-response is
        fire-and-forget on CoreBluetooth — no acknowledgement, no error, no way to know it
        arrived — so a command that took the fallback path is reported as *unconfirmed*
        rather than OK. This app already has one unverifiable success claim it cannot
        avoid (authentication); it should not quietly manufacture a second.
        """
        if require_auth and not self.is_authenticated:
            raise NotConnectedError("authenticate with the motor's PIN first")
        self._log_command(command)
        try:
            await self._transport.write(command.uuid, command.payload, response=True)
        except NotConnectedError:
            # No point retrying without response — there is no link to write to.
            raise
        except BleError as first_error:
            self._log(LogLevel.WARN, "Write-with-response failed; retrying without response", str(first_error))
            await self._transport.write(command.uuid, command.payload, response=False)
            self._log(
                LogLevel.WARN,
                f"{command.description} — sent unacknowledged",
                "The motor cannot confirm an unacknowledged write. Verify the effect before assuming it worked.",
            )
            return
        self._log(LogLevel.OK, command.description)

    async def read(self, uuid: str) -> bytes:
        data = await self._transport.read(uuid)
        self._log(LogLevel.RX, f"{uuid[:8]}  {data.hex(' ').upper() or '(empty)'}", describe_uuid(uuid))
        return data

    # ─── Authentication ─────────────────────────────────────────────────────

    async def authenticate(self, pin: str) -> None:
        """Write the PIN. Success here means *the write went through*, nothing more.

        The motor sends no response to an auth write, so a wrong PIN looks exactly like a
        right one at this layer. :meth:`identify` is the only real confirmation, which is
        why the reference tells the user to run it immediately afterwards.
        """
        if self.state is ConnectionState.DISCONNECTED:
            raise NotConnectedError("connect to a motor first")
        command = cmd.authenticate(pin)
        await self.send(command, require_auth=False)
        self._state = ConnectionState.AUTHENTICATED
        self._auth_confirmed = False
        self._log(
            LogLevel.INFO,
            "PIN sent. Next: press Identify",
            "The motor never replies to a PIN, so watch whether the blind jogs.",
        )

    async def identify(self) -> None:
        await self.send(cmd.identify())
        self._log(LogLevel.INFO, "Motor should jog now", "If it did not, the PIN is probably wrong.")

    def confirm_authentication(self) -> None:
        """Record that the user saw the motor jog after Identify."""
        self._auth_confirmed = True
        self._log(LogLevel.OK, "Authentication confirmed by the user (motor jogged)")

    # ─── Device info ────────────────────────────────────────────────────────

    async def read_device_info(self) -> DeviceInfo:
        """Read every info characteristic, tolerating individual failures.

        The reference treats each read as best-effort and simply omits fields it could not
        obtain. Failures are collected and reported rather than aborting the sweep, because
        which characteristics exist varies by motor variant.
        """
        self._log(LogLevel.INFO, "Reading device information…")
        raw: dict[str, bytes] = {}
        errors: list[str] = []
        for uuid in (*INFO_READ_ORDER, *EXTRA_INFO_READS):
            try:
                raw[uuid] = await self._transport.read(uuid)
            except BleError as exc:
                errors.append(f"{describe_uuid(uuid)}: {exc}")
        info = build_device_info(raw)
        info.errors = errors
        self._log(LogLevel.OK, f"Read {len(info.rows())} fields", f"{len(errors)} unavailable" if errors else "")
        return info

    # ─── Config files ───────────────────────────────────────────────────────

    async def _pause(self) -> None:
        """The mandatory inter-step delay.

        The reference spaces config-file *read* commands by ``CMD_QUEUE_DELAY_MS``
        (1800 ms, line 741) and is explicit that the motor needs "human-scale spacing
        between file commands". Its *write* path is faster — ``CFG_STEP_DELAY`` is 500 ms
        (line 632). The slower value is used for both here: on the write path that is
        strictly more conservative than the reference, and the write path is the one that
        can corrupt motor configuration.
        """
        await asyncio.sleep(STEP_DELAY_SECONDS)

    async def _writedata(self, payload: bytes, note: str) -> None:
        """One step of the WriteData sequence, with the reference's write fallback.

        Every step retries without response, including OPEN. An earlier revision of this
        port refused the fallback on OPEN, reasoning that a doubled OPEN might wedge the
        motor's file state machine. That reasoning is inverted:

        * A failed write-with-response overwhelmingly means the peripheral returned an ATT
          error — the OPEN did **not** take effect, so there is nothing to double. Refusing
          to retry turns a recoverable error into a hard failure of the whole operation.
        * The reference warns in the *opposite* direction about this exact characteristic:
          ``bleWriteNoResp`` (lines 257-275) exists specifically because "write-with-response
          consumes the read buffer (the BLE response read eats the queued config data)" on
          the WriteData protocol. If a motor behaves that way, refusing the fallback means
          config reads can never work at all — with nothing in the log pointing at why.
        * OPEN is the cheapest step to retry: it is first, and nothing has happened yet.
        """
        self._log(LogLevel.TX, f"{CHAR_WRITEDATA[:8]}  {payload.hex(' ').upper()}", note)
        try:
            await self._transport.write(CHAR_WRITEDATA, payload, response=True)
        except NotConnectedError:
            raise
        except BleError as first_error:
            # Logged, unlike before: this is the exact failure the reference warns about on
            # this characteristic ("the BLE response read eats the queued config data"), so
            # losing the reason here would hide the best clue an empty config read gives.
            self._log(
                LogLevel.WARN,
                "WriteData write-with-response failed; retrying without response",
                f"{first_error}. If config reads come back empty, this is the first thing to look at.",
            )
            await self._transport.write(CHAR_WRITEDATA, payload, response=False)

    async def read_config_file(self, key: str) -> ConfigFileContents:
        """Read and decode one config file.

        Sequence, from ``configFileReadAsync`` (reference lines 804-826), which is the form
        the reference's README states works reliably on hardware::

            OPEN(read)  ->  READ + file ID  ->  read back  ->  CLOSE + file ID

        Each step is spaced by 1.8 s.

        **CLOSE is sent unconditionally**, even if an earlier step failed. The reference
        gets this for free: ``cmdQueueTick`` (lines 761-801) pops and runs each queued
        command independently, so a failed OPEN still leaves the trailing ``04 C4 00`` in
        the queue. Abandoning the sequence without a CLOSE would leave the motor holding an
        open file handle.
        """
        config_file = self._require_file(key)
        if not self.is_authenticated:
            raise NotConnectedError("authenticate with the motor's PIN first")
        self._log(
            LogLevel.INFO,
            f"Reading {config_file.title} config (0x{config_file.file_id:04X})…",
            "This takes ~7s: the motor requires ~1.8s between file commands.",
        )

        data = b""
        try:
            await self._writedata(encode_open(config_file, FileMode.READ), "OPEN for read")
            await self._pause()

            await self._writedata(encode_read(config_file), "READ")
            await self._pause()

            try:
                data = await self._transport.read(CHAR_WRITEDATA)
                # Full hex, untruncated: on a failed config read the raw bytes are the
                # evidence, and a clipped dump cannot be diagnosed after the fact.
                self._log(LogLevel.RX, f"{len(data)} bytes", data.hex(" ").upper())
            except BleError as exc:
                self._log(LogLevel.ERROR, "Fetch failed", str(exc))
            await self._pause()
        finally:
            await self._close_quietly(encode_close(config_file))

        contents = decode_config_file(data)
        if contents.decode_error:
            self._log(LogLevel.WARN, "Config decode incomplete", contents.decode_error)
        else:
            self._log(LogLevel.OK, f"Decoded {len(contents.entries)} fields")
        return contents

    async def write_config_field(self, key: str, field_key: str, cbor_payload: bytes) -> bool:
        """Write a single config field and poll for a success status.

        Sequence, from ``configFileWriteAsync`` and the ``CFG_WRITE_*`` states (reference
        lines 692-728)::

            OPEN(write)  ->  WRITE(cbor, no file ID)  ->  CLOSE(no file ID)  ->  poll status

        The asymmetry with the read path — which closes *with* the file ID — is present in
        the reference and is reproduced rather than "fixed".

        Returns True if FileStatus confirmed. A False result is *not* proof of failure: the
        reference reports an unconfirmed status as "may still have worked".

        **CLOSE is attempted on every exit path** — success, ``BleError``, and cancellation
        alike. *Attempted*, not guaranteed: a CLOSE that fails is logged and not retried,
        which is what the reference does too. Exactly once on every path except
        cancellation, where the shielded close in :meth:`_close_quietly` re-raises before
        setting the flag and the ``finally`` issues a second, harmless one.
        ``CancelledError`` derives from ``BaseException``, so an
        ``except BleError`` alone would let a shutdown abandon the sequence with the motor
        still holding the file open; only a ``finally`` covers it.

        CLOSE failures do not abort the operation. The reference discards the result of its
        close (line 711) and polls FileStatus regardless, which is the right call: by that
        point the WRITE may well have landed, and the user needs to know whether it did far
        more than they need a cosmetic CLOSE error.

        One deliberate divergence: on the failure path the reference reuses its read-flow
        state and emits the 3-byte ``04 lo hi`` (lines 698-700 routing into ``CFG_CLOSE``,
        line 666), whereas this port sends the bare ``04`` write-flow form throughout. The
        reference's behaviour there looks like state-machine reuse rather than intent, and
        one consistent close form is easier to reason about.
        """
        config_file = self._require_file(key)
        if config_file.read_only:
            raise ValueError(f"the {config_file.title} config file is read-only")
        # _writedata talks to the transport directly, so it does not inherit send()'s auth
        # check. Without this the most destructive non-danger-zone operation in the app is
        # the one path with no authentication precondition — an asymmetry, not a design.
        if not self.is_authenticated:
            raise NotConnectedError("authenticate with the motor's PIN first")

        self._log(LogLevel.WARN, f"Writing {config_file.title}.{field_key}", f"CBOR: {cbor_payload.hex(' ').upper()}")

        close_attempted = False
        try:
            await self._writedata(encode_open(config_file, FileMode.WRITE), "OPEN for write")
            await self._pause()

            await self._writedata(encode_write(cbor_payload), "WRITE (CBOR)")
            await self._pause()

            await self._close_quietly(encode_close(None))
            close_attempted = True
            await self._pause()
        finally:
            if not close_attempted:
                await self._close_quietly(encode_close(None))

        confirmed = await self._poll_file_status()
        if confirmed:
            self._log(LogLevel.OK, "Config written", "Power-cycle the motor for the change to take effect.")
        else:
            self._log(
                LogLevel.WARN,
                "FileStatus did not confirm the write",
                "It may still have worked. Power-cycle the motor, then read the file back to check.",
            )
        return confirmed

    async def _close_quietly(self, payload: bytes) -> None:
        """Send CLOSE without letting its own failure mask the error that got us here.

        The write is **shielded**. This runs from a ``finally``, and that ``finally`` is
        frequently reached *because* the task was cancelled — app shutdown cancels in-flight
        work before disconnecting. An unshielded await there is interruptible by any further
        cancellation, and losing it would leave the motor holding an open file handle, which
        is the exact outcome the surrounding ``try/finally`` exists to prevent.

        Empirically the unshielded version survived single, repeated and continuous
        cancellation in this codebase, so this is defence in depth rather than a fix for an
        observed failure.

        Two consequences worth stating precisely. ``shield`` re-raises ``CancelledError`` to
        *this* caller immediately while the write continues detached, so on the cancellation
        path ``write_config_field``'s ``close_attempted`` stays False and its ``finally``
        issues a second CLOSE. A doubled CLOSE on a closed handle is harmless, but it means
        "exactly once" holds on every path except cancellation, where it may be twice.

        And a live loop is *necessary but not sufficient* for the detached write to land. On
        the shutdown path the disconnect is submitted right behind the cancellation, so the
        CLOSE can be issued into a link that is already being torn down. What actually
        protects a config write is the quit guard in ``MainWindow.closeEvent``, which
        refuses to interrupt one; this is the backstop beneath it, not the guarantee.
        """
        try:
            await asyncio.shield(self._writedata(payload, "CLOSE"))
        except BleError as exc:
            self._log(LogLevel.WARN, "CLOSE failed", f"{exc}. The motor may still hold the file open.")

    async def _poll_file_status(self) -> bool:
        """Poll ``00040003`` for a success code. Reference ``pollFileStatus`` lines 573-586."""
        for attempt in range(STATUS_POLL_ATTEMPTS):
            try:
                status = await self._transport.read(CHAR_FILE_STATUS)
            except BleError as exc:
                self._log(LogLevel.WARN, f"Status read {attempt + 1}/{STATUS_POLL_ATTEMPTS} failed", str(exc))
                status = b""
            if status:
                self._log(LogLevel.RX, f"FileStatus {status.hex(' ').upper()}")
                if is_status_success(status):
                    return True
            await asyncio.sleep(STATUS_POLL_DELAY_SECONDS)
        return False

    @staticmethod
    def _require_file(key: str) -> ConfigFile:
        try:
            return CONFIG_FILES[key]
        except KeyError:
            raise ValueError(f"unknown config file {key!r}; expected one of {', '.join(CONFIG_FILES)}") from None

    # ─── Convenience wrappers used by the GUI ───────────────────────────────

    async def move(self, direction: cmd.Direction, step: int) -> None:
        await self.send(cmd.move(direction, step))

    async def move_tilt(self, direction: cmd.Direction, step: int, release: int = 0) -> None:
        """EXPERIMENTAL tilt jog — see :func:`somfy_calib.protocol.commands.move_dimensioned`."""
        await self.send(cmd.move_dimensioned(direction, step, release=release))

    async def stop(self) -> None:
        # Stop must work whenever the motor might be moving, so it does not require the
        # auth flag to be set. If the motor is unauthenticated it will ignore the write
        # anyway — but refusing to even send it would be worse.
        await self.send(cmd.stop(), require_auth=False)

    async def set_limit(self, limit: cmd.Limit) -> None:
        await self.send(cmd.set_limit(limit))

    async def configure_range(self, mode: cmd.RangeMode) -> None:
        await self.send(cmd.configure_range(mode))

    async def set_direction(self, rotation: cmd.Rotation) -> None:
        await self.send(cmd.set_direction(rotation))

    async def goto(self, position: int) -> None:
        await self.send(cmd.goto_position(position))

    async def orientation(self, percent: int) -> None:
        await self.send(cmd.orientation(percent))

    async def leave_network(self) -> None:
        await self.send(cmd.leave_network())
        self._log(LogLevel.INFO, "Enable permit-join on your Zigbee coordinator now.")

    async def factory_reset(self) -> None:
        await self.send(cmd.factory_reset())
        self._log(
            LogLevel.WARN,
            "Factory reset sent",
            "The motor enters programming mode for 3 minutes. Enable permit-join now, then set limits again.",
        )

    async def delivery_mode(self) -> None:
        await self.send(cmd.delivery_mode())
        self._log(LogLevel.WARN, "Delivery mode sent", "The motor stays off until its physical button is pressed.")

    async def raw_write(self, uuid_or_prefix: str, payload: bytes, response: bool = True) -> None:
        """Write arbitrary bytes, optionally forcing write-without-response.

        ``response=False`` exists for one specific reason. The reference defines
        ``bleWriteNoResp`` (lines 257-275) *specifically* for the WriteData channel, with the
        comment that write-with-response "consumes the read buffer (the BLE response read
        eats the queued config data)" — and then never calls it. Someone hit that failure,
        wrote the fix and shipped the other path.

        If config reads come back empty on real hardware, re-sending the READ step
        (``03 C4 00``) with this unticked is the first thing to try. Without the option the
        top diagnostic on that list would not be reachable by the person holding the motor.
        """
        command = cmd.raw_write(uuid_or_prefix, payload)
        if response:
            await self.send(command, require_auth=False)
            return
        self._log_command(command)
        await self._transport.write(command.uuid, command.payload, response=False)
        self._log(
            LogLevel.WARN,
            f"{command.description} — sent unacknowledged",
            "Write-without-response is fire-and-forget; the motor cannot confirm it arrived.",
        )

    async def raw_read(self, uuid_or_prefix: str) -> bytes:
        from ..protocol.uuids import somfy_uuid

        return await self.read(somfy_uuid(uuid_or_prefix))


AsyncTask = Callable[[SomfyClient], Awaitable[object]]

__all__ = [
    "AsyncTask",
    "ConnectionState",
    "Confidence",
    "LogEntry",
    "LogLevel",
    "SomfyClient",
]
