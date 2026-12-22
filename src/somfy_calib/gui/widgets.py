"""Reusable UI building blocks: badges, panels, the stepper, the limit picture, the jog bar.

Four widgets are custom-painted (:class:`ConnectionStepper`, :class:`LimitPicture`,
:class:`StepDot`, :class:`BatteryPill`); everything else is a stock Qt widget wearing a
dynamic property. That ratio is deliberate — each painter is a light/dark maintenance
burden.
"""

from __future__ import annotations

from collections.abc import Iterable

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen, QWheelEvent
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QSlider,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ..ble.client import ConnectionState
from ..protocol import DEFAULT_LIFT_STEP, MAX_POSITION, MAX_STEP, MIN_STEP, Confidence, Direction
from .icons import icon
from .style import mono_family, set_prop
from .tokens import H_JOG, R_PANEL, S8, S12, S16, Palette

# ─── Small helpers ───────────────────────────────────────────────────────────


def hline() -> QFrame:
    line = QFrame()
    line.setObjectName("Divider")
    line.setFrameShape(QFrame.Shape.HLine)
    return line


def label(text: str, role: str = "") -> QLabel:
    widget = QLabel(text)
    if role:
        widget.setProperty("role", role)
    widget.setWordWrap(role in ("hint", "meta", ""))
    return widget


def button(text: str, variant: str = "", tooltip: str = "") -> QPushButton:
    btn = QPushButton(text)
    if variant:
        btn.setProperty("variant", variant)
    if variant in ("", "primary", "danger"):
        btn.setMinimumWidth(112)  # so neighbouring buttons do not all have different widths
    if tooltip:
        btn.setToolTip(tooltip)
    return btn


class ConfidenceBadge(QLabel):
    """A TESTED / UNTESTED / EXPERIMENTAL pill.

    The tooltip always states which of the reference's four confidence grades applies and
    what that grade means, so the two-tier simplification never hides the detail.
    """

    def __init__(self, confidence: Confidence, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.set_confidence(confidence)

    def set_confidence(self, confidence: Confidence) -> None:
        self.setText(confidence.label)
        # UNKNOWN keeps its own muted grey: "we do not know what this does" is a different
        # statement from "we inferred what this does", and flattening them would lose it.
        kind = "unknown" if confidence is Confidence.UNKNOWN else confidence.tier
        set_prop(self, "badge", kind)
        self.setToolTip(confidence.detail)
        self.setCursor(Qt.CursorShape.WhatsThisCursor)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Maximum)


class Panel(QFrame):
    """A titled card. Carries a confidence badge and, when experimental, an amber edge."""

    def __init__(
        self,
        title: str,
        confidence: Confidence | None = None,
        subtitle: str = "",
        danger: bool = False,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("Panel")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)

        if danger:
            set_prop(self, "confidence", "danger")
        elif confidence is not None and confidence.is_experimental:
            # Only the genuinely-inferred tier gets the amber edge. An UNTESTED panel
            # carries its badge but not the visual alarm — the distinction is the point.
            set_prop(self, "confidence", "experimental")

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        header = QFrame()
        header.setObjectName("PanelHeader")
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(S16, S12, S16, S12)
        header_layout.setSpacing(S8)

        title_label = label(title, "section")
        if danger:
            # `tone`, not `role`: role already carries "section" and holds one value.
            set_prop(title_label, "tone", "danger")
        header_layout.addWidget(title_label)
        # Only where there is something to warn about: a "tested" chip on every card says nothing.
        if confidence is not None and not confidence.is_hardware_confirmed:
            header_layout.addWidget(ConfidenceBadge(confidence))
        header_layout.addStretch(1)
        self.header_layout = header_layout
        outer.addWidget(header)

        if subtitle:
            sub = label(subtitle, "hint")
            sub.setContentsMargins(S16, 0, S16, S8)
            outer.addWidget(sub)

        # objectName + transparent background is load-bearing. The global stylesheet sets
        # `QWidget { background-color: bg_base }`, and a plain QWidget *does* honour that,
        # so without this the body host paints the page colour over the card — flattening
        # every panel and squaring off its rounded bottom corners.
        body = QWidget()
        body.setObjectName("PanelBody")
        self.body_widget = body
        self.body = QVBoxLayout(body)
        self.body.setContentsMargins(S16, S8, S16, S16)
        self.body.setSpacing(S12)
        outer.addWidget(body)

    def add(self, widget: QWidget) -> QWidget:
        self.body.addWidget(widget)
        return widget

    def add_row(self, *widgets: QWidget, stretch_last: bool = False) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(S8)
        for widget in widgets:
            row.addWidget(widget)
        if not stretch_last:
            row.addStretch(1)
        self.body.addLayout(row)
        return row


