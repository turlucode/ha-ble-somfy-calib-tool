"""The content sections shown in the centre column.

Each section is a self-contained widget that emits intent signals. It never touches the BLE
worker itself — the main window wires signals to submitted tasks. That keeps every section
testable in isolation and keeps threading concerns in one place.
"""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QGraphicsOpacityEffect,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..ble.client import ConnectionState
from ..protocol import (
    APPLICATION_KEY,
    CONFIG_FILES,
    MAX_POSITION,
    ON_MACOS,
    Confidence,
    ConfigFileContents,
    DeviceInfo,
    Direction,
    Limit,
    RangeMode,
    Rotation,
    ScanResult,
    classify_address,
)
from .icons import icon
from .style import set_prop
from .tokens import S4, S8, S12, S16, Palette
from .widgets import (
    CollapsibleSection,
    DangerAcknowledgement,
    LimitPicture,
    MonoValue,
    Panel,
    SegmentedControl,
    StepDot,
    add_step_dot,
    button,
    label,
)


class Section(QWidget):
    """Base for a content section.

    ``requires_auth`` drives the locked-state banner: locked sections are still navigable
    and still render, they simply explain why their controls are inert. A dead click that
    does nothing is worse than a section that says what is missing.
    """

    requires_auth: bool = True
    title: str = ""
    nav_icon: str = "dot"

    def __init__(self, palette: Palette, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._palette = palette
        self._root = QVBoxLayout(self)
        self._root.setContentsMargins(0, 0, 0, 0)
        self._root.setSpacing(S16)

        self.lock_banner = Panel("Connect to your motor first")
        self.go_connect = button("Go to Connect", "primary")
        self.lock_banner.add(label("Finish the three steps on the Connect page, then come back here.", "hint"))
        self.lock_banner.add_row(self.go_connect)
        self._root.addWidget(self.lock_banner)

        self.content = QWidget()
        self.content.setObjectName("PanelBody")
        self.body = QVBoxLayout(self.content)
        self.body.setContentsMargins(0, 0, 0, 0)
        self.body.setSpacing(S16)
        self._root.addWidget(self.content)
        self._dim = QGraphicsOpacityEffect(self.content)
        self._dim.setOpacity(0.4)
        self._dim.setEnabled(False)
        self.content.setGraphicsEffect(self._dim)
        self._root.addStretch(1)

    def add(self, widget: QWidget) -> QWidget:
        self.body.addWidget(widget)
        return widget

    def set_palette_colors(self, palette: Palette) -> None:
        self._palette = palette

    #: Sections that unlock only once Identify has *confirmed* the PIN, not merely when the
    #: PIN write went through. The motor acknowledges nothing, so "authenticated" alone is
    #: indistinguishable from a wrong PIN — and these are the sections where acting on that
    #: false belief costs the user real time or real damage.
    requires_confirmation: bool = True

    def is_unlocked(self, state: ConnectionState, confirmed: bool) -> bool:
        """Whether this section's controls should be usable.

        **The only place this is decided.** It used to be re-derived in
        ``MainWindow._refresh_state`` as well, for the nav-rail padlocks and the jog bar —
        and when the confirmation requirement was added here, those copies were not updated.
        The result was a sidebar that dropped its padlocks on an *unconfirmed* PIN while the
        panel behind it correctly stayed locked: the two halves of the same signal
        disagreeing. Anything that needs this answer must ask for it here.
        """
        if state is not ConnectionState.AUTHENTICATED:
            return False
        return confirmed or not self.requires_confirmation

    def apply_state(self, state: ConnectionState, confirmed: bool, busy: bool) -> None:
        unlocked = self.is_unlocked(state, confirmed)
        locked = self.requires_auth and not unlocked
        self.lock_banner.setVisible(locked)
        self.content.setEnabled(not locked)
        self._dim.setEnabled(locked)
        self.set_controls_enabled(unlocked and not busy, state, busy)

    def set_controls_enabled(self, enabled: bool, state: ConnectionState, busy: bool) -> None:
        """Override to gate a section's own controls."""


class _SortItem(QTableWidgetItem):
    """A cell that sorts by its own key, so -100 dBm does not land between -10 and -11."""

    def __init__(self, text: str, key: Any) -> None:
        super().__init__(text)
        self._key = key

    def __lt__(self, other: QTableWidgetItem) -> bool:
        return bool(self._key < other._key) if isinstance(other, _SortItem) else super().__lt__(other)


def _signal_text(rssi: int | None) -> str:
    if rssi is None:
        return "Unknown"
    strength = "Strong" if rssi >= -65 else "Medium" if rssi >= -80 else "Weak"
    return f"{strength}  ({rssi} dBm)"


# ─── Connect ─────────────────────────────────────────────────────────────────


class ConnectSection(Section):
    """Three steps: pick the motor, send the PIN, see it jog. Only the current ones are open.

    Everything used to be laid out at once, which put Connect, the PIN and Identify below
    the fold at the minimum window size with nothing saying what to do next.
    """

    requires_auth = False
    title = "Connect"
    nav_icon = "bluetooth"

    scan_requested = Signal(bool, float)
    connect_requested = Signal(str, str)
    disconnect_requested = Signal()
    authenticate_requested = Signal(str)
    identify_requested = Signal()
    auth_confirmed = Signal()
    forget_pin_requested = Signal()
    section_requested = Signal(str)

    def __init__(self, palette: Palette, parent: QWidget | None = None) -> None:
        super().__init__(palette, parent)
        self.lock_banner.setVisible(False)

        self.step_dots: list[StepDot] = []

        # ── Step 1: pick
        self.pick_panel = self._make_step("Pick your motor")
        self.picked_label = label("", "meta")
        self.disconnect_button = button("Disconnect")
        self.pick_panel.header_layout.addWidget(self.picked_label)
        self.pick_panel.header_layout.addWidget(self.disconnect_button)

        self.scan_button = button("Scan", "primary")
        self.scan_seconds = QSpinBox()
        self.scan_seconds.setRange(2, 30)
        self.scan_seconds.setValue(6)
        self.scan_seconds.setSuffix(" s")
        self.scan_seconds.setFixedWidth(72)
        self.scan_seconds.setToolTip("How long to scan for")
        self.somfy_only = QCheckBox("Only Somfy motors")
        self.somfy_only.setChecked(True)
        self.somfy_only.setToolTip(
            "Keeps devices whose advertised name contains 'Somfy' or 'Sonesse', or that advertise a Somfy "
            "service UUID. Untick to show every nearby Bluetooth device "
            "— a motor advertising neither would otherwise be hidden."
        )
        self.pick_panel.add_row(self.scan_button, self.scan_seconds, self.somfy_only)

        self.filter_field = QLineEdit()
        self.filter_field.setPlaceholderText("Filter by name or code")
        self.filter_field.setClearButtonEnabled(True)
        self.pick_panel.add(self.filter_field)

        self.device_table = QTableWidget(0, 3)
        self.device_table.setHorizontalHeaderLabels(["Name", "Code on label", "Signal"])
        self.device_table.verticalHeader().setVisible(False)
        self.device_table.verticalHeader().setDefaultSectionSize(34)
        self.device_table.setShowGrid(False)
        self.device_table.setFixedHeight(172)
        self.device_table.setAlternatingRowColors(True)
        self.device_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.device_table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.device_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.device_table.setTabKeyNavigation(False)
        header = self.device_table.horizontalHeader()
        header.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        header.setHighlightSections(False)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        header.setToolTip("Click a column to sort by it")
        self.device_table.setSortingEnabled(True)
        self.device_table.sortByColumn(2, Qt.SortOrder.DescendingOrder)
        self.pick_panel.add(self.device_table)

        self.scan_status = label("Stand near the blind and press Scan.", "hint")
        self.pick_panel.add(self.scan_status)
        self.connect_button = button("Connect", "primary")
        self.pick_panel.add_row(self.connect_button)
        self.add(self.pick_panel)

        # ── Step 2: PIN
        self.pin_panel = self._make_step("Enter the PIN from the motor's label")
        self.pin_hint = label("", "hint")
        self.pin_panel.add(self.pin_hint)
        self.pin_field = QLineEdit()
        self.pin_field.setProperty("role", "mono")
        self.pin_field.setPlaceholderText("e.g. 123456")
        self.pin_field.setEchoMode(QLineEdit.EchoMode.Password)
        self.pin_field.setMaxLength(8)
        self.show_pin = QCheckBox("Show")
        self.show_pin.toggled.connect(
            lambda shown: self.pin_field.setEchoMode(
                QLineEdit.EchoMode.Normal if shown else QLineEdit.EchoMode.Password
            )
        )
        self.auth_button = button("Send PIN", "primary")
        pin_row = QHBoxLayout()
        pin_row.setSpacing(S8)
        pin_row.addWidget(self.pin_field, 1)
        pin_row.addWidget(self.show_pin)
        pin_row.addWidget(self.auth_button)
        self.pin_panel.body.addLayout(pin_row)

        self.remember_pin = QCheckBox("Remember this PIN on this computer")
        self.remember_pin.setChecked(True)
        self.remember_pin.setToolTip(
            "Stored in the app's settings file in plain text. A motor-label PIN is a low-value secret, but if you "
            "would rather it were not on disk, untick this."
        )
        self.forget_pin_button = button("Forget stored PIN", "ghost")
        self.forget_pin_button.clicked.connect(self.forget_pin_requested.emit)
        self.pin_panel.add_row(self.remember_pin, self.forget_pin_button)
        self.add(self.pin_panel)

        # ── Step 3: identify
        self.verify_panel = self._make_step("Check that the right blind moves")
        self.verify_panel.add(
            label(
                "Press Identify and watch the blind. If nothing moves, check the PIN and send it again. If a "
                "different blind moves, disconnect and pick the other motor.",
                "hint",
            )
        )
        self.identify_button = button("Identify: make it jog", "primary")
        self.confirm_button = button("Yes, the motor jogged")
        self.verify_panel.add_row(self.identify_button, self.confirm_button)
        self.add(self.verify_panel)

        # ── What next
        # No option is primary: which one applies depends on the motor, and a lone
        # "Go to Calibrate" read as if calibrating were required every time.
        self.next_panel = Panel("What do you want to do?")
        grid = QGridLayout()
        grid.setHorizontalSpacing(S16)
        grid.setVerticalSpacing(S12)
        grid.setColumnStretch(1, 1)
        self.next_buttons: dict[str, QPushButton] = {}
        for row, (target, text, description) in enumerate(
            (
                ("Calibrate", "Set the limits", "New blind, or it stops in the wrong place."),
                ("Zigbee", "Add to Home Assistant", "The limits are set. Join your Zigbee network."),
                ("Device", "See motor details", "Battery, firmware and addresses."),
            )
        ):
            go = button(text)
            go.clicked.connect(lambda _checked=False, title=target: self.section_requested.emit(title))
            self.next_buttons[target] = go
            grid.addWidget(go, row, 0)
            grid.addWidget(label(description, "hint"), row, 1)
        self.next_panel.body.addLayout(grid)
        self.add(self.next_panel)

        # The most likely first failure of the whole app, so the guidance lives here rather
        # than only in the Help menu — this is the screen you are on when it happens. It
        # auto-expands when a scan finds nothing (see set_scan_results).
        self.not_appearing = CollapsibleSection("Motor not appearing?")
        hints = Panel("If the motor is not in the list")
        hints.add(
            label(
                "Somfy motors do not advertise over Bluetooth continuously. The reference this app is "
                "based on records two ways to get one advertising again, and is not certain which applies "
                "to a given motor:",
                "hint",
            )
        )
        for text in (
            "Press the PROG button on the motor head briefly, then scan again. Somfy's manual says this wakes the "
            "motor: it moves up and down once and its light turns green for 2 seconds. Do not hold the button — a "
            "long hold erases the limits.",
            "Power-cycle the motor at the mains, then scan again immediately. The reference notes a motor "
            "'may only advertise BLE for a limited time after power-on'. That wording is hedged in the "
            "original, and this port cannot confirm the length of the window or whether every model behaves "
            "the same way.",
            "Untick 'Only Somfy motors'. The filter matches on the advertised name, so a motor "
            "advertising something unexpected is hidden rather than absent.",
            "Make sure nothing else is connected to it. Bluetooth links are one-to-one, so a phone, the "
            "TaHoma app or an ESPHome Bluetooth proxy holding the connection will block this app — and a "
            "motor that is already connected may stop advertising altogether.",
            "Get closer. A few metres, without a wall in between.",
        ):
            hints.add(label(f"\u2022  {text}", "hint"))
        hints.add(
            label(
                (
                    "If the scan returns no devices at all — not even phones or headphones — that is a macOS "
                    "Bluetooth permission problem rather than anything about the motor. Grant it under System "
                    "Settings > Privacy & Security > Bluetooth. When running from a terminal the permission "
                    "belongs to the terminal app, so look for that rather than for this app."
                    if ON_MACOS
                    else "If the scan returns no devices at all — not even phones or headphones — check that "
                    "Bluetooth is switched on and that the BlueZ service is running."
                ),
                "hint",
            )
        )
        self.not_appearing.add(hints)
        self.add(self.not_appearing)

        # Its own button: sharing Connect meant leftover text here silently overrode the list.
        manual_panel = Panel("Or enter an identifier manually")
        self.manual_field = QLineEdit()
        self.manual_field.setProperty("role", "mono")
        self.manual_field.setPlaceholderText(
            "CoreBluetooth UUID" if ON_MACOS else "MAC address (the EUI48 on the label)"
        )
        self.manual_connect_button = button("Connect")
        manual_row = QHBoxLayout()
        manual_row.setSpacing(S8)
        manual_row.addWidget(self.manual_field, 1)
        manual_row.addWidget(self.manual_connect_button)
        manual_panel.body.addLayout(manual_row)
        self.manual_warning = label("", "hint")
        manual_panel.add(self.manual_warning)
        self.manual_field.textChanged.connect(self._on_manual_changed)
        self.not_appearing.add(manual_panel)

        self.scan_button.clicked.connect(
            lambda: self.scan_requested.emit(self.somfy_only.isChecked(), float(self.scan_seconds.value()))
        )
        self.connect_button.clicked.connect(self._emit_connect)
        self.disconnect_button.clicked.connect(self.disconnect_requested.emit)
        self.auth_button.clicked.connect(lambda: self.authenticate_requested.emit(self.pin_field.text().strip()))
        self.pin_field.returnPressed.connect(self.auth_button.click)
        self.manual_connect_button.clicked.connect(self._emit_manual_connect)
        self.identify_button.clicked.connect(self.identify_requested.emit)
        self._identify_ran = False
        self.confirm_button.clicked.connect(self.auth_confirmed.emit)
        self._scan_total: int | None = None
        self._may_connect = False
        self.device_table.itemDoubleClicked.connect(lambda _: self._emit_connect())
        self.device_table.itemSelectionChanged.connect(self._update_connect_button)
        self.device_table.horizontalHeader().sortIndicatorChanged.connect(lambda *_: self._apply_filter())
        self.filter_field.textChanged.connect(lambda _: self._apply_filter())
        self.somfy_only.toggled.connect(lambda _: self._apply_filter())

    def _make_step(self, title: str) -> Panel:
        panel = Panel(title)
        self.step_dots.append(add_step_dot(panel, len(self.step_dots) + 1, self._palette))
        return panel

    def _on_manual_changed(self, text: str) -> None:
        if not text.strip():
            self.manual_warning.setText("")
            return
        _, warning = classify_address(text)
        self.manual_warning.setText(warning or "Looks like a valid identifier.")

    def _emit_manual_connect(self) -> None:
        identifier = self.manual_field.text().strip()
        if identifier:
            self.picked_label.setText(identifier)
            self.connect_requested.emit(identifier, "")

    def _name_item(self, row: int) -> QTableWidgetItem:
        item = self.device_table.item(row, 0)
        assert item is not None  # every row is filled by set_scan_results
        return item

    def _result_at(self, row: int) -> ScanResult:
        result: ScanResult = self._name_item(row).data(Qt.ItemDataRole.UserRole)
        return result

    def selected_result(self) -> ScanResult | None:
        rows = self.device_table.selectionModel().selectedRows()
        return self._result_at(rows[0].row()) if rows else None

    def _emit_connect(self) -> None:
        result = self.selected_result()
        if result is None or not self.connect_button.isEnabled():
            return
        self.picked_label.setText(f"{result.display_name}\n{result.label_mac or result.address[:8]}")
        self.connect_requested.emit(result.address, result.display_name)

    def note_identify_ran(self) -> None:
        """Called when an Identify command completes, enabling the confirmation button."""
        self._identify_ran = True

    def reset_confirmation(self) -> None:
        self._identify_ran = False

    def set_scan_results(self, results: list[ScanResult], total: int) -> None:
        self._scan_total = total
        self.device_table.setSortingEnabled(False)  # or rows move while they are being filled in
        self.device_table.clearSelection()
        self.device_table.setRowCount(len(results))
        for row, result in enumerate(results):
            name = _SortItem(result.display_name, (not result.name, result.display_name.lower()))
            name.setData(Qt.ItemDataRole.UserRole, result)
            if result.is_likely_somfy:
                name.setIcon(icon("target", self._palette.verified, 14))
            code = _SortItem(result.label_mac or "—", (not result.label_mac, result.label_mac or ""))
            signal = _SortItem(
                _signal_text(result.rssi), -999 if result.rssi is None else result.rssi  # unknown sorts as weakest
            )
            for column, item in enumerate((name, code, signal)):
                item.setToolTip(f"Bluetooth identifier on this computer: {result.address}")
                self.device_table.setItem(row, column, item)
        self.device_table.setSortingEnabled(True)
        self._apply_filter()
        if not self._visible_rows():
            # Expanded automatically: guidance you have to know to go looking for is not
            # guidance, and this is the point at which a first-time user is most stuck.
            self.not_appearing.toggle.setChecked(True)

    def _visible_rows(self) -> list[int]:
        return [row for row in range(self.device_table.rowCount()) if not self.device_table.isRowHidden(row)]

    def _apply_filter(self) -> None:
        """Hide rows that do not match. Runs after sorting too, because Qt hides row numbers, not rows."""
        wanted = self.filter_field.text().strip().lower()
        bare = wanted.replace(":", "")  # the label prints the code without colons
        for row in range(self.device_table.rowCount()):
            result = self._result_at(row)
            text = f"{result.display_name} {result.label_mac or ''} {result.address}".lower()
            matches = wanted in text or (bool(bare) and bare in text.replace(":", ""))
            hidden = not matches or (self.somfy_only.isChecked() and not result.is_likely_somfy)
            self.device_table.setRowHidden(row, hidden)

        visible = self._visible_rows()
        selected = self.device_table.selectionModel().selectedRows()
        if not selected or selected[0].row() not in visible:
            self.device_table.clearSelection()
            if visible:
                self.device_table.selectRow(visible[0])
        self._update_connect_button()

        if self._scan_total is None:
            return
        if self._scan_total == 0:
            self.scan_status.setText(
                "No Bluetooth devices found at all — not even phones or headphones. That usually means "
                + ("macOS has not granted Bluetooth permission" if ON_MACOS else "Bluetooth is off or not running")
                + ", rather than anything about the motor."
            )
        elif visible:
            self.scan_status.setText(
                f"Showing {len(visible)} of {self._scan_total} devices. "
                "Match the code to the EUI48 on the motor's label."
            )
        elif wanted:
            self.scan_status.setText(f"None of the {self._scan_total} devices match. Clear the filter to see more.")
        else:
            self.scan_status.setText(f"No Somfy motors among {self._scan_total} devices. See the suggestions below.")

    def _update_connect_button(self) -> None:
        self.connect_button.setEnabled(self._may_connect and self.selected_result() is not None)

    def select_address(self, address: str) -> bool:
        for row in self._visible_rows():
            if self._result_at(row).address == address:
                self.device_table.selectRow(row)
                return True
        return False

    def set_palette_colors(self, palette: Palette) -> None:
        super().set_palette_colors(palette)
        # Re-tint the per-result markers; the icon cache was cleared for the new theme, so
        # existing rows would otherwise keep pixmaps in the old palette until a rescan.
        for row in range(self.device_table.rowCount()):
            if self._result_at(row).is_likely_somfy:
                self._name_item(row).setIcon(icon("target", palette.verified, 14))
        for dot in self.step_dots:
            dot.set_palette_colors(palette)

    def apply_state(self, state: ConnectionState, confirmed: bool, busy: bool) -> None:
        super().apply_state(state, confirmed, busy)
        connected = state in (ConnectionState.CONNECTED, ConnectionState.AUTHENTICATED)
        authenticated = state is ConnectionState.AUTHENTICATED
        confirmed = confirmed and authenticated

        self.pick_panel.body_widget.setVisible(not connected)
        self.picked_label.setVisible(connected)
        self.disconnect_button.setVisible(connected)
        self.not_appearing.setVisible(not connected)
        # The PIN stays open until the jog proves it, so a wrong one can be corrected.
        self.pin_panel.body_widget.setVisible(connected and not confirmed)
        self.verify_panel.body_widget.setVisible(authenticated and not confirmed)
        self.next_panel.setVisible(confirmed)
        self.pin_hint.setText(
            "PIN sent. The motor never replies to it, so go straight to step 3."
            if authenticated
            else "It is the number next to 'Pin Code' on the sticker, not the long install code."
        )
        self.auth_button.setText("Send again" if authenticated else "Send PIN")
        self.remember_pin.setVisible(not authenticated)
        self.forget_pin_button.setVisible(not authenticated)

        # Only one primary button at a time: the next thing to press.
        set_prop(self.auth_button, "variant", "" if authenticated else "primary")
        set_prop(self.identify_button, "variant", "" if self._identify_ran else "primary")
        set_prop(self.confirm_button, "variant", "primary" if self._identify_ran else "")
        for dot, done, active in zip(
            self.step_dots,
            # Step 2 is not done when the PIN is sent: a wrong one looks identical until the jog.
            (connected, confirmed, confirmed),
            (not connected, connected, authenticated),
            strict=True,
        ):
            dot.set_state("done" if done else "active" if active else "pending")

    def set_controls_enabled(self, enabled: bool, state: ConnectionState, busy: bool) -> None:
        connected = state in (ConnectionState.CONNECTED, ConnectionState.AUTHENTICATED)
        authenticated = state is ConnectionState.AUTHENTICATED
        self.scan_button.setEnabled(not busy and not connected)
        self._may_connect = not busy and not connected
        self._update_connect_button()
        self.connect_button.setText("Connecting…" if state is ConnectionState.CONNECTING else "Connect")
        self.manual_connect_button.setEnabled(not busy and not connected)
        self.disconnect_button.setEnabled(connected)
        self.auth_button.setEnabled(connected and not busy)
        self.pin_field.setEnabled(not busy)
        self.identify_button.setEnabled(authenticated and not busy)
        # Only after Identify has actually run. Otherwise a user working top-to-bottom can
        # skip it, self-certify, and reach "Verified" with nothing verified.
        self.confirm_button.setEnabled(authenticated and self._identify_ran and not busy)


# ─── Device info ─────────────────────────────────────────────────────────────


class DeviceSection(Section):
    """Device and Zigbee information readout."""

    # Reads only, and genuinely useful *before* the PIN is proven — confirming you are
    # talking to the right motor is a separate question from whether the PIN is right.
    requires_confirmation = False
    title = "Device"
    nav_icon = "info"

    refresh_requested = Signal()
    services_requested = Signal()

    def __init__(self, palette: Palette, parent: QWidget | None = None) -> None:
        super().__init__(palette, parent)

        panel = Panel(
            "Device information",
            Confidence.TESTED,
            "What the motor reports about itself. Fields it does not expose are left out.",
        )
        self.refresh_button = button("Read device info", "primary")
        self.services_button = button("List BLE services")
        panel.add_row(self.refresh_button, self.services_button)

        self.grid_holder = QWidget()
        self.grid_holder.setObjectName("PanelBody")  # transparent, or it paints a dark strip on the card
        self.grid = QGridLayout(self.grid_holder)
        self.grid.setContentsMargins(0, S8, 0, 0)
        self.grid.setHorizontalSpacing(S16)
        self.grid.setVerticalSpacing(S4)
        self.grid.setColumnStretch(1, 1)
        panel.add(self.grid_holder)

        self.empty_hint = label("Nothing read yet.", "hint")
        panel.add(self.empty_hint)
        self.add(panel)

        note = Panel("About the derived BLE MAC", Confidence.REVERSE_ENGINEERED)
        note.add(
            label(
                "Worked out from the Zigbee address, for matching the motor in zigbee2mqtt or ZHA. "
                + ("macOS cannot use it to connect." if ON_MACOS else "It should match the EUI48 on the label."),
                "hint",
            )
        )
        self.add(note)

        self.refresh_button.clicked.connect(self.refresh_requested.emit)
        self.services_button.clicked.connect(self.services_requested.emit)

    def set_info(self, info: DeviceInfo) -> None:
        while self.grid.count():
            item = self.grid.takeAt(0)
            if item is None:
                break
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

        rows = info.rows()
        self.empty_hint.setVisible(not rows)
        for row, (name, value) in enumerate(rows):
            self.grid.addWidget(label(name, "micro"), row, 0, Qt.AlignmentFlag.AlignTop)
            self.grid.addWidget(MonoValue(value), row, 1)
        if info.errors:
            self.grid.addWidget(label("Unavailable", "micro"), len(rows), 0, Qt.AlignmentFlag.AlignTop)
            self.grid.addWidget(label(f"{len(info.errors)} characteristics could not be read.", "hint"), len(rows), 1)

    def set_controls_enabled(self, enabled: bool, state: ConnectionState, busy: bool) -> None:
        self.refresh_button.setEnabled(enabled)
        self.services_button.setEnabled(state is not ConnectionState.DISCONNECTED and not busy)


# ─── Movement ────────────────────────────────────────────────────────────────


class MoveSection(Section):
    """Absolute positioning, orientation and the venetian open/close shortcuts."""

    title = "Move"
    nav_icon = "sliders"

    goto_requested = Signal(int)
    orientation_requested = Signal(int)
    open_requested = Signal()
    close_requested = Signal()
    tilt_read_requested = Signal()

    def __init__(self, palette: Palette, parent: QWidget | None = None) -> None:
        super().__init__(palette, parent)

        goto_panel = Panel(
            "Go to position",
            Confidence.TESTED,
            "0 is fully open, 32767 fully closed. Needs both limits set first.",
        )
        row = QHBoxLayout()
        row.setSpacing(S8)
        self.position_spin = QSpinBox()
        self.position_spin.setRange(0, MAX_POSITION)
        self.position_spin.setValue(0)
        self.position_spin.setFixedWidth(110)
        self.goto_button = button("Go", "primary")
        row.addWidget(self.position_spin)
        row.addWidget(self.goto_button)
        row.addStretch(1)
        goto_panel.body.addLayout(row)
        self.add(goto_panel)

        tilt_panel = Panel(
            "Slat orientation (Venetian)",
            Confidence.REVERSE_ENGINEERED,
            "For Venetian motors with a calibrated tilt range.",
        )
        tilt_row = QHBoxLayout()
        tilt_row.setSpacing(S8)
        self.orientation_spin = QSpinBox()
        self.orientation_spin.setRange(0, 100)
        self.orientation_spin.setSuffix(" %")
        self.orientation_spin.setFixedWidth(90)
        self.orientation_button = button("Set orientation")
        self.tilt_read_button = button("Read tilt")
        tilt_row.addWidget(self.orientation_spin)
        tilt_row.addWidget(self.orientation_button)
        tilt_row.addWidget(self.tilt_read_button)
        tilt_row.addStretch(1)
        tilt_panel.body.addLayout(tilt_row)
        tilt_note = label("The reference is unclear about this command. Hover for details.", "hint")
        tilt_note.setToolTip(
            "The reference implementation contradicts itself about what characteristic 00000008 actually is: "
            "its code treats it as go-to-orientation, its own label table calls it 'tilt open'. "
            "This app follows the code."
        )
        tilt_panel.add(tilt_note)
        self.tilt_value = MonoValue("—")
        tilt_panel.add(self.tilt_value)
        self.add(tilt_panel)

        venetian_panel = Panel(
            "Full open / close (Venetian only)",
            Confidence.REVERSE_ENGINEERED,
            "Roller motors do not have these. Use Open and Close in the bar below.",
        )
        self.open_button = button("Open")
        self.close_button = button("Close")
        venetian_panel.add_row(self.open_button, self.close_button)
        self.add(venetian_panel)

        self.goto_button.clicked.connect(lambda: self.goto_requested.emit(self.position_spin.value()))
        self.orientation_button.clicked.connect(lambda: self.orientation_requested.emit(self.orientation_spin.value()))
        self.open_button.clicked.connect(self.open_requested.emit)
        self.close_button.clicked.connect(self.close_requested.emit)
        self.tilt_read_button.clicked.connect(self.tilt_read_requested.emit)

    def set_tilt_raw(self, data: bytes) -> None:
        self.tilt_value.setText(data.hex(" ").upper() if data else "(empty)")

    def set_controls_enabled(self, enabled: bool, state: ConnectionState, busy: bool) -> None:
        for widget in (
            self.goto_button,
            self.orientation_button,
            self.open_button,
            self.close_button,
            self.tilt_read_button,
        ):
            widget.setEnabled(enabled)


# ─── Calibrate ───────────────────────────────────────────────────────────────


class CalibrateSection(Section):
    """The core flow: start, save the bottom, save the top, check that the motor confirmed."""

    title = "Calibrate"
    nav_icon = "target"

    range_requested = Signal(object)
    limit_requested = Signal(object)
    sequence_advanced = Signal()
    section_requested = Signal(str)
    direction_requested = Signal(object)
    tilt_jog_requested = Signal(object, int, int)

    def __init__(self, palette: Palette, parent: QWidget | None = None) -> None:
        super().__init__(palette, parent)
        self._completed: set[int] = set()

        # One picture and one action at a time; _refresh_steps fills in the words.
        self.card = Panel("Set where the blind stops")
        self.step_dots: list[StepDot] = []
        progress = QHBoxLayout()
        progress.setSpacing(S8)
        for number, name in enumerate(("Start", "Bottom", "Top", "Check"), 1):
            dot = StepDot(number, palette)
            self.step_dots.append(dot)
            progress.addWidget(dot)
            progress.addWidget(label(name, "hint"))
            progress.addSpacing(S16)
        progress.addStretch(1)
        self.card.body.addLayout(progress)

        self.picture = LimitPicture(palette)
        self.stage_title = label("", "section")
        self.stage_hint = label("", "body")
        self.stage_hint.setWordWrap(True)
        self.range_start_button = button("Start", "primary")
        self.lower_button = button("Save bottom", "primary")
        self.upper_button = button("Save top", "primary")
        self.done_button = button("Yes, it moved", "primary")
        self.zigbee_button = button("Add to Home Assistant", "primary")
        buttons = QHBoxLayout()
        buttons.setSpacing(S8)
        for widget in (
            self.lower_button,
            self.upper_button,
            self.done_button,
            self.zigbee_button,
            self.range_start_button,
        ):
            buttons.addWidget(widget)
        buttons.addStretch(1)
        words = QVBoxLayout()
        words.setSpacing(S12)
        # Pinned from the top with room for two lines, so the buttons never move between steps.
        self.stage_hint.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        self.stage_hint.setFixedHeight(40)
        words.addSpacing(S16 * 2)
        words.addWidget(self.stage_title)
        words.addWidget(self.stage_hint)
        words.addLayout(buttons)
        words.addStretch(1)
        scene = QHBoxLayout()
        scene.setSpacing(S16)
        scene.addWidget(self.picture)
        scene.addLayout(words, 1)
        self.card.body.addLayout(scene)
        self.add(self.card)

        self.range_start_button.clicked.connect(lambda: self._on_step(RangeMode.START))
        self.lower_button.clicked.connect(lambda: self._on_step(Limit.LOWER))
        self.upper_button.clicked.connect(lambda: self._on_step(Limit.UPPER))
        self.done_button.clicked.connect(lambda: self.mark_complete(3))
        self.zigbee_button.clicked.connect(lambda: self.section_requested.emit("Zigbee"))

        direction_panel = Panel("Blind moves the wrong way?")
        self.direction_control = SegmentedControl(("Direction A", "Direction B"))
        self.direction_control.set_current(1)
        self.direction_control.setToolTip(
            "Which way the motor turns. A is counter-clockwise (CCW), B is clockwise (CW)."
        )
        self.direction_control.changed.connect(self._on_direction)
        direction_panel.add(label("Pick the other one before you save the stops.", "hint"))
        direction_panel.add_row(self.direction_control)
        self.add(direction_panel)

        self.one_end = CollapsibleSection("Only want to change one end?")
        one_end_panel = Panel("Save both, move one")
        for text in (
            "Only the top:  press Close, then Start, then Save bottom straight away. Now set the new top.",
            "Only the bottom:  press Start and set the new bottom. Then go back up to the old top and save it.",
        ):
            one_end_panel.add(label(text, "hint"))
        one_end_panel.add(label("Saving a single end on its own has not been shown to work.", "hint"))
        self.one_end.add(one_end_panel)
        self.add(self.one_end)

        # ── Tilt (experimental)
        self.tilt_section = CollapsibleSection("Venetian blind? Set the slat tilt (experimental)")
        tilt_panel = Panel("Slat tilt")
        tilt_panel.add(
            label(
                "An educated guess, never seen working. Start, tilt the slats fully both ways, then Save full.", "hint"
            )
        )
        jog_row = QHBoxLayout()
        jog_row.setSpacing(S8)
        self.tilt_step = QSpinBox()
        self.tilt_step.setRange(1, 500)
        self.tilt_step.setValue(50)
        self.tilt_step.setFixedWidth(80)
        self.tilt_up_button = button("Tilt up")
        self.tilt_down_button = button("Tilt down")
        jog_row.addWidget(label("Step", "micro"))
        jog_row.addWidget(self.tilt_step)
        jog_row.addWidget(self.tilt_up_button)
        jog_row.addWidget(self.tilt_down_button)
        jog_row.addStretch(1)
        tilt_panel.body.addLayout(jog_row)

        self.release_mode = QCheckBox("Slats do not move? Try the other mode")
        self.release_mode.setToolTip("Sends the tilt command with release mode 2 instead of 0.")
        tilt_panel.add(self.release_mode)

        save_row = QHBoxLayout()
        save_row.setSpacing(S8)
        self.tilt_start_button = button("Start")
        self.tilt_full_button = button("Save full")
        self.tilt_half_button = button("Save half")
        for widget in (self.tilt_start_button, self.tilt_full_button, self.tilt_half_button):
            save_row.addWidget(widget)
        save_row.addStretch(1)
        tilt_panel.body.addLayout(save_row)
        self.tilt_section.add(tilt_panel)
        self.add(self.tilt_section)

        self.tilt_start_button.clicked.connect(lambda: self.range_requested.emit(RangeMode.START))
        self.tilt_full_button.clicked.connect(lambda: self.range_requested.emit(RangeMode.FULL))
        self.tilt_half_button.clicked.connect(lambda: self.range_requested.emit(RangeMode.HALF))
        self.tilt_up_button.clicked.connect(
            lambda: self.tilt_jog_requested.emit(
                Direction.UP, self.tilt_step.value(), 2 if self.release_mode.isChecked() else 0
            )
        )
        self.tilt_down_button.clicked.connect(
            lambda: self.tilt_jog_requested.emit(
                Direction.DOWN, self.tilt_step.value(), 2 if self.release_mode.isChecked() else 0
            )
        )

        self._refresh_steps()

    #: What each stage says. The stage is the first step not yet done.
    STAGES = (
        ("Ready?", "Bottom first, then top. Does it already stop in the right places? Skip this."),
        ("Lower the blind", "Hold Down at the bottom of the window until it is where it should stop."),
        ("Raise the blind", "Hold Up until it is where it should stop. Then press Save top and watch the blind."),
        (
            "Did it move a little by itself?",
            "That small movement means both stops are saved. No movement? Start again.",
        ),
        ("All done", "Both stops are saved and there is nothing left to finish. Try Open and Close."),
    )

    def _on_step(self, payload: object) -> None:
        # Deliberately does NOT mark the step complete. A checkmark must mean "the motor
        # accepted this", not "you clicked this" — otherwise a user whose PIN is wrong
        # clicks through every step and walks away believing the blind is calibrated.
        # The main window marks steps from task_finished instead.
        if isinstance(payload, RangeMode):
            self.range_requested.emit(payload)
        elif isinstance(payload, Limit):
            self.limit_requested.emit(payload)

    def _on_direction(self, index: int) -> None:
        self.direction_requested.emit(Rotation.CW if index == 1 else Rotation.CCW)

    @property
    def cue(self) -> Direction | None:
        """The jog button this step is waiting for."""
        return {1: Direction.DOWN, 2: Direction.UP}.get(self.stage)

    @property
    def stage(self) -> int:
        return next((i for i in range(len(self.step_dots)) if i not in self._completed), len(self.step_dots))

    def mark_complete(self, index: int) -> None:
        if index == 0:
            self._completed.clear()  # starting again: the old stops no longer count
        self._completed.add(index)
        self._refresh_steps()
        self.sequence_advanced.emit()

    def reset_progress(self) -> None:
        self._completed.clear()
        self._refresh_steps()
        self.sequence_advanced.emit()

    def _refresh_steps(self) -> None:
        stage = self.stage
        for index, dot in enumerate(self.step_dots):
            dot.set_state("done" if index < stage else "active" if index == stage else "pending")
        self.picture.set_stage(stage)
        title, hint = self.STAGES[stage]
        self.stage_title.setText(title)
        self.stage_hint.setText(hint)
        set_prop(self.stage_title, "tone", "done" if stage == len(self.step_dots) else "")
        self.lower_button.setVisible(stage == 1)
        self.upper_button.setVisible(stage == 2)
        self.done_button.setVisible(stage == 3)
        self.zigbee_button.setVisible(stage == 4)
        self.range_start_button.setText("Start again" if stage else "Start")
        set_prop(self.range_start_button, "variant", "" if stage else "primary")

    def set_palette_colors(self, palette: Palette) -> None:
        super().set_palette_colors(palette)
        self.picture.set_palette_colors(palette)
        for dot in self.step_dots:
            dot.set_palette_colors(palette)

    def set_controls_enabled(self, enabled: bool, state: ConnectionState, busy: bool) -> None:
        # The lift sequence is enforced, not merely suggested. Both of the reference's
        # worked examples run range start -> limit down -> limit up in that order and it
        # never does it any other way; setting the upper limit first was confirmed on
        # hardware not to take. An out-of-order limit fails silently — the motor accepts the
        # write and simply does not store it — so letting the user try is letting them waste
        # a calibration run. Raw BLE remains available for anyone who wants to override this.
        self.range_start_button.setEnabled(enabled)
        self.lower_button.setEnabled(enabled and 0 in self._completed)
        self.upper_button.setEnabled(enabled and 1 in self._completed)
        self.done_button.setEnabled(enabled and 2 in self._completed)
        self.direction_control.setEnabled(enabled)

        for widget in (
            self.tilt_up_button,
            self.tilt_down_button,
            self.tilt_start_button,
            self.tilt_full_button,
            self.tilt_half_button,
        ):
            widget.setEnabled(enabled)


# ─── Config files ────────────────────────────────────────────────────────────


class ConfigSection(Section):
    """Read and write the motor's internal CBOR config files."""

    title = "Config Files"
    nav_icon = "file"

    read_requested = Signal(str)
    write_requested = Signal(str, str, str)

    def __init__(self, palette: Palette, parent: QWidget | None = None) -> None:
        super().__init__(palette, parent)

        read_panel = Panel(
            "Read a config file",
            Confidence.REVERSE_ENGINEERED,
            "Each read takes about seven seconds. The motor needs a pause between steps.",
        )
        row = QHBoxLayout()
        row.setSpacing(S8)
        self.file_combo = QComboBox()
        for key, config_file in CONFIG_FILES.items():
            suffix = "  (read-only)" if config_file.read_only else ""
            self.file_combo.addItem(f"{config_file.title}   0x{config_file.file_id:04X}{suffix}", key)
        self.file_combo.setMinimumWidth(240)
        self.read_button = button("Read", "primary")
        row.addWidget(self.file_combo)
        row.addWidget(self.read_button)
        row.addStretch(1)
        read_panel.body.addLayout(row)

        self.file_summary = label("", "hint")
        read_panel.add(self.file_summary)
        self.file_combo.currentIndexChanged.connect(self._on_file_changed)

        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["Field", "Value", "Access", "Range / options"])
        self.table.verticalHeader().setVisible(False)
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setMinimumHeight(240)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        read_panel.add(self.table)

        self.read_status = label("Nothing read yet.", "hint")
        read_panel.add(self.read_status)
        self.add(read_panel)

        write_panel = Panel(
            "Write a field",
            Confidence.REVERSE_ENGINEERED,
            "One field at a time. Power-cycle the motor afterwards.",
        )
        write_note = label(
            f"{APPLICATION_KEY} is the one that matters. Changing it clears both ranges, so set the limits again.",
            "hint",
        )
        write_note.setToolTip(
            f"A Venetian motor shipped as 'Roller' has tilt disabled entirely. Changing {APPLICATION_KEY} resets "
            "LiftRange and TiltRange to null, so the motor must be recalibrated afterwards."
        )
        write_panel.add(write_note)
        write_row = QHBoxLayout()
        write_row.setSpacing(S8)
        self.write_key = QLineEdit()
        self.write_key.setPlaceholderText("Field name, e.g. Application")
        self.write_value = QLineEdit()
        self.write_value.setPlaceholderText("Value, e.g. Venetian")
        write_row.addWidget(self.write_key, 1)
        write_row.addWidget(self.write_value, 1)
        write_panel.body.addLayout(write_row)

        self.write_preview = MonoValue("")
        write_panel.add(self.write_preview)
        self.write_key.textChanged.connect(self._update_preview)
        self.write_value.textChanged.connect(self._update_preview)

        self.write_ack = QCheckBox("I understand this writes to the motor's internal configuration")
        write_panel.add(self.write_ack)
        self.write_button = button("Write field", "danger")
        self.write_button.setEnabled(False)
        self.write_ack.toggled.connect(self._update_write_enabled)
        write_panel.add_row(self.write_button)
        self.add(write_panel)

        self.table.itemSelectionChanged.connect(self._on_row_selected)
        self.read_button.clicked.connect(lambda: self.read_requested.emit(str(self.file_combo.currentData())))
        self.write_button.clicked.connect(self._emit_write)
        self._on_file_changed(0)

    def _on_file_changed(self, _index: int) -> None:
        key = str(self.file_combo.currentData())
        config_file = CONFIG_FILES.get(key)
        if config_file is not None:
            self.file_summary.setText(config_file.summary)
        self._update_write_enabled()

    def _on_row_selected(self) -> None:
        row = self.table.currentRow()
        if row < 0:
            return
        field_item = self.table.item(row, 0)
        value_item = self.table.item(row, 1)
        if field_item is not None:
            self.write_key.setText(field_item.text())
        if value_item is not None:
            self.write_value.setText(value_item.text().strip('"'))

    def _update_preview(self) -> None:
        from ..protocol import encode_field_write_from_text, format_hex

        key = self.write_key.text().strip()
        value = self.write_value.text().strip()
        if not key:
            self.write_preview.setText("")
        else:
            try:
                payload = encode_field_write_from_text(key, value)
                self.write_preview.setText(f'{{"{key}": [{value or "—"}]}}   →   {format_hex(payload)}')
            except ValueError as exc:
                self.write_preview.setText(str(exc))
        self._update_write_enabled()

    def _update_write_enabled(self) -> None:
        key = str(self.file_combo.currentData())
        config_file = CONFIG_FILES.get(key)
        read_only = bool(config_file and config_file.read_only)
        self.write_button.setEnabled(
            self.write_ack.isChecked() and bool(self.write_key.text().strip()) and not read_only and self._auth_ok
        )
        if read_only:
            self.write_button.setToolTip(f"The {config_file.title if config_file else key} file is read-only.")
        else:
            self.write_button.setToolTip("")

    _auth_ok = False

    def _emit_write(self) -> None:
        self.write_requested.emit(
            str(self.file_combo.currentData()), self.write_key.text().strip(), self.write_value.text().strip()
        )

    def set_contents(self, contents: ConfigFileContents) -> None:
        self.table.setRowCount(len(contents.entries))
        for row, entry in enumerate(contents.entries):
            self.table.setItem(row, 0, QTableWidgetItem(entry.key))
            self.table.setItem(row, 1, QTableWidgetItem(entry.display_value))
            self.table.setItem(row, 2, QTableWidgetItem("writable" if entry.writable else "read-only"))
            bounds = ""
            if entry.low is not None and entry.high is not None:
                bounds = f"{entry.low}–{entry.high}"
                if entry.unit:
                    bounds += f" {entry.unit}"
            if entry.enum_values:
                bounds = (bounds + "  " if bounds else "") + ", ".join(entry.enum_values)
            self.table.setItem(row, 3, QTableWidgetItem(bounds))

        if contents.decode_error:
            self.read_status.setText(
                f"{contents.decode_error}. BLE limits how much data fits in one response, so large config files are "
                "often cut short — what decoded is shown above."
            )
        elif contents.truncated:
            self.read_status.setText(
                "Response appears truncated by the BLE packet size limit; what decoded is shown above."
            )
        else:
            self.read_status.setText(f"{len(contents.entries)} fields, {len(contents.raw)} bytes.")

    def set_controls_enabled(self, enabled: bool, state: ConnectionState, busy: bool) -> None:
        self._auth_ok = enabled
        self.read_button.setEnabled(enabled)
        self._update_write_enabled()


