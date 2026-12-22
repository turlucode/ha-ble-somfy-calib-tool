"""Confirmation dialogs for destructive operations, and the Help walkthroughs."""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QScrollArea,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from .help_content import STYLE_KEYS
from .icons import icon
from .tokens import S8, S12, S16, S24, Palette
from .widgets import label


@dataclass(frozen=True)
class DestructiveAction:
    """Everything the confirmation dialog needs to describe one destructive operation."""

    title: str
    token: str
    """The word the user must type. Carried over from the reference CLI's vocabulary."""

    summary: str
    consequences: tuple[str, ...]
    recovery: str


FACTORY_RESET = DestructiveAction(
    title="Factory reset",
    token="yes-reset",
    summary="This erases everything the motor knows about itself and its network.",
    consequences=(
        "Both end limits are erased — the motor will ignore all Zigbee movement commands until you set them again.",
        "Zigbee network membership is erased. The motor leaves your network.",
        "Rotation direction, speed and other motor settings return to factory values.",
        "The motor enters programming mode for about 3 minutes (LED blinks amber) and tries to join a Zigbee network.",
    ),
    recovery=(
        "To recover: enable permit-join on your coordinator within those 3 minutes so the motor can rejoin, then come "
        "back here and set the upper and lower limits again."
    ),
)

LEAVE_NETWORK = DestructiveAction(
    title="Leave Zigbee network",
    token="yes-leave",
    summary="The motor leaves its current Zigbee network and attempts to rejoin one.",
    consequences=(
        "The motor drops off whichever Zigbee network it is currently on.",
        "If it is already on your network, it will disappear from Home Assistant / ZHA until it rejoins.",
        "End limits and motor configuration are NOT affected.",
    ),
    recovery=(
        "This is the normal, expected step for a brand-new motor: new Somfy motors act as their own Zigbee coordinator "
        "and must leave that network before they will join yours. Enable permit-join on your coordinator first, then "
        "run this."
    ),
)

CONFIG_RANGE_RESET = DestructiveAction(
    title="Write Application type",
    token="yes-config-write",
    summary="Changing the Application type erases the motor's calibration.",
    consequences=(
        "LiftRange and TiltRange are reset to null — the motor forgets both end limits.",
        "The motor will ignore all Zigbee movement commands again until you recalibrate it.",
        "The motor must be power-cycled before the change takes effect.",
        "You will have to redo the full limit-setting procedure afterwards.",
    ),
    recovery=(
        "This is the correct fix for a Venetian motor shipped with Application set to Roller, which "
        "has tilt disabled entirely. But it costs you the calibration: expect to power-cycle the motor "
        "and set both limits again from scratch."
    ),
)

DELIVERY_MODE = DestructiveAction(
    title="Delivery mode",
    token="yes-delivery",
    summary="The motor switches off and stays off until someone presses its physical button.",
    consequences=(
        "The motor stops responding to BLE and to Zigbee entirely.",
        "The ONLY way to wake it is a physical press of the button on the motor head.",
        "If that button is inside the blind tube and not reachable, the motor is effectively unusable until the blind "
        "is dismantled.",
    ),
    recovery="Make sure you can physically reach the motor's button before running this.",
)


