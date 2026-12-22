"""Regression tests for defects found in the Qt review.

Like ``test_icons.py`` these assert rendered pixels and real Qt behaviour rather than call
counts — every bug below was invisible to API-level testing and only showed up on screen.

Forces the offscreen platform so running the suite never opens a window.
"""

from __future__ import annotations

import asyncio
import os
import tempfile
import threading
import time
from collections.abc import Callable, Iterator
from typing import Any
from unittest.mock import patch

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

pytest.importorskip("PySide6.QtWidgets")

from PySide6 import QtCore, QtGui, QtWidgets  # noqa: E402

from somfy_calib.gui.main_window import MainWindow  # noqa: E402
from somfy_calib.gui.style import apply_theme  # noqa: E402
from somfy_calib.gui.tokens import DARK, LIGHT, PAPER, Palette, ThemeMode  # noqa: E402
from somfy_calib.gui.widgets import ConfidenceBadge, JogBar, Panel, label  # noqa: E402
from somfy_calib.protocol import Confidence  # noqa: E402
from tests.conftest import FakeTransport  # noqa: E402


def _app() -> QtWidgets.QApplication:
    existing = QtWidgets.QApplication.instance()
    if isinstance(existing, QtWidgets.QApplication):
        return existing
    return QtWidgets.QApplication([])


@pytest.fixture(scope="module")
def qapp() -> Iterator[QtWidgets.QApplication]:
    app = _app()
    app.setStyle("Fusion")
    apply_theme(app, DARK)
    yield app


@pytest.fixture(autouse=True)
def _delete_windows() -> Iterator[None]:
    """Every theme change restyles all living widgets, so leftover windows make each test slower than the last."""
    yield
    for widget in QtWidgets.QApplication.topLevelWidgets():
        widget.deleteLater()
    QtCore.QCoreApplication.sendPostedEvents(None, QtCore.QEvent.Type.DeferredDelete)


def _pixel(image: QtGui.QImage, x: int, y: int) -> str:
    return f"#{image.pixel(x, y) & 0xFFFFFF:06x}"


# ─── Panel background ────────────────────────────────────────────────────────


def test_panel_body_does_not_paint_the_page_background_over_the_card(qapp: QtWidgets.QApplication) -> None:
    """The body host is a plain QWidget, which *does* honour `QWidget { background-color }`.

    Without an explicit transparent rule it painted `bg_base` over the card, flattening
    every panel in the app and squaring off its rounded bottom corners.
    """
    panel = Panel("Title", Confidence.TESTED)
    panel.add(label("body", "hint"))
    panel.resize(400, 160)
    panel.ensurePolished()
    image = panel.grab().toImage()

    header = _pixel(image, 200, 25)
    body = _pixel(image, 200, 110)
    assert header == DARK.bg_raised.lower(), f"header should be bg_raised, got {header}"
    assert body == DARK.bg_raised.lower(), f"body should be bg_raised, not the page colour ({body})"
    assert body != DARK.bg_base.lower()


def test_panel_bottom_corners_stay_rounded(qapp: QtWidgets.QApplication) -> None:
    """An opaque square child over the card would overpaint the bottom radius."""
    panel = Panel("Title", Confidence.TESTED)
    panel.add(label("body", "hint"))
    panel.resize(400, 160)
    panel.ensurePolished()
    image = panel.grab().toImage()

    # The extreme bottom-left pixel must not be the panel fill — the corner is cut away.
    assert _pixel(image, 0, panel.height() - 1) != DARK.border.lower()


# ─── Property collisions ─────────────────────────────────────────────────────


def test_a_danger_title_keeps_its_title_sizing(qapp: QtWidgets.QApplication) -> None:
    """``role`` holds one value; setting role="danger" on a title silently dropped 20px/600.

    That was the heading of the last-chance factory-reset confirmation.
    """
    plain = label("Factory reset", "title")
    plain.ensurePolished()
    danger = label("Factory reset", "title")
    danger.setProperty("tone", "danger")
    danger.ensurePolished()

    assert danger.font().pointSize() == plain.font().pointSize()
    assert danger.font().weight() == plain.font().weight()


# ─── Layout ──────────────────────────────────────────────────────────────────


def test_mono_values_wrap_rather_than_clip(qapp: QtWidgets.QApplication) -> None:
    """Raw reads are shown in MonoValue, inside a scroll area with horizontal scrolling off.

    Unwrapped, anything past ~25 bytes was invisible and unreachable — in the section that
    exists specifically as the escape hatch.
    """
    from somfy_calib.gui.widgets import MonoValue

    value = MonoValue(" ".join(f"{b:02X}" for b in range(60)))
    assert value.wordWrap(), "MonoValue must wrap or long hex is unreachable"


# ─── Themes ────────────────────────────────────────────────────


THEMES = [DARK, LIGHT, PAPER]
THEME_IDS = ["dark", "light", "paper"]


# ─── Worker state snapshot ───────────────────────────────────────────────────


def test_the_worker_exposes_a_state_snapshot_for_the_gui_thread(qapp: QtWidgets.QApplication) -> None:
    """The GUI must never read SomfyClient.state directly.

    That property reaches BleakClient.is_connected, which on macOS sends a message to a
    CBPeripheral owned by another thread — a framework with no thread-safety guarantee.
    """
    from somfy_calib.ble.client import ConnectionState
    from somfy_calib.ble.worker import BleWorker

    worker = BleWorker()
    monkeypatch_attr(worker, "_client", None)  # any read through the client now raises
    assert worker.state is ConnectionState.DISCONNECTED
    assert worker.auth_confirmed is False


def test_shutdown_is_safe_before_start_and_idempotent(qapp: QtWidgets.QApplication) -> None:
    from somfy_calib.ble.worker import BleWorker

    worker = BleWorker()
    worker.shutdown()  # never started
    worker.start()
    worker.shutdown()
    worker.shutdown()  # twice
    assert not worker._thread.is_alive()