# ─── Zigbee ──────────────────────────────────────────────────────────────────


class ZigbeeSection(Section):
    """Zigbee network operations that this app can actually perform."""

    title = "Zigbee"
    nav_icon = "network"

    leave_network_requested = Signal()

    def __init__(self, palette: Palette, parent: QWidget | None = None) -> None:
        super().__init__(palette, parent)

        panel = Panel("Add to Home Assistant", Confidence.TESTED)
        for text in (
            "1.  In Home Assistant, start pairing (ZHA: Add device, zigbee2mqtt: Permit join).",
            "2.  Tick the box and press Leave network. A new motor cannot join yours until it leaves its own.",
            "3.  Wait for the blind to appear. Its limits are kept.",
        ):
            panel.add(label(text, "hint"))
        self.leave_ack = QCheckBox("I understand the motor will leave its current network")
        panel.add(self.leave_ack)
        self.leave_button = button("Leave network…", "danger")
        self.leave_button.setEnabled(False)
        self.leave_ack.toggled.connect(self._update_enabled)
        panel.add_row(self.leave_button)
        self.add(panel)

        motor_button = Panel(
            "Or try the button on the motor",
            subtitle="Not tested with Home Assistant. Somfy describes it for its own remotes and app.",
        )
        for text in (
            "1.  Start pairing in Home Assistant.",
            "2.  Hold the PROG button until the blind moves up and down ONCE and the light blinks orange. "
            "Let go straight away. Pairing mode lasts 3 minutes.",
            "3.  If it does not appear in Home Assistant, use Leave network above.",
        ):
            motor_button.add(label(text, "hint"))
        warning = label(
            "Let go after the first movement. If you keep holding until it moves 3 times, the motor is "
            "reset: limits, pairing and settings are all erased.",
            "hint",
        )
        set_prop(warning, "role", "danger")
        warning.setWordWrap(True)
        motor_button.add(warning)
        self.add(motor_button)

        reference = Panel(
            "Zigbee-side checks (not performed by this app)",
            subtitle="Run on your coordinator, not over Bluetooth. Hover each line for details.",
        )
        for short, detail in (
            (
                "configStatus (attribute 7): an even value means no valid limits",
                "configStatus — attribute 7, cluster 258 (WindowCovering). Bit 0 is the 'operational' flag. An even "
                "value means the motor does not believe it has valid end limits and will ignore movement commands.",
            ),
            (
                "windowCoveringType (attribute 0): 0 Roller, 8 Venetian",
                "windowCoveringType — attribute 0. 0 = Roller, 8 = Venetian (tilt + lift). A Venetian reporting 0 "
                "still has its Application config field set to Roller.",
            ),
            (
                "windowCoveringMode (attribute 23): 2 on, 0 off",
                "windowCoveringMode — attribute 23. Writing 2 enables calibration mode, 0 disables it.",
            ),
        ):
            line = label(f"•  {short}", "hint")
            line.setToolTip(detail)
            reference.add(line)
        self.add(reference)

        self.leave_button.clicked.connect(self.leave_network_requested.emit)

    def _update_enabled(self) -> None:
        self.leave_button.setEnabled(self.leave_ack.isChecked() and self._auth_ok)

    _auth_ok = False

    def set_controls_enabled(self, enabled: bool, state: ConnectionState, busy: bool) -> None:
        self._auth_ok = enabled
        self._update_enabled()


