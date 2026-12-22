"""The main window: header, nav rail, stacked sections, jog bar and log column.

This is the only place that knows about both the GUI and the BLE worker. Sections emit
intent signals; this class turns them into coroutines submitted to the worker thread and
routes results back.
"""

from __future__ import annotations

from typing import Any, Callable

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QAction, QActionGroup, QCloseEvent, QColor
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QSizePolicy,
    QSplitter,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from .. import __version__
from ..ble.client import ConnectionState, LogEntry, LogLevel, SomfyClient
from ..ble.worker import BleWorker
from ..protocol import (
    APPLICATION_KEY,
    MAX_POSITION,
    ON_MACOS,
    Direction,
    Limit,
    RangeMode,
    Rotation,
    encode_field_write_from_text,
    parse_hex,
)
from . import help_content
from .dialogs import (
    CONFIG_RANGE_RESET,
    DELIVERY_MODE,
    FACTORY_RESET,
    LEAVE_NETWORK,
    DestructiveAction,
    DestructiveConfirmDialog,
    HelpDialog,
    scrollable,
)
from .icons import clear_cache, icon
from .logpanel import LogPanel
from .sections import (
    CalibrateSection,
    ConfigSection,
    ConnectSection,
    DangerSection,
    DeviceSection,
    MoveSection,
    RawSection,
    Section,
    ZigbeeSection,
)
from .settings import Settings
from .style import apply_theme, resolve_palette
from .tokens import H_HEADER, S12, S16, W_LOG_PANEL, W_NAV_RAIL, Palette, ThemeMode
from .widgets import JogBar, button, content_column, label

SCROLLBAR_WIDTH = 10  # matches QScrollBar:vertical in style.py