def test_start_blocks_until_the_loop_exists(qapp: QtWidgets.QApplication) -> None:
    """Otherwise a shutdown arriving first sees `_loop is None`, returns, and leaks the
    thread — which Qt then aborts the process over."""
    from somfy_calib.ble.worker import BleWorker

    worker = BleWorker()
    worker.start()
    try:
        assert worker._loop is not None
    finally:
        worker.shutdown()


def test_submit_is_refused_once_shutting_down(qapp: QtWidgets.QApplication) -> None:
    from somfy_calib.ble.worker import BleWorker

    worker = BleWorker()
    worker.start()
    worker.shutdown()
    assert worker.submit("late", lambda c: c.identify()) is False


# ─── Round-two regressions ───────────────────────────────────────────────────


def test_set_prop_repolishes_descendants(qapp: QtWidgets.QApplication) -> None:
    """Descendant selectors need the *child* repolished, not just the property owner.

    ``QFrame#Panel[muted="true"] QLabel`` is matched against the label. Repolishing only
    the panel left every such rule stale after first paint — which is how the calibration
    step dimming rendered correctly once and then never updated again.
    """
    from somfy_calib.gui.style import set_prop

    panel = Panel("Step", Confidence.TESTED)
    hint = label("hint text", "hint")
    panel.add(hint)
    panel.ensurePolished()

    bright = hint.palette().color(hint.foregroundRole()).name()
    set_prop(panel, "muted", "true")
    dimmed = hint.palette().color(hint.foregroundRole()).name()
    set_prop(panel, "muted", "false")
    restored = hint.palette().color(hint.foregroundRole()).name()

    assert dimmed != bright, "child label was not repolished when the parent property changed"
    assert restored == bright, "dimming never lifts"


def test_calibration_shows_one_action_at_a_time_and_says_when_it_is_done(qapp: QtWidgets.QApplication) -> None:
    from somfy_calib.gui.sections import CalibrateSection

    section = CalibrateSection(DARK)
    actions = (section.lower_button, section.upper_button, section.done_button, section.zigbee_button)

    def visible() -> list[str]:
        return [b.text() for b in actions if not b.isHidden()]

    assert visible() == [] and section.range_start_button.text() == "Start"
    for index, expected in enumerate(("Save bottom", "Save top", "Yes, it moved", "Add to Home Assistant")):
        section.mark_complete(index)
        assert visible() == [expected]
        assert section.range_start_button.text() == "Start again"
    assert section.stage_title.text() == "All done"

    section.mark_complete(0)  # starting again must not keep the old ticks
    assert visible() == ["Save bottom"]


def test_the_limit_sequence_is_enforced(qapp: QtWidgets.QApplication) -> None:
    """Lower before upper, and range capture before either.

    This deliberately overrides docs/DESIGN.md's "dimmed but not disabled" rule for these three
    buttons. Both of the reference's worked examples run range start -> limit down ->
    limit up and it never does it any other way, and out-of-order limits were confirmed on
    hardware not to take. Because an out-of-order limit fails *silently* — the motor accepts
    the write and discards it — allowing the click would only let the user waste a
    calibration run believing it worked.
    """
    from somfy_calib.ble.client import ConnectionState
    from somfy_calib.gui.sections import CalibrateSection

    section = CalibrateSection(DARK)
    section.apply_state(ConnectionState.AUTHENTICATED, True, False)

    assert section.range_start_button.isEnabled(), "range capture must always be available"
    assert section.direction_control.isEnabled(), "direction is independent of the sequence"
    assert not section.lower_button.isEnabled(), "lower limit before range capture"
    assert not section.upper_button.isEnabled(), "upper limit before range capture"

    section.mark_complete(0)  # range capture succeeded
    section.apply_state(ConnectionState.AUTHENTICATED, True, False)
    assert section.lower_button.isEnabled()
    assert not section.upper_button.isEnabled(), "upper limit unlocked before the lower one was set"

    section.mark_complete(1)  # lower limit succeeded
    section.apply_state(ConnectionState.AUTHENTICATED, True, False)
    assert section.upper_button.isEnabled()


def test_resetting_progress_relocks_the_sequence(qapp: QtWidgets.QApplication) -> None:
    """A disconnect mid-calibration must not leave the later steps armed."""
    from somfy_calib.ble.client import ConnectionState
    from somfy_calib.gui.sections import CalibrateSection

    section = CalibrateSection(DARK)
    section.mark_complete(0)
    section.mark_complete(1)
    section.reset_progress()
    section.apply_state(ConnectionState.AUTHENTICATED, True, False)
    assert not section.lower_button.isEnabled()
    assert not section.upper_button.isEnabled()