# ─── Raw BLE ─────────────────────────────────────────────────────────────────


class RawSection(Section):
    """Read and write arbitrary characteristics — the escape hatch."""

    # Not gated on confirmation: diagnosing *why* the PIN cannot be confirmed is exactly
    # what this section is for, so requiring confirmation first would be circular.
    requires_confirmation = False
    title = "Raw BLE"
    nav_icon = "terminal"

    raw_read_requested = Signal(str)
    raw_write_requested = Signal(str, str, bool)

    def __init__(self, palette: Palette, parent: QWidget | None = None) -> None:
        super().__init__(palette, parent)

        panel = Panel(
            "Raw characteristic access",
            Confidence.UNKNOWN,
            "Reads and writes any Somfy characteristic by its 8-digit prefix. Nothing here is validated — you are off "
            "the map, and the responsibility is yours.",
        )
        panel.add(
            label(
                "Enter the 8-hex-digit prefix; the rest of the UUID (-cad9-46c6-a2ea-2ca16d57b4a5) is filled in "
                "automatically, exactly as the reference tool does.",
                "hint",
            )
        )

        read_row = QHBoxLayout()
        read_row.setSpacing(S8)
        self.read_prefix = QLineEdit()
        self.read_prefix.setProperty("role", "mono")
        self.read_prefix.setPlaceholderText("00000007")
        self.read_prefix.setMaxLength(8)
        self.read_prefix.setFixedWidth(120)
        self.read_button = button("Read", "primary")
        read_row.addWidget(label("Read", "micro"))
        read_row.addWidget(self.read_prefix)
        read_row.addWidget(self.read_button)
        read_row.addStretch(1)
        panel.body.addLayout(read_row)

        self.read_result = MonoValue("—")
        panel.add(self.read_result)

        write_row = QHBoxLayout()
        write_row.setSpacing(S8)
        self.write_prefix = QLineEdit()
        self.write_prefix.setProperty("role", "mono")
        self.write_prefix.setPlaceholderText("0001000b")
        self.write_prefix.setMaxLength(8)
        self.write_prefix.setFixedWidth(120)
        self.write_hex = QLineEdit()
        self.write_hex.setProperty("role", "mono")
        self.write_hex.setPlaceholderText("00 01")
        self.write_button = button("Write", "danger")
        write_row.addWidget(label("Write", "micro"))
        write_row.addWidget(self.write_prefix)
        write_row.addWidget(self.write_hex, 1)
        write_row.addWidget(self.write_button)
        panel.body.addLayout(write_row)

        self.with_response = QCheckBox("Write with response (untick to send unacknowledged)")
        self.with_response.setChecked(True)
        self.with_response.setToolTip(
            "The reference implementation defines a write-without-response helper specifically for "
            "the config-file channel (00040001), noting that a write-with-response 'eats the queued "
            "config data' — then never uses it.\n\n"
            "If config reads come back empty, untick this and re-send the READ step (03 C4 00). "
            "That is the first thing to try."
        )
        panel.add(self.with_response)
        panel.add(
            label(
                "An unacknowledged write cannot be confirmed — the motor returns nothing and no error "
                "is possible. Use it to test, not to trust.",
                "hint",
            )
        )
        self.add(panel)

        table_panel = Panel(
            "Known characteristics", subtitle="Everything the reference documents, with its confidence."
        )
        self.char_table = QTableWidget(0, 4)
        self.char_table.setHorizontalHeaderLabels(["Prefix", "Name", "Access", "Confidence"])
        self.char_table.verticalHeader().setVisible(False)
        self.char_table.setAlternatingRowColors(True)
        self.char_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.char_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.char_table.setMinimumHeight(300)
        header = self.char_table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        self._populate_characteristics()
        table_panel.add(self.char_table)
        self.add(table_panel)

        self.char_table.itemSelectionChanged.connect(self._on_char_selected)
        self.read_button.clicked.connect(lambda: self.raw_read_requested.emit(self.read_prefix.text().strip()))
        self.write_button.clicked.connect(
            lambda: self.raw_write_requested.emit(
                self.write_prefix.text().strip(),
                self.write_hex.text().strip(),
                self.with_response.isChecked(),
            )
        )

    def _populate_characteristics(self) -> None:
        from ..protocol import CHARACTERISTICS

        entries = sorted(CHARACTERISTICS.values(), key=lambda info: info.prefix)
        self.char_table.setRowCount(len(entries))
        for row, info in enumerate(entries):
            self.char_table.setItem(row, 0, QTableWidgetItem(info.prefix))
            name_item = QTableWidgetItem(info.name)
            if info.note:
                name_item.setToolTip(info.note)
            self.char_table.setItem(row, 1, name_item)
            self.char_table.setItem(row, 2, QTableWidgetItem(info.access.value))
            confidence_item = QTableWidgetItem(info.confidence.label)
            confidence_item.setToolTip(info.confidence.detail)
            self.char_table.setItem(row, 3, confidence_item)

    def _on_char_selected(self) -> None:
        """Fill the *read* prefix only.

        Filling the write prefix too made browsing this table a two-click factory reset:
        select the row, type a byte, press Write — bypassing the Danger Zone's disclosure,
        checkbox and typed-token dialog entirely, and without even requiring authentication.
        Making the user retype the prefix to write restores that intent without taking the
        escape hatch away.
        """
        row = self.char_table.currentRow()
        if row < 0:
            return
        item = self.char_table.item(row, 0)
        if item is not None:
            self.read_prefix.setText(item.text())

    def set_read_result(self, data: bytes) -> None:
        if not data:
            self.read_result.setText("(empty)")
            return
        text = data.hex(" ").upper()
        if all(32 <= b < 127 for b in data):
            text += f'    ASCII: "{data.decode("ascii")}"'
        self.read_result.setText(text)

    def set_controls_enabled(self, enabled: bool, state: ConnectionState, busy: bool) -> None:
        connected = state in (ConnectionState.CONNECTED, ConnectionState.AUTHENTICATED)
        self.read_button.setEnabled(connected and not busy)
        self.write_button.setEnabled(connected and not busy)