class MainWindow(QMainWindow):
    """The application window."""

    def __init__(self, worker: BleWorker, settings: Settings, palette: Palette) -> None:
        super().__init__()
        self._worker = worker
        self._settings = settings
        self._palette = palette
        self._device_name = settings.device_name
        self._device_address = settings.device_address
        self._help_dialogs: dict[str, HelpDialog] = {}
        self._pending_position: int | None = None
        self._pending_jog: int | None = None
        self._pending_step: int | None = None
        # Accumulated estimate of commanded position. Never a measurement — the motor does
        # not report position over BLE — and the UI says so.
        self._estimated_position: int = 0

        self.setWindowTitle(f"Somfy Sonesse2 Calibration Tool {__version__}")
        self.setMinimumSize(QSize(1180, 760))

        self._build_ui()
        self._build_menus()
        self._wire_sections()
        self._wire_worker()
        self._restore_settings()
        self._refresh_state()

    # ─── Construction ───────────────────────────────────────────────────────

    def _build_ui(self) -> None:
        central = QWidget()
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        root.addWidget(self._build_header())

        # Always present, never hidden: toggling visibility would shift the whole layout
        # by 3px on every single operation. Only the indeterminate animation is toggled.
        self.progress = QProgressBar()
        self.progress.setTextVisible(False)
        self.progress.setRange(0, 1)
        self.progress.setValue(0)
        root.addWidget(self.progress)

        self.splitter = QSplitter(Qt.Orientation.Horizontal)
        self.splitter.setChildrenCollapsible(False)
        self.splitter.setHandleWidth(1)

        self.nav = QListWidget()
        self.nav.setObjectName("NavRail")
        # Not setFixedWidth: that makes the splitter handle beside it silently undraggable,
        # which reads as a broken control. A tight min/max keeps the intended width while
        # leaving the handle honest.
        self.nav.setMinimumWidth(W_NAV_RAIL)
        self.nav.setMaximumWidth(W_NAV_RAIL + 80)
        self.nav.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.splitter.addWidget(self.nav)

        centre = QWidget()
        centre_layout = QVBoxLayout(centre)
        centre_layout.setContentsMargins(S16, S16, S16, S16)
        centre_layout.setSpacing(S12)

        self.stack = QStackedWidget()
        self.sections: list[Section] = []
        for factory in (
            ConnectSection,
            DeviceSection,
            MoveSection,
            CalibrateSection,
            ConfigSection,
            ZigbeeSection,
            RawSection,
            DangerSection,
        ):
            section = factory(self._palette)
            self.sections.append(section)
            holder, layout = content_column()
            layout.addWidget(section)
            self.stack.addWidget(scrollable(holder))

            item = QListWidgetItem(section.title)
            item.setIcon(icon(section.nav_icon, self._palette.text_mid, 15))
            self.nav.addItem(item)

        centre_layout.addWidget(self.stack, 1)

        self.jog_bar = JogBar(self._palette)
        # Same column as the cards above, so both share their left and right edges.
        jog_holder, jog_layout = content_column()
        jog_layout.addWidget(self.jog_bar)
        gutter = QHBoxLayout()
        gutter.setContentsMargins(0, 0, SCROLLBAR_WIDTH, 0)
        gutter.addWidget(jog_holder)
        centre_layout.addLayout(gutter)
        self.splitter.addWidget(centre)

        self.log_panel = LogPanel(self._palette)
        self.log_panel.setMinimumWidth(300)
        self.splitter.addWidget(self.log_panel)
        self.splitter.setSizes([W_NAV_RAIL, 700, W_LOG_PANEL])
        self.splitter.setStretchFactor(1, 1)

        root.addWidget(self.splitter, 1)
        self.setCentralWidget(central)

        self.nav.currentRowChanged.connect(self.stack.setCurrentIndex)
        self.nav.setCurrentRow(0)
        self.nav.currentRowChanged.connect(lambda _row: self._update_cue())

    def _build_header(self) -> QFrame:
        from .widgets import ConnectionStepper

        header = QFrame()
        header.setObjectName("HeaderBar")
        header.setFixedHeight(H_HEADER)
        layout = QHBoxLayout(header)
        layout.setContentsMargins(S16, 0, S16, 0)
        layout.setSpacing(S12)

        mark = QLabel("Sonesse2 Calib")
        mark.setObjectName("AppMark")
        layout.addWidget(mark)

        self.device_chip = QLabel("No device")
        self.device_chip.setObjectName("DeviceChip")
        # Without this the label takes the full header height and reads as a big rounded
        # box rather than a chip.
        self.device_chip.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)
        layout.addWidget(self.device_chip)
        layout.addStretch(1)

        self.stepper = ConnectionStepper(self._palette)
        layout.addWidget(self.stepper)
        layout.addStretch(1)

        self.header_status = label("", "meta")
        layout.addWidget(self.header_status)

        self.theme_button = button("Theme", "ghost", "Match system, Light, Dark or Paper (like the guide)")
        layout.addWidget(self.theme_button)
        return header

    def _build_menus(self) -> None:
        menubar = self.menuBar()

        device_menu = menubar.addMenu("&Device")
        self.action_scan = QAction("Scan for motors", self)
        self.action_scan.setShortcut("Ctrl+R")
        self.action_scan.triggered.connect(lambda: self.nav.setCurrentRow(0))
        device_menu.addAction(self.action_scan)
        device_menu.addSeparator()
        action_disconnect = QAction("Disconnect", self)
        action_disconnect.triggered.connect(self._on_disconnect)
        device_menu.addAction(action_disconnect)

        view_menu = menubar.addMenu("&View")
        # One menu, shown both under View and from the header's Theme button.
        self.theme_menu = view_menu.addMenu("Theme")
        self.theme_button.setMenu(self.theme_menu)
        theme_group = QActionGroup(self)
        theme_group.setExclusive(True)
        current = self._settings.theme
        for mode, name in (
            (ThemeMode.SYSTEM, "Match system"),
            (ThemeMode.LIGHT, "Light"),
            (ThemeMode.DARK, "Dark"),
            (ThemeMode.PAPER, "Paper (like the guide)"),
        ):
            action = QAction(name, self, checkable=True)
            action.setChecked(mode is current)
            action.triggered.connect(lambda _checked=False, m=mode: self._set_theme(m))
            theme_group.addAction(action)
            self.theme_menu.addAction(action)

        help_menu = menubar.addMenu("&Help")
        for title, body in (
            (help_content.LIMITS_TITLE, help_content.LIMITS_HTML),
            (help_content.ZHA_TITLE, help_content.ZHA_HTML),
            (help_content.BUTTON_TITLE, help_content.BUTTON_HTML),
        ):
            action = QAction(title, self)
            action.triggered.connect(lambda _checked=False, t=title, b=body: self._show_help(t, b))
            help_menu.addAction(action)
        help_menu.addSeparator()
        about = QAction(help_content.ABOUT_TITLE, self)
        about.triggered.connect(lambda: self._show_help(help_content.ABOUT_TITLE, help_content.ABOUT_HTML))
        help_menu.addAction(about)

    def _show_help(self, title: str, body: str) -> None:
        """Show a help topic, reusing an existing window for that topic.

        Two attributes matter here. Without ``WA_QuitOnClose=False`` a help window keeps
        the whole application alive after the main window closes — the BLE thread stops,
        the main window vanishes, and the process lingers showing only Help until it is
        force-quit. Without deduplication, opening a topic twice gives two identical
        windows and the list grows for the lifetime of the session.
        """
        existing = self._help_dialogs.get(title)
        if existing is not None:
            existing.show()
            existing.raise_()
            existing.activateWindow()
            return
        dialog = HelpDialog(title, body, self._palette, self)
        dialog.setAttribute(Qt.WidgetAttribute.WA_QuitOnClose, False)
        self._help_dialogs[title] = dialog
        dialog.show()

    # ─── Section wiring ─────────────────────────────────────────────────────

    @property
    def connect_section(self) -> ConnectSection:
        return self.sections[0]  # type: ignore[return-value]

    @property
    def device_section(self) -> DeviceSection:
        return self.sections[1]  # type: ignore[return-value]

    @property
    def move_section(self) -> MoveSection:
        return self.sections[2]  # type: ignore[return-value]

    @property
    def calibrate_section(self) -> CalibrateSection:
        return self.sections[3]  # type: ignore[return-value]

    @property
    def config_section(self) -> ConfigSection:
        return self.sections[4]  # type: ignore[return-value]

    @property
    def zigbee_section(self) -> ZigbeeSection:
        return self.sections[5]  # type: ignore[return-value]

    @property
    def raw_section(self) -> RawSection:
        return self.sections[6]  # type: ignore[return-value]

    @property
    def danger_section(self) -> DangerSection:
        return self.sections[7]  # type: ignore[return-value]

    def _wire_sections(self) -> None:
        for section in self.sections:
            section.go_connect.clicked.connect(lambda: self.nav.setCurrentRow(0))

        cs = self.connect_section
        cs.scan_requested.connect(self._on_scan)
        cs.connect_requested.connect(self._on_connect)
        cs.disconnect_requested.connect(self._on_disconnect)
        cs.authenticate_requested.connect(self._on_authenticate)
        cs.identify_requested.connect(self._on_identify)
        cs.auth_confirmed.connect(self._on_auth_confirmed)
        cs.forget_pin_requested.connect(self._on_forget_pin)
        cs.section_requested.connect(self._show_section)

        ds = self.device_section
        ds.refresh_requested.connect(self._on_read_info)
        ds.services_requested.connect(self._on_list_services)

        ms = self.move_section
        ms.goto_requested.connect(self._on_goto)
        ms.orientation_requested.connect(self._on_orientation)
        ms.open_requested.connect(lambda: self._submit("Open", lambda c: c.send(_open())))
        ms.close_requested.connect(lambda: self._submit("Close", lambda c: c.send(_close())))
        ms.tilt_read_requested.connect(self._on_tilt_read)

        cal = self.calibrate_section
        cal.range_requested.connect(self._on_range)
        cal.limit_requested.connect(self._on_limit)
        cal.direction_requested.connect(self._on_direction)
        cal.tilt_jog_requested.connect(self._on_tilt_jog)
        # Progress changes which limit button is legal, so re-evaluate enablement.
        cal.sequence_advanced.connect(self._refresh_state)
        cal.section_requested.connect(self._show_section)

        cfg = self.config_section
        cfg.read_requested.connect(self._on_config_read)
        cfg.write_requested.connect(self._on_config_write)

        self.zigbee_section.leave_network_requested.connect(lambda: self._on_destructive(LEAVE_NETWORK))
        self.raw_section.raw_read_requested.connect(self._on_raw_read)
        self.raw_section.raw_write_requested.connect(self._on_raw_write)

        dz = self.danger_section
        dz.factory_reset_requested.connect(lambda: self._on_destructive(FACTORY_RESET))
        dz.leave_network_requested.connect(lambda: self._on_destructive(LEAVE_NETWORK))
        dz.delivery_mode_requested.connect(lambda: self._on_destructive(DELIVERY_MODE))

        self.jog_bar.jog_up.connect(lambda step: self._on_jog(Direction.UP, step))
        self.jog_bar.jog_down.connect(lambda step: self._on_jog(Direction.DOWN, step))
        self.jog_bar.stop_pressed.connect(self._on_stop)
        self.jog_bar.position_requested.connect(self._on_goto)

    def _show_section(self, title: str) -> None:
        self.nav.setCurrentRow([section.title for section in self.sections].index(title))

    def _wire_worker(self) -> None:
        self._worker.log_entry.connect(self._on_log)
        self._worker.task_finished.connect(self._on_task_finished)
        self._worker.task_failed.connect(self._on_task_failed)
        self._worker.state_changed.connect(lambda _state: self._refresh_state())
        self._worker.busy_changed.connect(self._on_busy_changed)
        self._worker.disconnected.connect(self._on_unexpected_disconnect)

    def _restore_settings(self) -> None:
        geometry = self._settings.geometry
        if geometry is not None:
            self.restoreGeometry(geometry)
        splitter_state = self._settings.splitter_state
        if splitter_state is not None:
            self.splitter.restoreState(splitter_state)

        cs = self.connect_section
        cs.pin_field.setText(self._settings.pin)
        cs.somfy_only.setChecked(self._settings.somfy_only)
        cs.scan_seconds.setValue(int(self._settings.scan_seconds))
        if self._device_address:
            cs.manual_field.setPlaceholderText(f"Last used: {self._device_address}")
        self.jog_bar.set_step(self._settings.step)

        section = max(0, min(len(self.sections) - 1, self._settings.section))
        self.nav.setCurrentRow(section)

        # Danger Zone is collapsed and disarmed on every launch, deliberately not
        # remembered — see docs/DESIGN.md.
        self.danger_section.collapse()

    # ─── Task submission ────────────────────────────────────────────────────

    def _submit(self, name: str, factory: Callable[[SomfyClient], Any], interruptible: bool = True) -> bool:
        return self._worker.submit(name, factory, interruptible=interruptible)

    # ─── Connect section handlers ───────────────────────────────────────────

    def _on_scan(self, somfy_only: bool, duration: float) -> None:
        self._settings.somfy_only = somfy_only
        self._settings.scan_seconds = duration
        self._submit("scan", lambda c: c.scan_with_total(duration, False))  # the table filters, so unticking is instant

    def _on_connect(self, address: str, name: str) -> None:
        if not address:
            return
        self._device_address = address
        self._device_name = name
        self._update_device_chip()
        self._submit("connect", lambda c: c.connect(address))

    def _on_disconnect(self) -> None:
        self._submit("disconnect", lambda c: c.disconnect())

    def _on_authenticate(self, pin: str) -> None:
        if not pin:
            self._warn("Enter the PIN", "The PIN is printed on the motor's label. It is a decimal number.")
            return
        try:
            from ..protocol import encode_pin

            encode_pin(pin)
        except ValueError as exc:
            self._warn("That PIN cannot be sent", str(exc))
            return
        if self.connect_section.remember_pin.isChecked():
            self._settings.pin = pin
        else:
            self._settings.forget_pin()
        # A new PIN needs a new jog; the last one proved only the previous PIN.
        self.connect_section.reset_confirmation()
        self._submit("authenticate", lambda c: c.authenticate(pin))

    def _on_identify(self) -> None:
        self._submit("identify", lambda c: c.identify())

    def _on_auth_confirmed(self) -> None:
        self._worker.confirm_authentication()
        self._on_log(
            LogEntry(
                LogLevel.OK,
                "Authentication verified — the rest of the app is now unlocked",
                "Pick what to do next on the Connect page.",
            )
        )
        # Fill in battery, firmware and EUI64 now; they used to stay blank until you found the button.
        self._on_read_info()
        self._refresh_state()

    def _on_forget_pin(self) -> None:
        self._settings.forget_pin()
        self.connect_section.pin_field.clear()
        self._on_log(LogEntry(LogLevel.INFO, "Stored PIN cleared"))

    # ─── Other section handlers ─────────────────────────────────────────────

    def _on_read_info(self) -> None:
        self._submit("device-info", lambda c: c.read_device_info())

    def _on_list_services(self) -> None:
        self._submit("services", lambda c: c.discover_services())

    def _on_jog(self, direction: Direction, step: int) -> None:
        self._settings.step = step
        # Positive = closing (down). Applied only once the write succeeds.
        if self._submit(f"jog-{direction.value}", lambda c: c.move(direction, step)):
            self._pending_jog = step if direction is Direction.DOWN else -step

    def _on_stop(self) -> None:
        self.jog_bar.release_hold()
        self.jog_bar.set_position(None)
        self._pending_jog = None
        self._pending_position = None
        self._worker.submit_stop()

    def _on_goto(self, position: int) -> None:
        # The gauge advances only once the write succeeds — its whole purpose is to make
        # "the motor is not actually moving" visible, which it cannot do if it moves
        # optimistically.
        if self._submit("goto", lambda c: c.goto(position)):
            self._pending_position = position
        else:
            self.jog_bar.set_position(None)  # dropped as busy: do not show it as sent

    def _on_orientation(self, percent: int) -> None:
        self._submit("orientation", lambda c: c.orientation(percent))

    def _on_tilt_read(self) -> None:
        from ..protocol.uuids import CHAR_TILT_POSITION

        self._submit("tilt-read", lambda c: c.read(CHAR_TILT_POSITION))

    def _on_range(self, mode: RangeMode) -> None:
        self._pending_step = 0 if mode is RangeMode.START else None
        self._submit("range", lambda c: c.configure_range(mode))

    def _on_limit(self, limit: Limit) -> None:
        self._pending_step = 1 if limit is Limit.LOWER else 2
        self._submit("limit", lambda c: c.set_limit(limit))

    def _log_calibration_hint(self, was_upper: bool) -> None:
        """Say what to expect next, and what to check if it does not happen.

        This is the app's defining failure mode: the motor accepts the write and does
        nothing, so there is no error to report. Silence after a successful command is
        exactly when the user most needs to be told what it might mean.
        """
        if was_upper:
            self._on_log(
                LogEntry(
                    LogLevel.OK,
                    "Top sent — the blind should now move a little by itself",
                    "That jog is the motor confirming calibration is complete. If it does not jog, the "
                    "limits did not take: read the motor config file and check LiftRange. A plausible "
                    "number means they stored; null or 0 means they did not.",
                )
            )
            return
        self._on_log(
            LogEntry(
                LogLevel.OK,
                "Bottom sent — now set the top",
                "Hold Up to drive the blind to where it should stop when opening, then save it. "
                "If the blind is not moving at all, confirm the PIN with Identify first.",
            )
        )

    def _on_direction(self, rotation: Rotation) -> None:
        self._submit("direction", lambda c: c.set_direction(rotation))

    def _on_tilt_jog(self, direction: Direction, step: int, release: int) -> None:
        self._submit("tilt-jog", lambda c: c.move_tilt(direction, step, release))

    def _on_config_read(self, key: str) -> None:
        self._submit("config-read", lambda c: c.read_config_file(key))

    def _on_config_write(self, key: str, field: str, value: str) -> None:
        try:
            payload = encode_field_write_from_text(field, value)
        except ValueError as exc:
            self._warn("Cannot encode that value", str(exc))
            return
        # Writing Application destroys the calibration outright, which costs the user more
        # than leaving the Zigbee network does — so it gets the same typed-token gate that
        # leave-network has, rather than a weaker one.
        if field == APPLICATION_KEY:
            dialog = DestructiveConfirmDialog(CONFIG_RANGE_RESET, self._palette, self)
            accepted = dialog.exec() == int(dialog.DialogCode.Accepted)
            dialog.deleteLater()
            if not accepted:
                return
        else:
            confirm = QMessageBox(self)
            confirm.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
            confirm.setIcon(QMessageBox.Icon.Warning)
            confirm.setWindowTitle("Write config field")
            confirm.setText(f"Write {field} = {value or 'null'} to the {key} config file?")
            confirm.setInformativeText("The motor must be power-cycled for the change to take effect.")
            confirm.setStandardButtons(QMessageBox.StandardButton.Cancel | QMessageBox.StandardButton.Ok)
            confirm.setDefaultButton(QMessageBox.StandardButton.Cancel)
            if confirm.exec() != QMessageBox.StandardButton.Ok:
                return
        self._submit(
            "config-write",
            lambda c: c.write_config_field(key, field, payload),
            interruptible=False,
        )

    def _on_raw_read(self, prefix: str) -> None:
        if not prefix:
            return
        self._submit("raw-read", lambda c: c.raw_read(prefix))

    def _on_raw_write(self, prefix: str, hex_text: str, response: bool) -> None:
        if not prefix:
            return
        try:
            payload = parse_hex(hex_text)
        except ValueError as exc:
            self._warn("Cannot parse those bytes", str(exc))
            return
        self._submit("raw-write", lambda c: c.raw_write(prefix, payload, response=response))

    def _on_destructive(self, action: DestructiveAction) -> None:
        dialog = DestructiveConfirmDialog(action, self._palette, self)
        accepted = dialog.exec() == int(dialog.DialogCode.Accepted)
        dialog.deleteLater()
        if not accepted:
            return
        if action is FACTORY_RESET:
            self._submit("factory-reset", lambda c: c.factory_reset())
        elif action is LEAVE_NETWORK:
            self._submit("leave-network", lambda c: c.leave_network())
        elif action is DELIVERY_MODE:
            self._submit("delivery-mode", lambda c: c.delivery_mode())
        self.danger_section.collapse()

    # ─── Worker callbacks ───────────────────────────────────────────────────

    def _on_log(self, entry: LogEntry) -> None:
        self.log_panel.append(entry)

    def _on_busy_changed(self, busy: bool) -> None:
        # range (0, 0) is Qt's indeterminate "busy" animation; (0, 1) at value 0 is an
        # empty, static bar. Same footprint either way, so nothing moves.
        self.progress.setRange(0, 0 if busy else 1)
        self.progress.setValue(0)
        self.stepper.set_busy(busy)
        self._refresh_state()

    def _on_task_finished(self, name: str, result: object) -> None:
        """Route a completed task to its handler.

        A dispatch table rather than a chain: every entry here is "the motor accepted this,
        so now update the UI", and keeping them separate is what stops a UI element being
        updated on the *click* instead of on the result — which is how the calibration
        checkmarks came to report success for a motor that was ignoring every command.
        """
        handler = self._task_handlers().get(name)
        if handler is not None:
            handler(result)
        self._refresh_state()

    def _task_handlers(self) -> dict[str, Callable[[Any], None]]:
        return {
            "scan": self._handle_scan_result,
            "device-info": self._handle_device_info,
            "config-read": self._handle_config_read,
            "raw-read": lambda r: self._handle_bytes(r, self.raw_section.set_read_result),
            "tilt-read": lambda r: self._handle_bytes(r, self.move_section.set_tilt_raw),
            "goto": lambda _r: self._handle_goto(),
            "jog-up": lambda _r: self._handle_jog_completed(Direction.UP),
            "jog-down": lambda _r: self._handle_jog_completed(Direction.DOWN),
            "identify": lambda _r: self.connect_section.note_identify_ran(),
            "range": lambda _r: self._handle_step_completed(),
            "limit": lambda _r: self._handle_limit_completed(),
            "connect": lambda _r: self._handle_connected(),
            "disconnect": lambda _r: self._handle_disconnect_finished(),
        }

    def _handle_scan_result(self, result: Any) -> None:
        if not isinstance(result, tuple):
            return
        results, total = result
        self.connect_section.set_scan_results(list(results), int(total))
        if self._device_address:
            self.connect_section.select_address(self._device_address)

    def _handle_connected(self) -> None:
        # The link can drop again before this runs; do not overwrite "Connection lost".
        if self._worker.state is ConnectionState.DISCONNECTED:
            return
        self.header_status.setText("Connected")
        self._settings.device_address = self._device_address
        self._settings.device_name = self._device_name

    def _handle_device_info(self, result: Any) -> None:
        from ..protocol import DeviceInfo

        if not isinstance(result, DeviceInfo):
            return
        self.device_section.set_info(result)
        self.log_panel.inspector.set_info(result)
        if result.device_name:
            self._device_name = result.device_name
            self._update_device_chip()

    def _handle_config_read(self, result: Any) -> None:
        from ..protocol import ConfigFileContents

        if isinstance(result, ConfigFileContents):
            self.config_section.set_contents(result)

    @staticmethod
    def _handle_bytes(result: Any, sink: Callable[[bytes], None]) -> None:
        if isinstance(result, (bytes, bytearray)):
            sink(bytes(result))

    def _handle_goto(self) -> None:
        if self._pending_position is None:
            return
        self._estimated_position = self._pending_position
        self.jog_bar.set_position(self._estimated_position)
        self._pending_position = None

    def _handle_jog_completed(self, direction: Direction) -> None:
        """Advance the estimate, then take the next step if the button is still held."""
        self._handle_jog()
        # Self-pacing: requesting the next step only now means the repeat rate matches
        # whatever the motor and the radio can actually sustain, instead of overrunning the
        # worker's single-in-flight rule and generating "Busy" warnings.
        #
        # continue_hold() re-emits jog_up/jog_down, which is already wired to _on_jog — so
        # it submits by itself. Calling _on_jog here as well would double every step and
        # drive the blind at twice the rate the step size says.
        self.jog_bar.continue_hold(direction)

    def _handle_jog(self) -> None:
        """Accumulate commanded displacement.

        The motor does not report position over BLE, so this is an estimate of what we have
        asked for — the panel labels it as such. Without it the gauge shows "?" for the
        whole limit-setting flow, which is the one flow it exists for.
        """
        if self._pending_jog is None:
            return
        self._estimated_position = max(0, min(MAX_POSITION, self._estimated_position + self._pending_jog))
        # How far a jog step goes in percent is unknown, so a figure here would be made up.
        self.jog_bar.set_position(None)
        self._pending_jog = None

    def _handle_step_completed(self) -> None:
        if self._pending_step is None:
            return
        self.calibrate_section.mark_complete(self._pending_step)
        self._pending_step = None

    def _handle_limit_completed(self) -> None:
        was_upper = self._pending_step == 2
        self._handle_step_completed()
        self._log_calibration_hint(was_upper)

    def _handle_disconnect_finished(self) -> None:
        self._reset_after_disconnect()
        self.header_status.setText("Disconnected")

    def _on_task_failed(self, name: str, message: str) -> None:
        self.header_status.setText(f"{name} failed")
        if name == "goto":
            self._pending_position = None
            self.jog_bar.set_position(None)
        if name.startswith("jog-"):
            # Stop repeating on failure. A held button that keeps retrying a failing write
            # would fill the log and keep the app busy for as long as the finger stays down.
            self.jog_bar.release_hold()
            self._pending_jog = None
        if name in ("connect", "authenticate"):
            self._warn(f"{name.title()} failed", self._explain_failure(name, message))
        self._refresh_state()

    def _explain_failure(self, name: str, message: str) -> str:
        if name == "connect":
            extra = (
                "\n\nCommon causes:\n"
                "• Another BLE client is connected — BLE links are 1:1, so a phone or an ESPHome Bluetooth proxy will "
                "block this.\n"
                "• The motor stopped advertising. Power-cycle it and connect within about 30 seconds."
            )
            if ON_MACOS:
                extra += (
                    "\n• You entered a MAC address. macOS cannot connect by MAC; pick the motor from a scan instead."
                )
            return message + extra
        return message

    def _on_unexpected_disconnect(self) -> None:
        self._reset_after_disconnect()
        self.header_status.setText("Connection lost")

    def _reset_after_disconnect(self) -> None:
        self.log_panel.inspector.clear_info()
        self.calibrate_section.reset_progress()
        self.jog_bar.set_position(None)
        self.connect_section.reset_confirmation()
        self.jog_bar.release_hold()
        self._estimated_position = 0
        self._pending_jog = None
        self._pending_step = None
        self.danger_section.collapse()
        self._refresh_state()

    # ─── State ──────────────────────────────────────────────────────────────

    def _update_cue(self) -> None:
        on_page = self.sections[self.nav.currentRow()] is self.calibrate_section
        self.jog_bar.set_cue(self.calibrate_section.cue if on_page else None)

    def _refresh_state(self) -> None:
        # Deliberately the worker's cached snapshot, not worker.client.state: that
        # property reaches CoreBluetooth, which must not be touched from this thread.
        state = self._worker.state
        confirmed = self._worker.auth_confirmed
        busy = self._worker.is_busy

        self.stepper.set_state(state, confirmed)
        self.log_panel.inspector.set_state(state, confirmed)
        # The saved device is only a suggestion for the next scan, so it is not shown as the
        # current motor until the app is actually connected to it.
        live = state is not ConnectionState.DISCONNECTED
        self.log_panel.inspector.set_device(self._device_name if live else None, self._device_address if live else None)
        self._update_device_chip(live)

        for section in self.sections:
            section.apply_state(state, confirmed, busy)

        connected = state in (ConnectionState.CONNECTED, ConnectionState.AUTHENTICATED)
        # Jogging is the same category of command as the Move section's controls, which are
        # gated on a *confirmed* PIN. Enabling UP/DOWN on the bare AUTHENTICATED state made
        # the always-visible jog bar live while the section above it was still locked and
        # saying so. STOP keeps its deliberate bypass — it must be reachable whenever the
        # motor might be moving.
        may_move = self.move_section.is_unlocked(state, confirmed)
        # Deliberately not `and not busy`: a jog is in flight for most of the time the
        # button is held, and disabling a pressed button releases it, which would end the
        # hold after one step. See JogBar.set_enabled_state.
        self.jog_bar.set_enabled_state(may_move, connected)
        self._update_cue()

        for row in range(self.nav.count()):
            item = self.nav.item(row)
            section = self.sections[row]
            locked = section.requires_auth and not section.is_unlocked(state, confirmed)
            # Greyed but still clickable: the section itself says what is missing.
            item.setForeground(QColor(self._palette.text_lo if locked else self._palette.text_hi))
            item.setToolTip("Connect to a motor first" if locked else "")
            item.setIcon(
                icon(
                    "lock" if locked else section.nav_icon,
                    self._palette.text_lo if locked else self._palette.text_mid,
                    15,
                )
            )

    def _update_device_chip(self, live: bool | None = None) -> None:
        if live is None:
            live = self._worker.state is not ConnectionState.DISCONNECTED
        if not self._device_address:
            self.device_chip.setText("No device")
            self.device_chip.setToolTip("")
            return
        text = (
            f"{self._device_name}  ·  {self._device_address[:8]}…"
            if self._device_name
            else self._device_address[:20] + "…"
        )
        self.device_chip.setText(text if live else f"Last used: {text}")
        self.device_chip.setToolTip(
            self._device_address
            if live
            else f"{self._device_address}\nNot connected. Scan picks this motor again if it is found."
        )

    def _warn(self, title: str, message: str) -> None:
        box = QMessageBox(self)
        box.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        box.setIcon(QMessageBox.Icon.Warning)
        box.setWindowTitle(title)
        box.setText(title)
        box.setInformativeText(message)
        box.exec()

    # ─── Theme ──────────────────────────────────────────────────────────────

    def _set_theme(self, mode: ThemeMode) -> None:
        self._settings.theme = mode
        self.apply_palette(resolve_palette(mode))

    def apply_palette(self, palette: Palette) -> None:
        self._palette = palette
        clear_cache()
        app = QApplication.instance()
        if isinstance(app, QApplication):
            apply_theme(app, palette)

        self.stepper.set_palette_colors(palette)
        self.jog_bar.set_palette_colors(palette)
        self.log_panel.set_palette_colors(palette)
        for section in self.sections:
            section.set_palette_colors(palette)
        for dialog in self._help_dialogs.values():
            dialog.set_palette_colors(palette)
        self._refresh_state()

    # ─── Shutdown ───────────────────────────────────────────────────────────

    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802 - Qt naming
        # Quitting cancels whatever is in flight. For a jog or a read that costs nothing;
        # for a config write it can leave the motor with a committed-but-unclosed
        # configuration file, which is the one outcome in this app that a power cycle does
        # not reliably repair. So that case asks rather than assuming.
        if not self._worker.in_flight_is_interruptible:
            box = QMessageBox(self)
            box.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
            box.setIcon(QMessageBox.Icon.Warning)
            box.setWindowTitle("Configuration write in progress")
            box.setText("A configuration write is still in progress.")
            box.setInformativeText(
                "Quitting now interrupts it partway through. The motor may be left with a "
                "partially written configuration file, which a power cycle will not "
                "necessarily repair.\n\nThe write takes a few seconds. Waiting is safer."
            )
            box.setStandardButtons(QMessageBox.StandardButton.Cancel | QMessageBox.StandardButton.Discard)
            box.button(QMessageBox.StandardButton.Discard).setText("Quit anyway")
            box.setDefaultButton(QMessageBox.StandardButton.Cancel)
            if box.exec() != QMessageBox.StandardButton.Discard:
                event.ignore()
                return

        for dialog in self._help_dialogs.values():
            dialog.close()
        self._help_dialogs.clear()
        # Hide before shutting the worker down: shutdown() blocks this thread waiting for a
        # clean disconnect, and a window that is still on screen during that wait looks
        # like a beachball.
        self.hide()
        self._settings.geometry = self.saveGeometry()
        self._settings.splitter_state = self.splitter.saveState()
        self._settings.section = self.nav.currentRow()
        self._settings.step = self.jog_bar.step
        self._settings.sync()
        self._worker.shutdown()
        super().closeEvent(event)


def _open() -> Any:
    from ..protocol import open_venetian

    return open_venetian()


def _close() -> Any:
    from ..protocol import close_venetian

    return close_venetian()


__all__ = ["MainWindow"]