class CollapsibleSection(QWidget):
    """A disclosure header plus a body. No animation — Qt Widgets has no QSS transitions.

    The danger variant styles its header as a warning rather than a disclosure triangle,
    so revealing destructive controls is itself a deliberate act.
    """

    def __init__(self, title: str, danger: bool = False, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(S8)

        self._danger = danger
        self._title = title
        self.toggle = button("", "disclose" if danger else "ghost")
        if not danger:
            self.toggle.setProperty("disclosure", "true")
        self.toggle.setCheckable(True)
        self.toggle.setCursor(Qt.CursorShape.PointingHandCursor)
        self.toggle.toggled.connect(self._on_toggled)
        layout.addWidget(self.toggle)

        # Named and made transparent for the same reason as PanelBody: a plain QWidget
        # honours the global `QWidget { background-color }` rule, so an unnamed container
        # would paint the page colour over any card it is nested inside.
        self.body_widget = QWidget()
        self.body_widget.setObjectName("PanelBody")
        self.body = QVBoxLayout(self.body_widget)
        self.body.setContentsMargins(0, 0, 0, 0)
        self.body.setSpacing(S12)
        self.body_widget.setVisible(False)
        layout.addWidget(self.body_widget)

        self._refresh_text(False)

    def _on_toggled(self, checked: bool) -> None:
        self.body_widget.setVisible(checked)
        self._refresh_text(checked)

    def _refresh_text(self, expanded: bool) -> None:
        arrow = "▾" if expanded else "▸"
        if self._danger:
            self.toggle.setText(f"{arrow}  {self._title}")
        else:
            self.toggle.setText(f"{arrow}  {self._title}")

    def collapse(self) -> None:
        self.toggle.setChecked(False)

    def add(self, widget: QWidget) -> QWidget:
        self.body.addWidget(widget)
        return widget


# ─── Custom-painted widgets ──────────────────────────────────────────────────


class ConnectionStepper(QWidget):
    """Three-stage connection state machine: Connected → Authenticated → Verified.

    The third stage is *Verified*, not *Ready*, because the motor never acknowledges the
    auth write — only seeing it jog after Identify proves the PIN was right.
    """

    STAGES = ("Connected", "Authenticated", "Verified")

    def __init__(self, palette: Palette, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._palette = palette
        self._state = ConnectionState.DISCONNECTED
        self._confirmed = False
        self._busy = False
        self._angle = 0
        self.setFixedHeight(38)
        self.setMinimumWidth(300)
        self._timer = QTimer(self)
        self._timer.setInterval(16)
        self._timer.timeout.connect(self._tick)

    def set_palette_colors(self, palette: Palette) -> None:
        self._palette = palette
        self.update()

    def set_state(self, state: ConnectionState, confirmed: bool = False) -> None:
        self._state = state
        self._confirmed = confirmed
        self.update()

    def set_busy(self, busy: bool) -> None:
        self._busy = busy
        if busy and not self._timer.isActive():
            self._timer.start()
        elif not busy:
            self._timer.stop()
        self.update()

    def _tick(self) -> None:
        self._angle = (self._angle + 8) % 360
        self.update()

    def _reached(self, index: int) -> bool:
        if index == 0:
            return self._state in (ConnectionState.CONNECTED, ConnectionState.AUTHENTICATED)
        if index == 1:
            return self._state is ConnectionState.AUTHENTICATED
        return self._state is ConnectionState.AUTHENTICATED and self._confirmed

    def _active_index(self) -> int:
        if self._state is ConnectionState.DISCONNECTED:
            return 0
        if self._state is ConnectionState.CONNECTING:
            return 0
        if self._state is ConnectionState.CONNECTED:
            return 1
        return 2 if not self._confirmed else -1

    def paintEvent(self, event: object) -> None:  # noqa: N802 - Qt naming
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        pal = self._palette
        count = len(self.STAGES)
        slot = self.width() / count
        radius = 5.0
        cy = 13.0
        active = self._active_index()

        font = QFont(self.font())
        font.setPointSizeF(9.5)
        painter.setFont(font)

        for index, name in enumerate(self.STAGES):
            cx = slot * index + slot / 2

            if index < count - 1:
                painter.setPen(QPen(QColor(pal.border_strong), 1.4))
                painter.drawLine(QPointF(cx + radius + 6, cy), QPointF(cx + slot - radius - 6, cy))

            reached = self._reached(index)
            is_active = index == active

            if reached:
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QColor(pal.accent))
                painter.drawEllipse(QPointF(cx, cy), radius, radius)
            elif is_active:
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.setPen(QPen(QColor(pal.accent_ink), 1.6))
                painter.drawEllipse(QPointF(cx, cy), radius, radius)
                if self._busy:
                    arc = QRectF(cx - radius - 3.5, cy - radius - 3.5, (radius + 3.5) * 2, (radius + 3.5) * 2)
                    painter.drawArc(arc, -self._angle * 16, 100 * 16)
            else:
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.setPen(QPen(QColor(pal.border_strong), 1.4))
                painter.drawEllipse(QPointF(cx, cy), radius, radius)

            painter.setPen(QColor(pal.text_hi if reached else pal.text_lo))
            painter.drawText(QRectF(cx - slot / 2, cy + 8, slot, 16), Qt.AlignmentFlag.AlignCenter, name)

        painter.end()


class LimitPicture(QWidget):
    """A blind showing what the current calibration step is about: 0 start, 1 bottom, 2 top, 3 check, 4 done."""

    def __init__(self, palette: Palette, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._palette = palette
        self._stage = 0
        self.setFixedSize(181, 208)

    def set_palette_colors(self, palette: Palette) -> None:
        self._palette = palette
        self.update()

    def set_stage(self, stage: int) -> None:
        self._stage = stage
        self.update()

    def paintEvent(self, event: object) -> None:  # noqa: N802 - Qt naming
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        pal, stage = self._palette, self._stage
        left, width, top, bottom = 1.0, 112.0, 44.0, 184.0

        # Window frame, then the shade hanging from its head rail.
        painter.setPen(QPen(QColor(pal.outline), pal.outline_width + 1.0))
        painter.setBrush(QColor(pal.bg_inset))
        painter.drawRoundedRect(QRectF(left, 12, width, 188), 5, 5)
        shade_end = {1: 90.0, 2: 150.0, 3: top, 4: top}.get(stage, 114.0)
        shade = QRectF(left + 6, 22, width - 12, shade_end - 22)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(pal.bg_hover))
        painter.drawRect(shade)
        painter.setPen(QPen(QColor(pal.border_strong), 1))
        y = shade.top() + 12
        while y < shade.bottom() - 4:
            painter.drawLine(QPointF(shade.left(), y), QPointF(shade.right(), y))
            y += 12
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(pal.blind_head))
        painter.drawRoundedRect(QRectF(left + 3, 15, width - 6, 8), 3, 3)
        painter.setBrush(QColor(pal.blind_rail))
        painter.drawRoundedRect(QRectF(shade.left(), shade.bottom() - 5, shade.width(), 5), 2, 2)

        # The two stops: green once saved, blue while being set, grey before that.
        font = QFont(self.font())
        font.setPointSizeF(12.0)
        font.setWeight(QFont.Weight.DemiBold)
        painter.setFont(font)
        for y, text, own_stage in ((top, "Top", 2), (bottom, "Bottom", 1)):
            colour = pal.verified if stage > own_stage else pal.accent_ink if stage == own_stage else pal.text_lo
            painter.setPen(
                QPen(QColor(colour), 3, Qt.PenStyle.SolidLine if stage >= own_stage else Qt.PenStyle.DashLine)
            )
            painter.drawLine(QPointF(left, y), QPointF(left + width, y))
            painter.setPen(QColor(colour))
            painter.drawText(QRectF(left + width + 6, y - 10, 62, 20), Qt.AlignmentFlag.AlignVCenter, text)

        if stage in (1, 2):
            painter.setPen(QPen(QColor(pal.accent_ink), 3, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            tip, tail = (174.0, 104.0) if stage == 1 else (56.0, 138.0)
            back = -9 if stage == 1 else 9
            x = left + width / 2
            painter.drawLine(QPointF(x, tail), QPointF(x, tip))
            painter.drawPolyline([QPointF(x - 8, tip + back), QPointF(x, tip), QPointF(x + 8, tip + back)])
        elif stage == 3:  # the small movement to look out for
            painter.setPen(QPen(QColor(pal.accent_ink), 3, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            x = left + width / 2
            painter.drawLine(QPointF(x, 64), QPointF(x, 92))
            for tip, back in ((62.0, 8), (94.0, -8)):
                painter.drawPolyline([QPointF(x - 7, tip + back), QPointF(x, tip), QPointF(x + 7, tip + back)])
        elif stage == 4:
            x = left + width / 2
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(pal.verified))
            painter.drawEllipse(QPointF(x, 116), 22, 22)
            painter.setPen(QPen(QColor(pal.bg_raised), 4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            painter.drawPolyline([QPointF(x - 9, 117), QPointF(x - 2, 124), QPointF(x + 10, 109)])
        painter.end()


def add_step_dot(panel: Panel, number: int, palette: Palette) -> StepDot:
    """Number a panel, and indent its content so it lines up with the title, not the dot."""
    dot = StepDot(number, palette)
    panel.header_layout.insertWidget(0, dot)
    panel.body.setContentsMargins(S16 + dot.width() + S8, S8, S16, S16)
    return dot


class StepDot(QWidget):
    """Numbered circle for the calibration stepper; becomes a check when complete."""

    def __init__(self, number: int, palette: Palette, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._number = number
        self._palette = palette
        self._state = "pending"
        self.setFixedSize(24, 24)

    def set_palette_colors(self, palette: Palette) -> None:
        self._palette = palette
        self.update()

    def set_state(self, state: str) -> None:
        """``pending`` | ``active`` | ``done``."""
        self._state = state
        self.update()

    def paintEvent(self, event: object) -> None:  # noqa: N802 - Qt naming
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        pal = self._palette
        centre = QPointF(12, 12)

        if self._state == "done":
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(pal.verified))
            painter.drawEllipse(centre, 11, 11)
            pen = QPen(QColor(pal.bg_raised), 2.0)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            painter.setPen(pen)
            painter.drawPolyline([QPointF(7, 12), QPointF(10.5, 15.5), QPointF(17, 8.5)])
        else:
            is_active = self._state == "active"
            colour = QColor(pal.accent_ink if is_active else pal.border_strong)
            painter.setBrush(QColor(pal.accent) if is_active else Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(colour, 1.5))
            painter.drawEllipse(centre, 11, 11)
            font = QFont(self.font())
            font.setPointSizeF(10.0)
            font.setWeight(QFont.Weight.DemiBold)
            painter.setFont(font)
            painter.setPen(QColor(pal.on_accent if is_active else pal.text_lo))
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, str(self._number))

        painter.end()


class BatteryPill(QWidget):
    """Battery indicator — drawn rather than glyphed, because the fill level is the point."""

    def __init__(self, palette: Palette, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._palette = palette
        self._percent: int | None = None
        self.setFixedSize(46, 22)
        self.setToolTip("Battery level (motor)")

    def set_palette_colors(self, palette: Palette) -> None:
        self._palette = palette
        self.update()

    def set_percent(self, percent: int | None) -> None:
        self._percent = percent
        self.setVisible(percent is not None)
        self.update()

    def paintEvent(self, event: object) -> None:  # noqa: N802 - Qt naming
        if self._percent is None:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        pal = self._palette

        body = QRectF(1, 5, 22, 12)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor(pal.text_lo), 1.2))
        painter.drawRoundedRect(body, 3, 3)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(pal.text_lo))
        painter.drawRoundedRect(QRectF(23.5, 8.5, 2.5, 5), 1, 1)

        fill_colour = QColor(pal.danger if self._percent <= 15 else pal.verified)
        inner_width = (body.width() - 4) * max(0, min(100, self._percent)) / 100
        if inner_width > 0.5:
            painter.setBrush(fill_colour)
            painter.drawRoundedRect(QRectF(body.left() + 2, body.top() + 2, inner_width, body.height() - 4), 1.5, 1.5)

        font = QFont(self.font())
        font.setPointSizeF(9.0)
        painter.setFont(font)
        painter.setPen(QColor(pal.text_mid))
        painter.drawText(
            QRectF(28, 4, 18, 14), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, f"{self._percent}"
        )
        painter.end()


# ─── Jog bar ─────────────────────────────────────────────────────────────────


class PositionSlider(QSlider):
    """A slider that ignores the scroll wheel, so a stray swipe cannot move the blind."""

    def wheelEvent(self, event: QWheelEvent) -> None:  # noqa: N802 - Qt naming
        event.ignore()


class JogBar(QFrame):
    """The always-visible movement strip pinned to the bottom of the content column.

    It never moves and never changes when you switch sections — that stability is the whole
    point, because it is operated while looking at the blind rather than the screen.
    Stop stays enabled whenever a connection exists, even unauthenticated.

    **Hold to keep moving.** The motor has no "move until I say stop" command for an
    uncalibrated blind — the protocol only offers a discrete step per write — so continuous
    motion is synthesised by repeating the step for as long as the button is held. Driving a
    blind to its end limit is tens of steps, and clicking that many times is the wrong way to
    spend the trip.

    The repeat is *self-pacing*: the next step is only requested once the previous one has
    been acknowledged (see :meth:`is_holding`). Firing on a fixed timer instead would queue
    writes faster than the motor accepts them, and the worker would reject the overflow as
    "Busy" — turning a held button into a stream of errors.

    **Open, Close and the percentage slider** all send an absolute go-to-position, which every
    calibrated motor supports, unlike the venetian-only open/close characteristics.
    """

    jog_up = Signal(int)
    jog_down = Signal(int)
    stop_pressed = Signal()
    position_requested = Signal(int)

    def __init__(self, palette: Palette, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("JogBar")
        self._palette = palette

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, S12, 0, 0)
        layout.setSpacing(S8)

        # One grid for both sliders, so labels, tracks and values share the same edges.
        grid = QGridLayout()
        grid.setHorizontalSpacing(S12)
        grid.setVerticalSpacing(S8)
        grid.setColumnStretch(1, 1)
        value_width = 92

        hint = "Only works once both end limits are set."
        self.position_slider = PositionSlider(Qt.Orientation.Horizontal)
        self.position_slider.setRange(0, 100)
        self.position_slider.setAccessibleName("Blind position, percent closed")
        self.position_slider.setToolTip(f"Drag and let go to move the blind. {hint}")
        self.position_value = label("—", "micro")
        self.position_value.setFixedWidth(value_width)
        self.position_value.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.position_value.setToolTip("The last position requested. The motor does not report where it is.")
        grid.addWidget(label("Position", "micro"), 0, 0)
        grid.addWidget(self.position_slider, 0, 1)
        grid.addWidget(self.position_value, 0, 2)

        # Arrow keys and clicks on the track arrive in bursts; send only where they end up.
        self._position_timer = QTimer(self)
        self._position_timer.setSingleShot(True)
        self._position_timer.setInterval(300)
        self._position_timer.timeout.connect(self._emit_slider_position)
        self.position_slider.valueChanged.connect(self._show_percent)
        self._pressed_percent = 0
        self.position_slider.sliderPressed.connect(self._on_slider_pressed)
        self.position_slider.sliderReleased.connect(self._on_slider_released)
        self.position_slider.actionTriggered.connect(self._on_slider_action)

        self.step_spin = QSpinBox()
        self.step_spin.setRange(MIN_STEP, MAX_STEP)
        self.step_spin.setValue(DEFAULT_LIFT_STEP)
        self.step_spin.setFixedWidth(value_width)
        self.step_spin.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.step_spin.setToolTip(
            "Distance of one step, 1-500. Hold Up or Down to keep stepping; use a small value "
            "for fine control near the end limits."
        )

        self.step_slider = QSlider(Qt.Orientation.Horizontal)
        self.step_slider.setRange(MIN_STEP, MAX_STEP)
        self.step_slider.setValue(DEFAULT_LIFT_STEP)
        grid.addWidget(label("Step", "micro"), 1, 0)
        grid.addWidget(self.step_slider, 1, 1)
        grid.addWidget(self.step_spin, 1, 2)

        self.step_spin.valueChanged.connect(self.step_slider.setValue)
        self.step_slider.valueChanged.connect(self.step_spin.setValue)
        layout.addLayout(grid)

        buttons = QHBoxLayout()
        buttons.setSpacing(S8)
        self.open_button = button("Open", "jog", f"Open fully. {hint}")
        self.up_button = button("Up", "jog")
        self.stop_button = button("Stop", "jog")
        self.stop_button.setObjectName("JogStop")
        self.down_button = button("Down", "jog")
        self.close_button = button("Close", "jog", f"Close fully. {hint}")
        for btn in (self.open_button, self.up_button, self.stop_button, self.down_button, self.close_button):
            btn.setMinimumHeight(H_JOG)
            buttons.addWidget(btn, 1)
        layout.addLayout(buttons)

        self.open_button.clicked.connect(lambda: self._request_position(0))
        self.close_button.clicked.connect(lambda: self._request_position(MAX_POSITION))
        self._held: Direction | None = None
        self.up_button.pressed.connect(lambda: self._begin(Direction.UP))
        self.down_button.pressed.connect(lambda: self._begin(Direction.DOWN))
        for btn in (self.up_button, self.down_button):
            btn.released.connect(self._end)
        self.stop_button.clicked.connect(self._on_stop)

        self.set_palette_colors(palette)

    def set_cue(self, direction: Direction | None) -> None:
        """Highlight the button the current calibration step asks for."""
        set_prop(self.up_button, "cue", "true" if direction is Direction.UP else "false")
        set_prop(self.down_button, "cue", "true" if direction is Direction.DOWN else "false")

    # ─── Absolute position ──────────────────────────────────────────────────

    def _show_percent(self, percent: int) -> None:
        self.position_value.setText(f"{percent}% closed")

    def _on_slider_pressed(self) -> None:
        self._pressed_percent = self.position_slider.value()

    def _on_slider_released(self) -> None:
        # Clicking the handle without dragging it is not a request to move the blind.
        if self.position_slider.value() != self._pressed_percent:
            self._position_timer.start()

    def _on_slider_action(self, _action: int) -> None:
        # A drag also lands here on every pixel; that one is sent on release instead.
        if not self.position_slider.isSliderDown():
            self._position_timer.start()

    def _emit_slider_position(self) -> None:
        self._request_position(round(self.position_slider.value() * MAX_POSITION / 100))

    def _request_position(self, position: int) -> None:
        self._position_timer.stop()
        self.position_requested.emit(position)

    def set_position(self, position: int | None) -> None:
        """Show the last commanded position; ``None`` once a jog or stop makes it unknown."""
        if self.position_slider.isSliderDown() or self._position_timer.isActive():
            return  # the user is choosing a new position; do not pull the handle away
        if position is None:
            self.position_value.setText("—")
            return
        percent = round(position * 100 / MAX_POSITION)
        self.position_slider.setValue(percent)
        self._show_percent(percent)

    # ─── Hold-to-move ───────────────────────────────────────────────────────

    def _begin(self, direction: Direction) -> None:
        self._held = direction
        self._emit_step(direction)

    def _end(self) -> None:
        self._held = None

    def _on_stop(self) -> None:
        # Releasing the hold first: otherwise an in-flight jog completing after the stop
        # would see a still-held button and immediately request another step.
        self._held = None
        self._position_timer.stop()
        self.stop_pressed.emit()

    def _emit_step(self, direction: Direction) -> None:
        signal = self.jog_up if direction is Direction.UP else self.jog_down
        signal.emit(self.step_spin.value())

    def is_holding(self, direction: Direction) -> bool:
        """True while that button is still down, so the caller can request another step."""
        return self._held is direction and self.isEnabled()

    def continue_hold(self, direction: Direction) -> bool:
        """Request the next step if the button is still held. Returns whether it did."""
        if not self.is_holding(direction):
            return False
        button = self.up_button if direction is Direction.UP else self.down_button
        if not button.isEnabled() or not button.isDown():
            self._held = None
            return False
        self._emit_step(direction)
        return True

    def release_hold(self) -> None:
        """Drop any hold — used when a jog fails, so a failure does not repeat forever."""
        self._held = None

    def set_palette_colors(self, palette: Palette) -> None:
        self._palette = palette
        self.open_button.setIcon(icon("arrow-up-end", palette.text_hi, 20))
        self.close_button.setIcon(icon("arrow-down-end", palette.text_hi, 20))
        self.up_button.setIcon(icon("arrow-up", palette.text_hi, 20))
        self.down_button.setIcon(icon("arrow-down", palette.text_hi, 20))
        self.stop_button.setIcon(icon("stop", palette.danger, 18))

    @property
    def step(self) -> int:
        return int(self.step_spin.value())

    def set_step(self, value: int) -> None:
        self.step_spin.setValue(max(MIN_STEP, min(MAX_STEP, value)))

    def set_enabled_state(self, may_move: bool, connected: bool) -> None:
        """Enable the controls. ``may_move`` must NOT include a "not busy" term.

        Disabling a *pressed* button makes Qt release it, which clears the hold and ends
        the repeat after a single step. Since a jog is in flight for most of the time the
        button is held, gating on busy meant hold-to-move never worked at all.

        Nothing is lost by leaving them enabled: the repeat is self-pacing (one request per
        acknowledgement), and the worker rejects genuinely overlapping submissions anyway.
        """
        self.up_button.setEnabled(may_move)
        self.down_button.setEnabled(may_move)
        for widget in (
            self.open_button,
            self.close_button,
            self.position_slider,
            self.step_slider,
            self.step_spin,
        ):
            widget.setEnabled(may_move)
        if not may_move:
            self._position_timer.stop()
        # Stop must be reachable whenever the motor might be moving.
        self.stop_button.setEnabled(connected)


# ─── Segmented control ───────────────────────────────────────────────────────


class SegmentedControl(QWidget):
    """A row of mutually exclusive buttons.

    QSS has no ``:first-child``, so the corner radii are applied via ``objectName`` on the
    first and last buttons instead.
    """

    changed = Signal(int)

    def __init__(self, options: Iterable[str], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self.group = QButtonGroup(self)
        self.group.setExclusive(True)

        buttons = [button(text, "segment") for text in options]
        for index, btn in enumerate(buttons):
            btn.setCheckable(True)
            if index == 0:
                btn.setObjectName("SegFirst")
            if index == len(buttons) - 1:
                btn.setObjectName("SegLast")
            self.group.addButton(btn, index)
            layout.addWidget(btn)
        layout.addStretch(1)
        self.group.idClicked.connect(self.changed.emit)

    def set_current(self, index: int) -> None:
        btn = self.group.button(index)
        if btn is not None:
            btn.setChecked(True)

    def current(self) -> int:
        return int(self.group.checkedId())


class DangerAcknowledgement(QCheckBox):
    """The arming checkbox for destructive controls."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__("I understand this can make the motor unusable.", parent)
        self.setObjectName("DangerAck")


class MonoValue(QLabel):
    """A monospaced value label, for readouts and hex.

    Wraps by default: these carry raw hex, and the section scroll areas disable horizontal
    scrolling, so an unwrapped 60-byte read would be clipped with no way to reach the rest
    — in the Raw BLE section, which exists precisely as the escape hatch.
    """

    def __init__(self, text: str = "—", parent: QWidget | None = None) -> None:
        super().__init__(text, parent)
        self.setProperty("role", "mono")
        self.setWordWrap(True)
        font = QFont(mono_family())
        font.setStyleHint(QFont.StyleHint.Monospace)
        font.setFixedPitch(True)
        self.setFont(font)
        self.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)


def content_column(spacing: int = S16) -> tuple[QWidget, QVBoxLayout]:
    """A centred, width-capped column so content does not sprawl on a large display."""
    holder = QWidget()
    outer = QHBoxLayout(holder)
    outer.setContentsMargins(0, 0, 0, 0)
    outer.addStretch(1)

    inner = QWidget()
    inner.setMaximumWidth(720)
    inner.setMinimumWidth(420)
    layout = QVBoxLayout(inner)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(spacing)

    outer.addWidget(inner, 100)
    outer.addStretch(1)
    return holder, layout


__all__ = [
    "BatteryPill",
    "CollapsibleSection",
    "ConfidenceBadge",
    "ConnectionStepper",
    "DangerAcknowledgement",
    "JogBar",
    "LimitPicture",
    "MonoValue",
    "Panel",
    "R_PANEL",
    "SegmentedControl",
    "StepDot",
    "add_step_dot",
    "button",
    "content_column",
    "hline",
    "label",
]