class DestructiveConfirmDialog(QDialog):
    """Second gate for a destructive action: consequences plus a typed token.

    The arming checkbox in the Danger Zone panel is the first gate. This is the second. A
    typed token beats a plain OK button because it forces the user to assert *which*
    destructive thing they meant — and it keeps the vocabulary of the reference CLI
    (``yes-reset``, ``yes-leave``) that these users already know.
    """

    def __init__(self, action: DestructiveAction, palette: Palette, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._action = action
        self.setWindowTitle(action.title)
        self.setModal(True)
        self.setMinimumWidth(520)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(S24, S24, S24, S24)
        layout.setSpacing(S16)

        heading = QHBoxLayout()
        heading.setSpacing(S12)
        glyph = QLabel()
        glyph.setPixmap(icon("warning", palette.danger, 26).pixmap(26, 26))
        glyph.setFixedSize(26, 26)
        heading.addWidget(glyph, 0, Qt.AlignmentFlag.AlignTop)

        heading_text = QVBoxLayout()
        heading_text.setSpacing(S8 // 2)
        title = label(action.title, "title")
        # `tone`, not `role` — overwriting role would drop the 20px/600 title sizing and
        # render the last-chance confirmation heading at ordinary body size.
        title.setProperty("tone", "danger")
        heading_text.addWidget(title)
        heading_text.addWidget(label(action.summary, "hint"))
        heading.addLayout(heading_text, 1)
        layout.addLayout(heading)

        # One tight group, so every bullet is the same distance from the next; a stretch at the end
        # absorbs spare height instead of letting the word-wrapped labels grow and gap unevenly.
        bullets = QVBoxLayout()
        bullets.setSpacing(S8)
        for item in action.consequences:
            bullet = label(f"•  {item}")
            bullet.setWordWrap(True)
            bullets.addWidget(bullet)
        recovery = label(action.recovery, "hint")
        recovery.setWordWrap(True)
        bullets.addWidget(recovery)
        layout.addLayout(bullets)
        layout.addStretch(1)

        layout.addWidget(label(f"Type  {action.token}  to confirm.", "meta"))

        self.token_field = QLineEdit()
        self.token_field.setProperty("role", "mono")
        self.token_field.setPlaceholderText(action.token)
        self.token_field.textChanged.connect(self._on_text_changed)
        layout.addWidget(self.token_field)

        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        self.confirm_button = self.buttons.addButton(action.title, QDialogButtonBox.ButtonRole.DestructiveRole)
        self.confirm_button.setProperty("variant", "danger")
        self.confirm_button.setEnabled(False)
        self.confirm_button.clicked.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        layout.addWidget(self.buttons)
        # sizeHint() is computed before the labels wrap at this width, which leaves a blank band.
        self.resize(
            self.minimumWidth(), max(layout.heightForWidth(self.minimumWidth()), self.minimumSizeHint().height())
        )

    def _on_text_changed(self, text: str) -> None:
        self.confirm_button.setEnabled(text.strip() == self._action.token)


class HelpDialog(QDialog):
    """A scrollable rich-text walkthrough, coloured from the active palette."""

    def __init__(self, title: str, body_html: str, palette: Palette, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setModal(False)
        self.resize(660, 720)
        self._body_html = body_html

        layout = QVBoxLayout(self)
        layout.setContentsMargins(S16, S16, S16, S16)
        layout.setSpacing(S12)

        self._browser = QTextBrowser()
        self._browser.setOpenExternalLinks(True)
        layout.addWidget(self._browser, 1)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.close)
        buttons.accepted.connect(self.close)
        layout.addWidget(buttons)
        self.set_palette_colors(palette)

    def set_palette_colors(self, palette: Palette) -> None:
        """Fill the stylesheet colours of the help text. Hard-coded greys fail on one of the two themes."""
        html = self._body_html
        for key, colour in zip(STYLE_KEYS, (palette.text_mid, palette.experimental, palette.text_lo)):
            html = html.replace(key, colour)
        self._browser.setHtml(html)


def scrollable(widget: QWidget) -> QScrollArea:
    """Wrap a widget in a borderless vertical scroll area."""
    area = QScrollArea()
    area.setWidgetResizable(True)
    area.setFrameShape(QScrollArea.Shape.NoFrame)
    area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    # Always present, so a page that scrolls is not narrower than one that does not.
    area.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOn)
    area.setFocusPolicy(Qt.FocusPolicy.NoFocus)
    area.setWidget(widget)
    return area


__all__ = [
    "CONFIG_RANGE_RESET",
    "DELIVERY_MODE",
    "FACTORY_RESET",
    "LEAVE_NETWORK",
    "DestructiveAction",
    "DestructiveConfirmDialog",
    "HelpDialog",
    "scrollable",
]
