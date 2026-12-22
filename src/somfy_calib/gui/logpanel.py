"""The activity log column, plus the inspector block that sits above it.

The log is the primary feedback channel, not a debug afterthought: every operation is slow
and a mis-sent command produces no error, just no movement. So it gets a permanent column
rather than a collapsible drawer.
"""

from __future__ import annotations

import html
from datetime import datetime

from PySide6.QtGui import QFont, QGuiApplication
from PySide6.QtWidgets import (
    QButtonGroup,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QPlainTextEdit,
    QVBoxLayout,
    QWidget,
)

from ..ble.client import ConnectionState, LogEntry, LogLevel
from ..protocol import DeviceInfo
from .icons import icon
from .style import mono_family
from .tokens import S4, S8, S12, Palette
from .widgets import BatteryPill, MonoValue, button, label

#: Log levels that count as "traffic" for the TX/RX filter chip.
_TRAFFIC = (LogLevel.TX, LogLevel.RX)

_LEVEL_TAGS = {
    LogLevel.INFO: "··",
    LogLevel.TX: "→",
    LogLevel.RX: "←",
    LogLevel.OK: "ok",
    LogLevel.WARN: "!",
    LogLevel.ERROR: "✗",
}


class Inspector(QFrame):
    """The motor's vital signs, always visible above the log.

    Borrowed from the rejected "Workbench" direction: the state you check most often should
    never require navigating to a section.
    """

    def __init__(self, palette: Palette, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("InspectorBlock")
        layout = QGridLayout(self)
        layout.setContentsMargins(S12, S12, S12, S12)
        layout.setHorizontalSpacing(S12)
        layout.setVerticalSpacing(S4)
        layout.setColumnStretch(1, 1)

        self.state_value = MonoValue("Disconnected")
        self.device_value = MonoValue("—")
        self.firmware_value = MonoValue("—")
        self.eui64_value = MonoValue("—")
        self.battery = BatteryPill(palette)
        self.battery.setVisible(False)

        rows = (
            ("State", self.state_value),
            ("Device", self.device_value),
            ("Firmware", self.firmware_value),
            ("EUI64", self.eui64_value),
        )
        for row, (name, widget) in enumerate(rows):
            layout.addWidget(label(name, "micro"), row, 0)
            layout.addWidget(widget, row, 1)

        battery_row = QHBoxLayout()
        battery_row.addWidget(self.battery)
        self.battery_missing = MonoValue("—")
        battery_row.addWidget(self.battery_missing)
        battery_row.addStretch(1)
        layout.addWidget(label("Battery", "micro"), len(rows), 0)
        layout.addLayout(battery_row, len(rows), 1)

    def set_palette_colors(self, palette: Palette) -> None:
        self.battery.set_palette_colors(palette)

    def set_state(self, state: ConnectionState, confirmed: bool) -> None:
        text = {
            ConnectionState.DISCONNECTED: "Disconnected",
            ConnectionState.CONNECTING: "Connecting…",
            ConnectionState.CONNECTED: "Connected, not authenticated",
            ConnectionState.AUTHENTICATED: "Authenticated (verified)" if confirmed else "PIN sent, unverified",
        }[state]
        self.state_value.setText(text)

    def set_device(self, name: str | None, address: str | None) -> None:
        self.device_value.setText(name or address or "—")
        self.device_value.setToolTip(address or "")

    def set_info(self, info: DeviceInfo) -> None:
        self.firmware_value.setText(info.firmware_release or info.software_revision or "—")
        self.eui64_value.setText(info.zigbee_eui64 or "—")
        self.battery.set_percent(info.battery_percent)
        self.battery_missing.setText("Not reported")
        self.battery_missing.setVisible(info.battery_percent is None)

    def clear_info(self) -> None:
        self.firmware_value.setText("—")
        self.eui64_value.setText("—")
        self.battery.set_percent(None)
        self.battery_missing.setText("—")
        self.battery_missing.setVisible(True)


class LogPanel(QFrame):
    """Filterable, colourised activity console."""

    MAX_LINES = 4000

    def __init__(self, palette: Palette, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("LogPanel")
        self._palette = palette
        self._entries: list[tuple[datetime, LogEntry]] = []
        self._filter = "all"

        layout = QVBoxLayout(self)
        layout.setContentsMargins(S12, S12, S12, S12)
        layout.setSpacing(S8)

        self.inspector = Inspector(palette)
        layout.addWidget(self.inspector)

        header = QHBoxLayout()
        header.setSpacing(S4)
        header.addWidget(label("Activity", "micro"))
        header.addStretch(1)

        self._chips = QButtonGroup(self)
        self._chips.setExclusive(True)
        for index, (key, text) in enumerate((("all", "All"), ("traffic", "TX/RX"), ("problems", "Problems"))):
            chip = button(text, "chip")
            chip.setCheckable(True)
            chip.setChecked(index == 0)
            chip.setProperty("filter_key", key)
            self._chips.addButton(chip, index)
            header.addWidget(chip)
        self._chips.idClicked.connect(self._on_filter_changed)
        layout.addLayout(header)

        self.view = QPlainTextEdit()
        self.view.setObjectName("LogView")
        self.view.setReadOnly(True)
        self.view.setUndoRedoEnabled(False)
        self.view.setMaximumBlockCount(self.MAX_LINES)
        self.view.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth)
        font = QFont(mono_family())
        font.setStyleHint(QFont.StyleHint.Monospace)
        font.setFixedPitch(True)
        font.setPointSizeF(11.0)
        self.view.setFont(font)
        layout.addWidget(self.view, 1)

        footer = QHBoxLayout()
        footer.setSpacing(S8)
        self.copy_button = button("Copy", "ghost")
        self.clear_button = button("Clear", "ghost")
        self.copy_button.clicked.connect(self._copy)
        self.clear_button.clicked.connect(self.clear)
        footer.addWidget(self.copy_button)
        footer.addWidget(self.clear_button)
        footer.addStretch(1)
        layout.addLayout(footer)

        self.set_palette_colors(palette)

    def set_palette_colors(self, palette: Palette) -> None:
        self._palette = palette
        self.inspector.set_palette_colors(palette)
        self.copy_button.setIcon(icon("copy", palette.text_mid, 14))
        self.clear_button.setIcon(icon("trash", palette.text_mid, 14))
        self._rerender()

    # ─── Content ────────────────────────────────────────────────────────────

    def append(self, entry: LogEntry) -> None:
        timestamp = datetime.now()
        self._entries.append((timestamp, entry))
        if len(self._entries) > self.MAX_LINES:
            del self._entries[: len(self._entries) - self.MAX_LINES]
        if self._passes_filter(entry):
            self.view.appendHtml(self._format(timestamp, entry))
            self._scroll_to_end()

    def clear(self) -> None:
        self._entries.clear()
        self.view.clear()

    def plain_text(self) -> str:
        return "\n".join(
            f"{ts:%H:%M:%S}  {_LEVEL_TAGS[e.level]}  {e.message}" + (f"    {e.detail}" if e.detail else "")
            for ts, e in self._entries
        )

    def _copy(self) -> None:
        clipboard = QGuiApplication.clipboard()
        if clipboard is not None:
            clipboard.setText(self.plain_text())

    def _on_filter_changed(self, index: int) -> None:
        btn = self._chips.button(index)
        if btn is not None:
            self._filter = str(btn.property("filter_key"))
            self._rerender()

    def _passes_filter(self, entry: LogEntry) -> bool:
        if self._filter == "traffic":
            return entry.level in _TRAFFIC
        if self._filter == "problems":
            return entry.level in (LogLevel.WARN, LogLevel.ERROR)
        return True

    def _rerender(self) -> None:
        self.view.clear()
        for timestamp, entry in self._entries:
            if self._passes_filter(entry):
                self.view.appendHtml(self._format(timestamp, entry))
        self._scroll_to_end()

    def _scroll_to_end(self) -> None:
        bar = self.view.verticalScrollBar()
        if bar is not None:
            bar.setValue(bar.maximum())

    def _format(self, timestamp: datetime, entry: LogEntry) -> str:
        pal = self._palette
        colour = {
            LogLevel.INFO: pal.text_mid,
            LogLevel.TX: pal.accent_ink,
            LogLevel.RX: pal.text_hi,
            LogLevel.OK: pal.verified,
            LogLevel.WARN: pal.experimental,
            LogLevel.ERROR: pal.danger,
        }[entry.level]
        tag = _LEVEL_TAGS[entry.level]
        message = html.escape(entry.message)
        line = (
            f'<span style="color:{pal.text_lo}">{timestamp:%H:%M:%S}</span> '
            f'<span style="color:{colour}">{html.escape(tag)}</span> '
            f'<span style="color:{colour}">{message}</span>'
        )
        if entry.detail:
            indent = "&nbsp;" * 9
            line += f'<br/><span style="color:{pal.text_lo}">{indent}{html.escape(entry.detail)}</span>'
        return line


__all__ = ["Inspector", "LogPanel"]