# ─── Danger zone ─────────────────────────────────────────────────────────────


class DangerSection(Section):
    """Destructive operations, gated three ways. See docs/DESIGN.md."""

    title = "Danger Zone"
    nav_icon = "warning"

    factory_reset_requested = Signal()
    leave_network_requested = Signal()
    delivery_mode_requested = Signal()

    def __init__(self, palette: Palette, parent: QWidget | None = None) -> None:
        super().__init__(palette, parent)

        self.disclosure = CollapsibleSection("Show destructive operations", danger=True)
        self.add(self.disclosure)

        intro = Panel("These operations can leave the motor unusable", danger=True)
        intro.add(
            label(
                "Each one asks you to type a confirmation word. Read what it does before you tick the box.",
                "hint",
            )
        )
        self.acknowledgement = DangerAcknowledgement()
        intro.add(self.acknowledgement)
        self.disclosure.add(intro)

        self.reset_panel = Panel("Factory reset", Confidence.REVERSE_ENGINEERED, danger=True)
        self.reset_panel.add(
            label(
                "Erases both end limits, Zigbee membership, rotation direction and speed. The motor then tries to "
                "join a Zigbee network for about three minutes.",
                "hint",
            )
        )
        self.reset_button = button("Factory reset…", "danger")
        self.reset_panel.add_row(self.reset_button)
        self.disclosure.add(self.reset_panel)

        self.leave_panel = Panel("Leave Zigbee network", Confidence.TESTED, danger=True)
        self.leave_panel.add(
            label(
                "The motor leaves its Zigbee network and looks for another. Limits and settings are kept. "
                "Also on the Zigbee page, where it is the normal first step for a new motor.",
                "hint",
            )
        )
        self.leave_button = button("Leave network…", "danger")
        self.leave_panel.add_row(self.leave_button)
        self.disclosure.add(self.leave_panel)

        self.delivery_panel = Panel("Delivery mode", Confidence.REVERSE_ENGINEERED, danger=True)
        self.delivery_panel.add(
            label(
                "Switches the motor fully off until someone presses its physical button. If that button is inside "
                "the blind tube, the motor is unusable until the blind is dismantled.",
                "hint",
            )
        )
        self.delivery_button = button("Delivery mode…", "danger")
        self.delivery_panel.add_row(self.delivery_button)
        self.disclosure.add(self.delivery_panel)

        self.acknowledgement.toggled.connect(lambda _: self._update_enabled())
        self.reset_button.clicked.connect(self.factory_reset_requested.emit)
        self.leave_button.clicked.connect(self.leave_network_requested.emit)
        self.delivery_button.clicked.connect(self.delivery_mode_requested.emit)
        self._update_enabled()

    _auth_ok = False

    def collapse(self) -> None:
        """Collapse and disarm. Called on every launch and on disconnect — deliberately not remembered."""
        self.disclosure.collapse()
        self.acknowledgement.setChecked(False)

    def _update_enabled(self) -> None:
        armed = self.acknowledgement.isChecked() and self._auth_ok
        for widget in (self.reset_button, self.leave_button, self.delivery_button):
            widget.setEnabled(armed)

    def set_controls_enabled(self, enabled: bool, state: ConnectionState, busy: bool) -> None:
        self._auth_ok = enabled
        self._update_enabled()


__all__ = [
    "CalibrateSection",
    "ConfigSection",
    "ConnectSection",
    "DangerSection",
    "DeviceSection",
    "MoveSection",
    "RawSection",
    "Section",
    "ZigbeeSection",
]