def _is_pill(widget: QtWidgets.QWidget) -> tuple[bool, int]:
    """Render a widget and report whether its corners are actually cut away.

    Probes the top-left corner against the mid-top edge: on a pill the corner shows the
    backdrop while the edge shows the fill or border. Returns ``(is_pill, height)``.
    """
    widget.ensurePolished()
    widget.resize(widget.sizeHint())
    image = widget.grab().toImage()
    corner = _pixel(image, 0, 0)
    mid_top = _pixel(image, widget.width() // 2, 0)
    return corner != mid_top, widget.height()


def test_every_pill_element_is_actually_a_pill(qapp: QtWidgets.QApplication) -> None:
    """Measured, not assumed — asserting a hardcoded height is what let a regression through.

    ``R_CHIP`` was raised to match the 28px filter chips at the same time as the device
    chip was constrained down to 23px, at which that radius renders square again. A test
    that trusts a written-down height cannot catch that; one that renders the widget can.
    """
    from somfy_calib.gui.widgets import button

    chip = button("All", "chip")
    chip.setCheckable(True)
    chip.setChecked(True)

    device_chip = QtWidgets.QLabel("Sonesse2 40 Zigbee")
    device_chip.setObjectName("DeviceChip")
    device_chip.setSizePolicy(QtWidgets.QSizePolicy.Policy.Preferred, QtWidgets.QSizePolicy.Policy.Maximum)

    for name, widget in (("badge", ConfidenceBadge(Confidence.GUESSED)), ("chip", chip), ("device chip", device_chip)):
        rounded, height = _is_pill(widget)
        assert rounded, f"{name} renders with square corners at {height}px"


def test_emitting_from_a_deleted_worker_is_safe(qapp: QtWidgets.QApplication) -> None:
    """The teardown race _emit actually exists for: a task outliving the worker."""
    import shiboken6

    from somfy_calib.ble.worker import BleWorker

    worker = BleWorker()
    shiboken6.delete(worker)  # deleteLater() would leave it alive until the event loop runs
    worker._set_busy(1)  # must not raise


# ─── Honesty: the UI must not claim more than it knows ───────────────────────


def test_calibration_steps_are_not_marked_complete_on_click(qapp: QtWidgets.QApplication) -> None:
    """A checkmark must mean "the motor accepted this", not "you clicked this".

    Marking on click meant a user with a wrong PIN clicked through all four steps, collected
    four green ticks, and walked away believing the blind was calibrated. This is the single
    most misleading thing the app could do, in the flow it exists for.
    """
    from somfy_calib.gui.sections import CalibrateSection

    section = CalibrateSection(DARK)
    emitted: list[object] = []
    section.range_requested.connect(emitted.append)

    section.range_start_button.click()

    assert emitted, "the command was not emitted"
    assert section.step_dots[0]._state != "done", "step marked complete before the motor accepted it"
    section.mark_complete(0)
    assert section.step_dots[0]._state == "done"


@pytest.mark.parametrize("section_name", ["CalibrateSection", "ConfigSection", "DangerSection", "ZigbeeSection"])
def test_consequential_sections_require_a_confirmed_pin(qapp: QtWidgets.QApplication, section_name: str) -> None:
    """Unlocking on "PIN sent" is indistinguishable from unlocking on a wrong PIN.

    The motor acknowledges nothing, so only a confirmed Identify proves the PIN. Gating on
    AUTHENTICATED alone made the app's central honesty mechanism decorative.
    """
    from somfy_calib.ble.client import ConnectionState
    from somfy_calib.gui import sections as s

    section = getattr(s, section_name)(DARK)
    section.apply_state(ConnectionState.AUTHENTICATED, False, False)
    assert not section.lock_banner.isHidden(), f"{section_name} unlocked on an unconfirmed PIN"

    section.apply_state(ConnectionState.AUTHENTICATED, True, False)
    assert section.lock_banner.isHidden(), f"{section_name} stayed locked after confirmation"


def test_diagnostic_sections_do_not_require_confirmation(qapp: QtWidgets.QApplication) -> None:
    """Raw BLE and Device info exist partly to diagnose *why* a PIN cannot be confirmed.

    Gating them on confirmation would be circular.
    """
    from somfy_calib.gui.sections import DeviceSection, RawSection

    assert DeviceSection(DARK).requires_confirmation is False
    assert RawSection(DARK).requires_confirmation is False


def test_confirm_button_requires_identify_to_have_run(qapp: QtWidgets.QApplication) -> None:
    """Otherwise a user can skip Identify, self-certify, and reach "Verified" unverified."""
    from somfy_calib.ble.client import ConnectionState
    from somfy_calib.gui.sections import ConnectSection

    section = ConnectSection(DARK)
    section.apply_state(ConnectionState.AUTHENTICATED, False, False)
    assert not section.confirm_button.isEnabled()

    section.note_identify_ran()
    section.apply_state(ConnectionState.AUTHENTICATED, False, False)
    assert section.confirm_button.isEnabled()

    section.reset_confirmation()
    section.apply_state(ConnectionState.AUTHENTICATED, False, False)
    assert not section.confirm_button.isEnabled()


def test_characteristic_table_does_not_arm_the_write_field(qapp: QtWidgets.QApplication) -> None:
    """Auto-filling the write prefix made browsing the reference table a two-click factory
    reset that bypassed all three Danger Zone gates and needed no authentication."""
    from somfy_calib.gui.sections import RawSection

    section = RawSection(DARK)

    def prefix_at(row: int) -> str:
        item = section.char_table.item(row, 0)
        return item.text() if item is not None else ""

    reset_row = next(row for row in range(section.char_table.rowCount()) if prefix_at(row) == "00010001")
    section.char_table.selectRow(reset_row)

    assert section.read_prefix.text() == "00010001", "read prefix should be filled for convenience"
    assert section.write_prefix.text() == "", "write prefix must not be armed by browsing the table"


def test_the_three_tiers_are_visually_distinct(qapp: QtWidgets.QApplication) -> None:
    """TESTED, UNTESTED and EXPERIMENTAL must not share a colour.

    The whole point of splitting the tiers is that a user can tell at a glance that
    "set lower limit" carries weaker evidence than "identify".
    """
    from somfy_calib.protocol import Confidence

    colours = {}
    for confidence in (Confidence.TESTED, Confidence.REVERSE_ENGINEERED, Confidence.GUESSED):
        badge = ConfidenceBadge(confidence)
        badge.ensurePolished()
        badge.resize(badge.sizeHint())
        image = badge.grab().toImage()
        colours[confidence.name] = _pixel(image, badge.width() // 2, badge.height() // 2)
    assert len(set(colours.values())) == 3, f"tiers share a colour: {colours}"


# ─── Gating: every surface must agree, not just the one that was fixed ───────


def _window(palette: Palette = DARK) -> "MainWindow":
    """A real MainWindow with a live worker, so window-level gating is exercised."""
    from somfy_calib.ble.worker import BleWorker
    from somfy_calib.gui.settings import Settings

    # A throwaway file: the default one is the developer's own preferences, PIN included.
    settings = Settings()
    path = os.path.join(tempfile.mkdtemp(), "settings.ini")
    settings._s = QtCore.QSettings(path, QtCore.QSettings.Format.IniFormat)
    return MainWindow(BleWorker(), settings, palette)


def _apply(window: "MainWindow", confirmed: bool) -> None:
    """Drive the window's own refresh with AUTHENTICATED and the given confirmation."""
    from somfy_calib.ble.client import ConnectionState

    window._worker._state = ConnectionState.AUTHENTICATED
    window._worker._auth_confirmed = confirmed
    window._refresh_state()


def test_nav_padlocks_stay_until_the_pin_is_confirmed(qapp: QtWidgets.QApplication) -> None:
    """The sidebar is the at-a-glance "am I in yet" signal.

    An earlier fix gated Section.apply_state on confirmation but left MainWindow deriving
    the padlock state from AUTHENTICATED alone — so the sidebar dropped its locks on an
    unconfirmed (possibly wrong) PIN while the panel behind it correctly stayed locked. A
    user skimming the rail rather than reading each banner got a false "you're in".
    """
    window = _window()
    try:
        gated = [row for row, s in enumerate(window.sections) if s.requires_auth and s.requires_confirmation]
        assert gated, "no gated sections to check"

        _apply(window, confirmed=False)
        unconfirmed_icons = {row: window.nav.item(row).icon().cacheKey() for row in gated}

        _apply(window, confirmed=True)
        confirmed_icons = {row: window.nav.item(row).icon().cacheKey() for row in gated}

        for row in gated:
            assert unconfirmed_icons[row] != confirmed_icons[row], (
                f"nav icon for '{window.sections[row].title}' did not change on confirmation — "
                "it was already unlocked before the PIN was verified"
            )
    finally:
        window._worker.shutdown()


def test_jog_buttons_require_a_confirmed_pin(qapp: QtWidgets.QApplication) -> None:
    """The jog bar is always visible and sends the same class of command as Move.

    Move is gated on confirmation; the jog bar directly below it was not, so it went live
    the instant the PIN write succeeded — which for a wrong PIN is indistinguishable from
    success.
    """
    window = _window()
    try:
        _apply(window, confirmed=False)
        assert not window.jog_bar.up_button.isEnabled(), "UP live on an unconfirmed PIN"
        assert not window.jog_bar.down_button.isEnabled(), "DOWN live on an unconfirmed PIN"

        _apply(window, confirmed=True)
        assert window.jog_bar.up_button.isEnabled()
        assert window.jog_bar.down_button.isEnabled()
    finally:
        window._worker.shutdown()


def test_stop_stays_reachable_without_confirmation(qapp: QtWidgets.QApplication) -> None:
    """STOP's bypass is deliberate: it must work whenever the motor might be moving."""
    window = _window()
    try:
        _apply(window, confirmed=False)
        assert window.jog_bar.stop_button.isEnabled(), "STOP must not be gated on confirmation"
    finally:
        window._worker.shutdown()


# ─── Hold-to-move ────────────────────────────────────────────────────────────


def monkeypatch_attr(obj: object, name: str, value: object) -> None:
    """Set an attribute mypy would otherwise reject assigning over a bound method."""
    setattr(obj, name, value)


def _held_bar() -> tuple["JogBar", list[int]]:
    """A jog bar with DOWN pressed and held, plus the list of requested steps."""
    bar = JogBar(DARK)
    bar.set_enabled_state(True, True)
    bar.set_step(50)
    steps: list[int] = []
    bar.jog_down.connect(steps.append)
    bar.down_button.setDown(True)
    bar.down_button.pressed.emit()
    return bar, steps


def test_stop_drops_the_hold(qapp: QtWidgets.QApplication) -> None:
    """Otherwise an in-flight jog completing after STOP requests another step."""
    from somfy_calib.protocol import Direction

    bar, steps = _held_bar()
    bar.stop_button.click()
    assert not bar.continue_hold(Direction.DOWN)
    assert len(steps) == 1


def test_a_hold_only_continues_in_its_own_direction(qapp: QtWidgets.QApplication) -> None:
    from somfy_calib.protocol import Direction

    bar, steps = _held_bar()
    assert not bar.continue_hold(Direction.UP)
    assert len(steps) == 1


def test_disabling_the_bar_stops_the_repeat(qapp: QtWidgets.QApplication) -> None:
    """A disconnect mid-hold must not leave it stepping."""
    from somfy_calib.protocol import Direction

    bar, steps = _held_bar()
    bar.set_enabled_state(False, False)
    assert not bar.continue_hold(Direction.DOWN)
    assert len(steps) == 1


def test_a_failed_jog_releases_the_hold(qapp: QtWidgets.QApplication) -> None:
    """A held button retrying a failing write would fill the log for as long as the finger
    stays down."""
    from somfy_calib.protocol import Direction

    window = _window()
    try:
        window.jog_bar.set_enabled_state(True, True)
        window.jog_bar.down_button.setDown(True)
        window.jog_bar.down_button.pressed.emit()
        window._on_task_failed("jog-down", "write failed")
        assert not window.jog_bar.is_holding(Direction.DOWN)
    finally:
        window._worker.shutdown()


def test_holding_keeps_stepping_through_the_real_window(qapp: QtWidgets.QApplication) -> None:
    """The unit tests above missed two real bugs because they bypassed MainWindow.

    1. ``_refresh_state`` disabled the jog buttons while a jog was in flight. Disabling a
       *pressed* button makes Qt release it, clearing the hold — so hold-to-move produced
       exactly one step and then stopped. A jog is in flight for most of the time the button
       is held, so this defeated the feature entirely.
    2. ``continue_hold`` re-emits the jog signal, which is already wired to ``_on_jog``.
       Calling ``_on_jog`` again in the completion handler submitted every step twice,
       moving the blind at double the configured rate.

    Neither was visible without the busy cycle and the real signal wiring, which is why this
    test drives the window rather than the widget.
    """
    from somfy_calib.ble.client import ConnectionState
    from somfy_calib.protocol import Direction

    window = _window()
    try:
        window._worker._state = ConnectionState.AUTHENTICATED
        window._worker._auth_confirmed = True
        window._refresh_state()

        submitted: list[str] = []

        def record(name: str, factory: object, interruptible: bool = True) -> None:
            submitted.append(name)

        monkeypatch_attr(window, "_submit", record)

        bar = window.jog_bar
        bar.down_button.setDown(True)
        bar.down_button.pressed.emit()

        for _ in range(5):
            # _pending is what _refresh_state actually consults; emitting busy_changed
            # alone leaves is_busy False and reproduces nothing.
            window._worker._pending = 1
            window._on_busy_changed(True)
            window._worker._pending = 0
            window._on_busy_changed(False)
            window._on_task_finished("jog-down", None)

        assert len(submitted) == 6, f"expected one step per acknowledgement, got {len(submitted)}"
        assert bar.is_holding(Direction.DOWN), "the hold did not survive the busy cycle"

        bar.down_button.setDown(False)
        bar.down_button.released.emit()
        window._on_task_finished("jog-down", None)
        assert len(submitted) == 6, "a step was requested after the button was released"
    finally:
        window._worker.shutdown()


# ─── Open / Close / percentage slider ────────────────────────────────────────


def _position_bar() -> tuple["JogBar", list[int]]:
    bar = JogBar(DARK)
    bar.set_enabled_state(True, True)
    sent: list[int] = []
    bar.position_requested.connect(sent.append)
    return bar, sent


def test_open_and_close_send_absolute_positions(qapp: QtWidgets.QApplication) -> None:
    """The venetian open/close characteristics do not exist on roller motors; goto does."""
    bar, sent = _position_bar()
    bar.open_button.click()
    bar.close_button.click()
    assert sent == [0, 32767]


def test_dragging_the_slider_sends_once_on_release(qapp: QtWidgets.QApplication) -> None:
    bar, sent = _position_bar()
    bar.position_slider.setSliderDown(True)
    for percent in (10, 30, 50):
        bar.position_slider.setSliderPosition(percent)
    assert not bar._position_timer.isActive(), "a drag must not send before release"
    bar.position_slider.setSliderDown(False)
    bar._position_timer.timeout.emit()
    assert sent == [16384]


def test_showing_a_position_does_not_move_the_blind(qapp: QtWidgets.QApplication) -> None:
    bar, sent = _position_bar()
    bar.set_position(32767)
    assert bar.position_value.text() == "100% closed"
    assert not bar._position_timer.isActive()
    bar.set_position(None)
    assert bar.position_value.text() == "—"
    assert sent == []


def test_stop_and_disconnect_cancel_a_waiting_slider_move(qapp: QtWidgets.QApplication) -> None:
    bar, _sent = _position_bar()
    step = QtWidgets.QAbstractSlider.SliderAction.SliderPageStepAdd
    bar.position_slider.triggerAction(step)
    assert bar._position_timer.isActive()
    bar.stop_button.click()
    assert not bar._position_timer.isActive()

    bar.position_slider.triggerAction(step)
    bar.set_enabled_state(False, False)
    assert not bar._position_timer.isActive()


def test_position_controls_reach_the_motor_and_respect_the_pin_gate(qapp: QtWidgets.QApplication) -> None:
    window = _window()
    try:
        _apply(window, confirmed=False)
        assert not window.jog_bar.open_button.isEnabled()
        assert not window.jog_bar.position_slider.isEnabled()
        _apply(window, confirmed=True)

        accepted = True
        submitted: list[str] = []

        def record(name: str, factory: object, interruptible: bool = True) -> bool:
            submitted.append(name)
            return accepted

        monkeypatch_attr(window._worker, "submit", record)
        window.jog_bar.close_button.click()
        window._on_task_finished("goto", None)
        assert submitted == ["goto"]
        assert window.jog_bar.position_value.text() == "100% closed"

        accepted = False
        window.jog_bar.open_button.click()
        assert window._pending_position is None, "a dropped command must not be shown as sent"
        assert window.jog_bar.position_value.text() == "—"
    finally:
        window._worker.shutdown()


# ─── Connect steps ───────────────────────────────────────────────────────────


def test_connect_opens_only_the_step_that_is_next(qapp: QtWidgets.QApplication) -> None:
    from somfy_calib.ble.client import ConnectionState
    from somfy_calib.gui.sections import ConnectSection

    section = ConnectSection(DARK)
    panels = (section.pick_panel, section.pin_panel, section.verify_panel)

    def observed() -> tuple[list[bool], list[str]]:
        return [not p.body_widget.isHidden() for p in panels], [d._state for d in section.step_dots]

    section.apply_state(ConnectionState.DISCONNECTED, False, False)
    assert observed() == ([True, False, False], ["active", "pending", "pending"])
    section.apply_state(ConnectionState.CONNECTED, False, False)
    assert observed() == ([False, True, False], ["done", "active", "pending"])
    # The PIN was only sent. It must not be ticked, and must stay editable.
    section.apply_state(ConnectionState.AUTHENTICATED, False, False)
    assert observed() == ([False, True, True], ["done", "active", "active"])
    section.apply_state(ConnectionState.AUTHENTICATED, True, False)
    assert observed() == ([False, False, False], ["done", "done", "done"])


def test_after_verifying_every_next_step_opens_its_section(qapp: QtWidgets.QApplication) -> None:
    """Calibrating is one option, not the only one: a calibrated motor may just need Zigbee."""
    window = _window()
    try:
        section = window.connect_section
        _apply(window, confirmed=False)
        assert section.next_panel.isHidden()
        _apply(window, confirmed=True)
        assert not section.next_panel.isHidden()
        for title, go in section.next_buttons.items():
            go.click()
            assert window.sections[window.nav.currentRow()].title == title
    finally:
        window._worker.shutdown()


def test_two_motors_with_one_name_show_their_label_addresses(qapp: QtWidgets.QApplication) -> None:
    from somfy_calib.ble.client import ConnectionState
    from somfy_calib.gui.sections import ConnectSection
    from somfy_calib.protocol import ScanResult

    section = ConnectSection(DARK)
    section.set_scan_results(
        [
            ScanResult("uuid-1", "Sonesse2", -50, label_mac="4C:C2:06:AA:BB:01"),
            ScanResult("uuid-2", "Sonesse2", -70, label_mac="4C:C2:06:AA:BB:02"),
        ],
        2,
    )
    assert section._result_at(0).label_mac == "4C:C2:06:AA:BB:01"
    assert section._result_at(1).label_mac == "4C:C2:06:AA:BB:02"

    # Leftover manual text used to override the selected row without saying so.
    section.apply_state(ConnectionState.DISCONNECTED, False, False)
    section.manual_field.setText("something-else")
    section.device_table.selectRow(1)
    requested: list[str] = []
    section.connect_requested.connect(lambda address, _name: requested.append(address))
    section.connect_button.click()
    assert requested == ["uuid-2"]


def test_locked_nav_items_are_grey_but_clickable(qapp: QtWidgets.QApplication) -> None:
    from PySide6.QtCore import Qt

    window = _window()
    try:
        window._refresh_state()
        colours = [window.nav.item(row).foreground().color().name() for row in range(window.nav.count())]
        assert colours[0] == DARK.text_hi.lower()
        assert set(colours[1:]) == {DARK.text_lo.lower()}
        assert window.nav.item(3).flags() & Qt.ItemFlag.ItemIsEnabled
        _apply(window, confirmed=True)
        assert window.nav.item(3).foreground().color().name() == DARK.text_hi.lower()
    finally:
        window._worker.shutdown()


# ─── Findings from the BLE review ────────────────────────────────────────────


def _pump(qapp: QtWidgets.QApplication, done: Callable[[], bool], timeout: float = 5.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        qapp.processEvents()
        if done():
            return True
        time.sleep(0.002)
    return False


def _live_worker() -> tuple[Any, FakeTransport]:
    """A running worker whose client talks to a connected, authenticated fake motor."""
    from somfy_calib.ble.client import ConnectionState
    from somfy_calib.ble.worker import BleWorker

    worker = BleWorker()
    transport = FakeTransport(connected=True)
    monkeypatch_attr(worker._client, "_transport", transport)
    worker._client._state = ConnectionState.AUTHENTICATED
    worker.start()
    return worker, transport


def test_stop_is_sent_while_another_command_is_in_flight(qapp: QtWidgets.QApplication) -> None:
    """It used to be refused as "busy", leaving the blind moving until the other task ended."""
    from somfy_calib.protocol.uuids import CHAR_STOP

    worker, transport = _live_worker()
    release = threading.Event()

    async def slow(_client: object) -> None:
        while not release.is_set():
            await asyncio.sleep(0.005)

    try:
        assert worker.submit("config-read", slow)
        worker.submit_stop()
        assert _pump(qapp, lambda: any(w.uuid == CHAR_STOP for w in transport.writes)), "STOP was not sent"
        assert worker.is_busy, "the other task should still be running"
    finally:
        release.set()
        worker.shutdown()


def test_the_next_command_is_accepted_as_soon_as_one_finishes(qapp: QtWidgets.QApplication) -> None:
    """The slot must be free when task_finished is emitted, or hold-to-move stalls at random."""
    from PySide6.QtCore import Qt

    worker, _transport = _live_worker()
    busy_when_reported: list[bool] = []
    # Direct, so this runs at the instant of emission: the worst case for the race.
    worker.task_finished.connect(
        lambda _name, _result: busy_when_reported.append(worker.is_busy), Qt.ConnectionType.DirectConnection
    )

    async def quick(_client: object) -> None:
        return None

    try:
        assert worker.submit("jog-down", quick)
        assert _pump(qapp, lambda: bool(busy_when_reported))
        assert busy_when_reported == [False]
    finally:
        worker.shutdown()


def test_a_rejected_jog_does_not_change_the_estimate(qapp: QtWidgets.QApplication) -> None:
    from somfy_calib.protocol import Direction

    window = _window()
    try:
        monkeypatch_attr(window._worker, "submit", lambda *_a, **_k: True)
        window._on_jog(Direction.DOWN, 500)
        monkeypatch_attr(window._worker, "submit", lambda *_a, **_k: False)
        window._on_jog(Direction.UP, 500)
        window._on_task_finished("jog-down", None)
        assert window._estimated_position == 500
    finally:
        window._worker.shutdown()


def test_clicking_the_slider_handle_without_dragging_sends_nothing(qapp: QtWidgets.QApplication) -> None:
    """With the position unknown the handle rests at 0, so a stray click opened the blind."""
    bar, sent = _position_bar()
    bar.position_slider.setSliderDown(True)
    bar.position_slider.setSliderDown(False)
    assert not bar._position_timer.isActive()
    assert sent == []


def test_a_new_pin_needs_a_new_identify(qapp: QtWidgets.QApplication) -> None:
    window = _window()
    try:
        monkeypatch_attr(window._worker, "submit", lambda *_a, **_k: True)
        window.connect_section.remember_pin.setChecked(False)
        window.connect_section.note_identify_ran()
        _apply(window, confirmed=False)
        assert window.connect_section.confirm_button.isEnabled()
        window._on_authenticate("123456")
        _apply(window, confirmed=False)
        assert not window.connect_section.confirm_button.isEnabled()
    finally:
        window._worker.shutdown()


def test_connected_is_not_claimed_after_the_link_dropped(qapp: QtWidgets.QApplication) -> None:
    window = _window()
    try:
        window._on_unexpected_disconnect()
        window._on_task_finished("connect", None)
        assert window.header_status.text() == "Connection lost"
        assert window._settings.device_address == "", "a failed connection must not be remembered"
    finally:
        window._worker.shutdown()


def test_confirming_the_motor_reads_its_details(qapp: QtWidgets.QApplication) -> None:
    """Battery, firmware and EUI64 stayed blank unless you found a button on another page."""
    from somfy_calib.protocol import DeviceInfo

    window = _window()
    try:
        submitted: list[str] = []
        monkeypatch_attr(window._worker, "confirm_authentication", lambda: None)

        def record(name: str, *_args: object, **_kwargs: object) -> bool:
            submitted.append(name)
            return True

        monkeypatch_attr(window._worker, "submit", record)
        window._on_auth_confirmed()
        assert submitted == ["device-info"]

        inspector = window.log_panel.inspector
        window._on_task_finished("device-info", DeviceInfo(battery_percent=87))
        assert inspector.battery._percent == 87 and inspector.battery_missing.isHidden()
        window._on_task_finished("device-info", DeviceInfo())
        assert inspector.battery_missing.text() == "Not reported"
    finally:
        window._worker.shutdown()


# Dark and light share one geometry; Paper has thicker outlines.
@pytest.mark.parametrize(("width", "palette"), [(1180, DARK), (1600, PAPER)], ids=["1180-dark", "1600-paper"])
def test_cards_and_jog_bar_share_their_edges(qapp: QtWidgets.QApplication, width: int, palette: Palette) -> None:
    apply_theme(qapp, palette)  # the scrollbar width comes from the stylesheet
    window = _window(palette)
    try:
        window.resize(width, 760)
        window.show()
        for row, section in enumerate(window.sections):
            window.nav.setCurrentRow(row)
            qapp.processEvents()
            edges = {
                (widget.mapTo(window, QtCore.QPoint(0, 0)).x(), widget.width()) for widget in (section, window.jog_bar)
            }
            assert len(edges) == 1, (section.title, edges)
    finally:
        window.close()
        window._worker.shutdown()
        apply_theme(qapp, DARK)


def test_a_locked_page_is_dimmed_and_inert_except_for_the_way_out(qapp: QtWidgets.QApplication) -> None:
    from somfy_calib.ble.client import ConnectionState

    window = _window()
    try:
        for section in window.sections:
            section.apply_state(ConnectionState.DISCONNECTED, False, False)
            assert section.content.isEnabled() is not section.requires_auth, section.title
            assert section._dim.isEnabled() is section.requires_auth, section.title
            assert section.go_connect.isEnabled()
            section.apply_state(ConnectionState.AUTHENTICATED, True, False)
            assert section.content.isEnabled() and not section._dim.isEnabled(), section.title
    finally:
        window._worker.shutdown()


def test_scan_table_sorts_filters_and_never_connects_to_a_hidden_row(qapp: QtWidgets.QApplication) -> None:
    from PySide6.QtCore import Qt

    from somfy_calib.ble.client import ConnectionState
    from somfy_calib.gui.sections import ConnectSection
    from somfy_calib.protocol import ScanResult

    section = ConnectSection(DARK)
    section.apply_state(ConnectionState.DISCONNECTED, False, False)
    section.set_scan_results(
        [
            ScanResult("id-phone", "Phone", -9),
            ScanResult("id-far", "Sonesse2", -100, label_mac="4C:C2:06:AA:BB:02"),
            ScanResult("id-near", "Sonesse2", -60, label_mac="4C:C2:06:AA:BB:01"),
        ],
        3,
    )

    def shown() -> list[str]:
        return [section._result_at(row).address for row in section._visible_rows()]

    assert shown() == ["id-near", "id-far"]  # Somfy only, strongest first
    selected = section.selected_result()
    assert selected is not None and selected.address == "id-near"

    section.device_table.sortByColumn(2, Qt.SortOrder.AscendingOrder)
    assert shown() == ["id-far", "id-near"]  # the hidden phone stays hidden after sorting

    section.somfy_only.setChecked(False)
    assert shown() == ["id-far", "id-near", "id-phone"]

    section.filter_field.setText("4cc206aabb02")  # as printed on the label, without colons
    assert shown() == ["id-far"]
    selected = section.selected_result()
    assert selected is not None and selected.address == "id-far"

    section.filter_field.setText("nothing like this")
    assert section.selected_result() is None and not section.connect_button.isEnabled()


def test_only_unproven_panels_carry_a_chip_and_it_explains_itself(qapp: QtWidgets.QApplication) -> None:
    from somfy_calib.protocol import Confidence

    assert not Panel("Proven", Confidence.TESTED).findChildren(ConfidenceBadge)
    panel = Panel("Unproven", Confidence.REVERSE_ENGINEERED)
    (chip,) = panel.findChildren(ConfidenceBadge)
    assert chip.text() == "UNTESTED" and "real motor" in chip.toolTip()


def test_the_jog_button_a_calibration_step_needs_is_highlighted(qapp: QtWidgets.QApplication) -> None:
    window = _window()
    try:
        bar, calibrate = window.jog_bar, window.calibrate_section

        def cues() -> tuple[bool, bool]:
            return bar.up_button.property("cue") == "true", bar.down_button.property("cue") == "true"

        window._show_section("Calibrate")
        calibrate.mark_complete(0)
        assert cues() == (False, True)
        calibrate.mark_complete(1)
        assert cues() == (True, False)
        window._show_section("Move")  # the bar is shared: no leftover highlight on other pages
        assert cues() == (False, False)
    finally:
        window._worker.shutdown()


# ─── Control sizes and contrast, in every theme ──────────────────────────────


def _luminance(colour: str) -> float:
    c = QtGui.QColor(colour)
    r, g, b = c.redF(), c.greenF(), c.blueF()
    lin = [v / 12.92 if v <= 0.03928 else float(((v + 0.055) / 1.055) ** 2.4) for v in (r, g, b)]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def _contrast(a: str, b: str) -> float:
    hi, lo = sorted((_luminance(a), _luminance(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


@pytest.mark.parametrize("palette", THEMES, ids=THEME_IDS)
def test_text_and_text_on_accent_reach_4_5_to_1(palette: Palette) -> None:
    for surface in (palette.bg_base, palette.bg_raised, palette.bg_inset):
        for role in ("text_hi", "text_mid", "text_lo"):
            assert _contrast(getattr(palette, role), surface) >= 4.5, (palette.name, role, surface)
    assert _contrast(palette.on_accent, palette.accent) >= 4.5, "text on the primary button"
    assert _contrast(palette.on_accent, palette.accent_hover) >= 4.5, "text on the hovered primary button"
    assert _contrast(palette.accent_ink, palette.bg_raised) >= 3.0, "accent lines and tick boxes"
    for tone in ("danger", "verified", "experimental"):
        assert _contrast(getattr(palette, tone), palette.bg_raised) >= 4.5, (palette.name, tone)


def test_paper_ink_is_dark_enough_to_read() -> None:
    assert _contrast(PAPER.accent_ink, PAPER.bg_base) >= 4.5 and _contrast(PAPER.accent_ink, PAPER.bg_raised) >= 4.5


@pytest.mark.parametrize("palette", THEMES, ids=THEME_IDS)
def test_every_ordinary_control_renders_at_one_height(qapp: QtWidgets.QApplication, palette: Palette) -> None:
    """Buttons, segments and inputs share one height, and a thicker outline must not change it."""
    apply_theme(qapp, palette)
    try:
        heights: dict[str, int] = {}
        for variant in ("", "primary", "danger", "segment"):
            button = QtWidgets.QPushButton("Label")
            if variant:
                button.setProperty("variant", variant)
            button.ensurePolished()
            heights[f"button {variant}"] = button.sizeHint().height()
        line_edit = QtWidgets.QLineEdit()
        line_edit.ensurePolished()
        heights["line edit"] = line_edit.sizeHint().height()
        jog = QtWidgets.QPushButton("Open")
        jog.setProperty("variant", "jog")
        jog.ensurePolished()
        from somfy_calib.gui.sections import ConfigSection, MoveSection

        section = ConfigSection(palette)  # the combo box only takes its row's height inside a layout
        section.resize(700, 600)
        section.show()
        qapp.processEvents()
        heights["combo box"] = section.file_combo.height()
        heights["read button"] = section.read_button.height()
        move = MoveSection(palette)  # spin boxes are likewise sized by their row
        move.resize(700, 600)
        move.show()
        qapp.processEvents()
        heights["spin box"] = move.position_spin.height()
        heights["go button"] = move.goto_button.height()
        assert len(set(heights.values())) == 1, heights
        assert jog.sizeHint().height() == 78, "jog buttons keep their size"
        assert next(iter(heights.values())) == 44
    finally:
        apply_theme(qapp, DARK)


def test_paper_is_selectable_saved_and_not_overridden_by_the_system(qapp: QtWidgets.QApplication) -> None:
    from somfy_calib.gui.settings import Settings
    from somfy_calib.gui.style import resolve_palette

    path = os.path.join(tempfile.mkdtemp(), "settings.ini")

    def make() -> Settings:
        settings = Settings()
        settings._s = QtCore.QSettings(path, QtCore.QSettings.Format.IniFormat)
        return settings

    window = _window()
    try:
        names = [action.text() for action in window.findChildren(QtGui.QAction) if action.isCheckable()]
        assert names == ["Match system", "Light", "Dark", "Paper (like the guide)"]
        window._set_theme(ThemeMode.PAPER)
        assert window._palette is PAPER
    finally:
        window._worker.shutdown()
    first = make()
    first.theme = ThemeMode.PAPER
    first.sync()
    assert make().theme is ThemeMode.PAPER
    assert resolve_palette(ThemeMode.PAPER) is PAPER
    for prefers_dark in (True, False):
        with patch("somfy_calib.gui.style.system_prefers_dark", return_value=prefers_dark):
            assert resolve_palette(ThemeMode.PAPER) is PAPER


@pytest.mark.parametrize("palette", THEMES, ids=THEME_IDS)
def test_badges_step_dots_and_pills_render_in_every_theme(qapp: QtWidgets.QApplication, palette: Palette) -> None:
    from somfy_calib.protocol import Confidence

    apply_theme(qapp, palette)
    try:
        heights = set()
        for confidence in Confidence:
            rounded, height = _is_pill(ConfidenceBadge(confidence))
            assert rounded, (palette.name, confidence.name)
            heights.add(height)
        assert len(heights) == 1
        from somfy_calib.gui.widgets import StepDot

        dot = StepDot(2, palette)
        dot.set_state("active")
        image = dot.grab().toImage()
        assert _pixel(image, 12, 3) == palette.accent.lower() or _pixel(image, 4, 12) == palette.accent.lower()
    finally:
        apply_theme(qapp, DARK)


def test_saved_device_is_shown_as_last_used_until_connected(qapp: QtWidgets.QApplication) -> None:
    from somfy_calib.ble.client import ConnectionState

    window = _window()
    try:
        window._device_name, window._device_address = "Sonesse2", "A1B2C3D4-0000-4000-8000-000000000001"
        window._refresh_state()
        assert window.device_chip.text().startswith("Last used: Sonesse2")
        assert window.log_panel.inspector.device_value.text() == "—"
        window._worker._state = ConnectionState.AUTHENTICATED
        window._refresh_state()
        assert window.device_chip.text().startswith("Sonesse2")
        assert window.log_panel.inspector.device_value.text() == "Sonesse2"
        assert window.theme_button.menu() is window.theme_menu
    finally:
        window._worker.shutdown()


def test_unticking_remember_removes_a_pin_saved_earlier(qapp: QtWidgets.QApplication) -> None:
    window = _window()
    try:
        monkeypatch_attr(window._worker, "submit", lambda *_a, **_k: True)
        window._on_authenticate("123456")
        assert window._settings.pin == "123456"
        window.connect_section.remember_pin.setChecked(False)
        window._on_authenticate("123456")
        assert window._settings.pin == ""
    finally:
        window._worker.shutdown()


def test_the_version_is_shown_in_the_title_and_in_about(qapp: Any) -> None:
    from importlib.metadata import version

    from somfy_calib.gui import help_content

    installed = version("somfy-calib")
    assert _window().windowTitle().endswith(f" {installed}")
    assert f"Version {installed}" in help_content.ABOUT_HTML
