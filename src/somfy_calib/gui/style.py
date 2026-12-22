"""Global stylesheet generation and theme application.

One stylesheet, applied at ``QApplication`` level, generated from a :class:`Palette`.
Per-widget stylesheets are deliberately not used — they are what makes Qt apps slow and
inconsistent.

Everything Qt renders in a dated way is explicitly restyled here: scrollbars, spinbox
buttons, combobox drop-downs, tooltips, menus and table headers.
"""

from __future__ import annotations

from string import Template

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFontDatabase, QGuiApplication, QPalette
from PySide6.QtWidgets import QApplication, QWidget

from .tokens import (
    DARK,
    FS_BODY,
    FS_MICRO,
    FS_SMALL,
    H_CONTROL,
    H_JOG,
    H_NAV_ROW,
    LIGHT,
    MONO_FONT_CANDIDATES,
    PAPER,
    R_BADGE,
    R_CHIP,
    R_CTL,
    R_DEVICE_CHIP,
    R_PANEL,
    UI_FONT_CANDIDATES,
    Palette,
    ThemeMode,
)

_QSS = Template("""
/* ─── Baseline ───────────────────────────────────────────────────────── */
QWidget {
    background-color: $bg_base;
    color: $text_hi;
    font-family: $font_ui;
    font-size: ${fs_body}px;
    outline: none;
}
QWidget:disabled { color: $text_lo; }

QMainWindow, QDialog { background-color: $bg_base; }

QLabel { background: transparent; }
QLabel[role="title"]    { font-size: 20px; font-weight: 600; }
QLabel[role="section"]  { font-size: 15px; font-weight: 600; }
QLabel[role="meta"]     { color: $text_mid; font-size: ${fs_small}px; }
QLabel[role="hint"]     { color: $text_mid; font-size: ${fs_small}px; }
QLabel[role="micro"]    { color: $text_lo; font-size: ${fs_micro}px; font-weight: 500; }
QLabel[role="mono"]     { font-family: $font_mono; color: $text_mid; }
QLabel[role="readout"]  { font-family: $font_mono; font-size: 28px; font-weight: 600; }
QLabel[role="danger"]   { color: $danger; }
/* `role` holds one value, so a danger-coloured *title* needs its own selector rather than
   overwriting role="title" — which silently dropped it back to body size. */
QLabel[role="title"][tone="danger"]   { font-size: 20px; font-weight: 600; color: $danger; }
QLabel[role="section"][tone="done"] { font-size: 15px; font-weight: 600; color: $verified; }
QLabel[role="section"][tone="danger"] { font-size: 15px; font-weight: 600; color: $danger; }

/* ─── Panels ─────────────────────────────────────────────────────────── */
QFrame#Panel {
    background-color: $bg_raised;
    border: 1px solid $border;
    border-radius: ${r_panel}px;
}
QFrame#Panel[confidence="experimental"] {
    border-left: 3px solid $experimental;
}
QFrame#Panel[confidence="danger"] {
    background-color: $danger_soft;
    border: 1px solid $danger_border;
}
/* Steps not yet reached: dimmed, but still fully interactive. */
QFrame#Panel[muted="true"] { border-color: $border; }
QFrame#Panel[muted="true"] QLabel { color: $text_lo; }

QFrame#PanelHeader { background: transparent; border: none; }
/* The universal `QWidget { background-color }` rule above is honoured by plain QWidgets,
   so every container inside a Panel must opt out explicitly or it paints the page colour
   over the card and squares off its rounded bottom corners. */
QWidget#PanelBody { background: transparent; }
QFrame#Panel[confidence="experimental"] QFrame#PanelHeader {
    background-color: $experimental_header;
    border-top-left-radius: ${r_panel}px;
    border-top-right-radius: ${r_panel}px;
}

QFrame#Divider { background-color: $border; border: none; max-height: 1px; min-height: 1px; }
QFrame#VDivider { background-color: $border; border: none; max-width: 1px; min-width: 1px; }

/* ─── Header bar ─────────────────────────────────────────────────────── */
QFrame#HeaderBar {
    background-color: $bg_raised;
    border: none;
    border-bottom: 1px solid $border;
}
QLabel#AppMark { font-size: 14px; font-weight: 600; letter-spacing: 0.2px; }
QLabel#DeviceChip {
    background-color: $bg_inset;
    border: 1px solid $border;
    border-radius: ${r_device_chip}px;
    padding: 4px 12px;
    color: $text_mid;
    font-size: ${fs_small}px;
}

/* ─── Nav rail ───────────────────────────────────────────────────────── */
QListWidget#NavRail {
    background-color: $bg_base;
    border: none;
    border-right: 1px solid $border;
    padding: 8px 8px;
}
QListWidget#NavRail::item {
    height: ${h_nav}px;
    border-radius: ${r_ctl}px;
    padding-left: 4px;
}
QListWidget#NavRail::item:hover    { background-color: $bg_hover; }
QListWidget#NavRail::item:selected { background-color: $accent_soft; color: $text_hi; }

/* ─── Buttons ────────────────────────────────────────────────────────── */
QPushButton {
    background-color: $bg_raised;
    color: $text_hi;
    border: ${ow}px solid $outline;
    border-radius: ${r_ctl}px;
    padding: ${pv_btn}px ${ph_btn}px;
    min-height: ${h_ctl}px;
    font-size: ${fs_body}px;
}
QPushButton:hover   { background-color: $bg_hover; border-color: $accent_ink; }
QPushButton:pressed { background-color: $bg_inset; }
QPushButton:disabled {
    background-color: $bg_base;
    color: $text_lo;
    border-color: $border;
}

QPushButton[variant="primary"] {
    background-color: $accent;
    color: $on_accent;
    border: ${ow}px solid $primary_edge;
    font-weight: 600;
}
QPushButton[variant="primary"]:hover   { background-color: $accent_hover; border-color: $primary_edge_hover; }
QPushButton[variant="primary"]:disabled {
    background-color: $bg_hover; color: $text_lo; border-color: $border;
}

QPushButton[variant="ghost"] {
    background: transparent;
    border: 1px solid transparent;
    color: $text_mid;
    padding: 4px 10px;
    min-height: 24px;
}
/* Disclosure toggles are full-width, so centred text reads as a heading rather than as a
   control you can open. The danger variant already does this. */
QPushButton[variant="ghost"][disclosure="true"] { text-align: left; padding-left: 4px; }
QPushButton[variant="ghost"]:hover { background-color: $bg_hover; color: $text_hi; }

QPushButton[variant="danger"] {
    background: transparent;
    color: $danger;
    border: ${ow}px solid $danger_border;
    font-weight: 600;
}
QPushButton[variant="danger"]:hover   { background-color: $bg_hover; border-color: $danger; }
QPushButton[variant="danger"]:disabled { color: $text_lo; border-color: $border; background: transparent; }

QPushButton[variant="jog"] {
    background-color: $bg_raised;
    border: ${ow}px solid $outline;
    border-radius: ${r_panel}px;
    min-height: ${h_jog}px;
    font-size: 14px;
    font-weight: 600;
    color: $text_hi;
}
QPushButton[variant="jog"]:hover   { background-color: $bg_hover; border-color: $accent_ink; }
QPushButton[variant="jog"]:pressed { background-color: $accent_soft; border-color: $accent_ink; }
QPushButton[variant="jog"][cue="true"]:enabled { border-color: $accent_ink; background-color: $accent_soft; }
QPushButton[variant="jog"]:disabled { color: $text_lo; border-color: $border; }

QPushButton#JogStop {
    color: $danger;
    border-color: $danger_border;
}
QPushButton#JogStop:hover   { background-color: $bg_hover; border-color: $danger; }
QPushButton#JogStop:disabled { color: $text_lo; border-color: $border; }

QPushButton[variant="chip"] {
    background-color: $bg_inset;
    border: 1px solid $border;
    border-radius: ${r_chip}px;
    padding: 2px 12px;
    min-height: 22px;
    font-size: ${fs_small}px;
    color: $text_mid;
}
QPushButton[variant="chip"]:checked {
    background-color: $accent_soft;
    border-color: $accent_ink;
    color: $text_hi;
}

QPushButton[variant="segment"] {
    border-radius: 0px;
    min-height: ${h_ctl}px;
    padding: ${pv_btn}px ${ph_seg}px;
}
QPushButton[variant="segment"]#SegFirst {
    border-top-left-radius: ${r_ctl}px; border-bottom-left-radius: ${r_ctl}px;
}
QPushButton[variant="segment"]#SegLast {
    border-top-right-radius: ${r_ctl}px; border-bottom-right-radius: ${r_ctl}px;
}
QPushButton[variant="segment"]:checked {
    background-color: $accent_soft; border-color: $accent_ink; color: $text_hi; font-weight: 600;
}

QPushButton[variant="disclose"] {
    background-color: $danger_soft;
    border: 1px solid $danger_border;
    color: $danger;
    text-align: left;
    padding: 10px 14px;
    font-weight: 600;
}
QPushButton[variant="disclose"]:hover { border-color: $danger; }

/* ─── Badges ─────────────────────────────────────────────────────────── */
QLabel[badge="confirmed"] {
    color: $verified;
    background-color: $verified_soft;
    border: 1px solid $verified_border;
    border-radius: ${r_badge}px;
    padding: 2px 9px;
    font-size: ${fs_micro}px;
    font-weight: 600;
    letter-spacing: 0.5px;
}
QLabel[badge="unconfirmed"] {
    color: $unconfirmed;
    background-color: $unconfirmed_soft;
    border: 1px solid $unconfirmed_border;
    border-radius: ${r_badge}px;
    padding: 2px 9px;
    font-size: ${fs_micro}px;
    font-weight: 600;
    letter-spacing: 0.5px;
}
QLabel[badge="experimental"] {
    color: $experimental;
    background-color: $experimental_soft;
    border: 1px solid $experimental_border;
    border-radius: ${r_badge}px;
    padding: 2px 9px;
    font-size: ${fs_micro}px;
    font-weight: 600;
    letter-spacing: 0.5px;
}
QLabel[badge="unknown"] {
    color: $text_lo;
    background-color: $bg_hover;
    border: 1px solid $border;
    border-radius: ${r_badge}px;
    padding: 2px 9px;
    font-size: ${fs_micro}px;
    font-weight: 600;
    letter-spacing: 0.5px;
}

/* ─── Inputs ─────────────────────────────────────────────────────────── */
QLineEdit, QSpinBox, QComboBox, QPlainTextEdit, QTextEdit {
    background-color: $bg_inset;
    color: $text_hi;
    border: ${ow}px solid $outline;
    border-radius: ${r_ctl}px;
    padding: ${pv_in}px ${ph_in}px;
    min-height: ${h_ctl}px;
    selection-background-color: $accent;
    selection-color: $on_accent;
}
QLineEdit:focus, QSpinBox:focus, QComboBox:focus, QPlainTextEdit:focus {
    border-color: $accent_ink;
}
QLineEdit:disabled, QSpinBox:disabled, QComboBox:disabled {
    background-color: $bg_base; color: $text_lo; border-color: $border;
}
QSpinBox { padding: ${pv_spin}px ${ph_in}px; }
QLineEdit[role="mono"], QPlainTextEdit[role="mono"] { font-family: $font_mono; }

/* Qt's stock spinbox arrows are the single most dated thing on screen. Remove them and
   rely on typing, arrow keys and the wheel. */
QSpinBox::up-button, QSpinBox::down-button { width: 0px; border: none; }

QComboBox::drop-down { border: none; width: 22px; }
QComboBox::down-arrow { image: none; }
QComboBox QAbstractItemView {
    background-color: $bg_raised;
    border: 1px solid $border_strong;
    border-radius: ${r_ctl}px;
    selection-background-color: $accent_soft;
    selection-color: $text_hi;
    padding: 4px;
}

QCheckBox { spacing: 8px; background: transparent; }
QCheckBox::indicator {
    width: 15px; height: 15px;
    border: 1px solid $border_strong;
    border-radius: 4px;
    background-color: $bg_inset;
}
QCheckBox::indicator:hover   { border-color: $accent_ink; }
QCheckBox::indicator:checked { background-color: $accent_ink; border-color: $accent_ink; }
QCheckBox#DangerAck::indicator:checked { background-color: $danger; border-color: $danger; }

/* Taller than the 20px handle; at the default height Qt clips the top of the circle. */
QSlider:horizontal { min-height: 24px; }
QSlider::groove:horizontal {
    height: 4px; background: $bg_hover; border-radius: 2px;
}
QSlider::sub-page:horizontal { background: $accent_ink; border-radius: 2px; }
QSlider::handle:horizontal {
    width: 16px; margin: -8px 0;
    background: $bg_raised; border: 2px solid $accent_ink; border-radius: 10px;
}
QSlider::handle:horizontal:hover { background: $accent_soft; }
QSlider::sub-page:horizontal:disabled { background: $border_strong; }
QSlider::handle:horizontal:disabled { background: $bg_base; border-color: $border_strong; }

/* ─── Log panel ──────────────────────────────────────────────────────── */
QFrame#LogPanel {
    background-color: $bg_raised;
    border: none;
    border-left: 1px solid $border;
}
QPlainTextEdit#LogView {
    background-color: $bg_inset;
    border: 1px solid $border;
    border-radius: ${r_ctl}px;
    font-family: $font_mono;
    font-size: ${fs_small}px;
    padding: 8px;
}
QFrame#InspectorBlock {
    background-color: $bg_inset;
    border: 1px solid $border;
    border-radius: ${r_ctl}px;
}

/* ─── Tables ─────────────────────────────────────────────────────────── */
QTableView {
    background-color: $bg_inset;
    alternate-background-color: $bg_base;
    gridline-color: $border;
    border: 1px solid $border;
    border-radius: ${r_ctl}px;
    selection-background-color: $accent_soft;
    selection-color: $text_hi;
}
QHeaderView::section {
    background-color: $bg_raised;
    color: $text_mid;
    border: none;
    border-bottom: 1px solid $border;
    padding: 7px 10px;
    font-size: ${fs_micro}px;
    font-weight: 600;
}
QTableView::item { padding: 5px 8px; }
QTableCornerButton::section { background-color: $bg_raised; border: none; }

/* ─── Scrollbars ─────────────────────────────────────────────────────── */
QScrollBar:vertical {
    background: transparent; width: 10px; margin: 2px;
}
QScrollBar::handle:vertical {
    background: $border_strong; border-radius: 5px; min-height: 28px;
}
QScrollBar::handle:vertical:hover { background: $text_lo; }
QScrollBar:horizontal {
    background: transparent; height: 10px; margin: 2px;
}
QScrollBar::handle:horizontal {
    background: $border_strong; border-radius: 5px; min-width: 28px;
}
QScrollBar::add-line, QScrollBar::sub-line { height: 0px; width: 0px; border: none; }
QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }

QScrollArea { border: none; background: transparent; }
QScrollArea > QWidget > QWidget { background: transparent; }

/* ─── Chrome ─────────────────────────────────────────────────────────── */
QToolTip {
    background-color: $bg_raised;
    color: $text_hi;
    border: ${ow}px solid $outline;
    border-radius: ${r_ctl}px;
    padding: ${pv_in}px ${ph_in}px;
}
QMenuBar { background-color: $bg_raised; border-bottom: 1px solid $border; }
QMenuBar::item { padding: 5px 11px; background: transparent; }
QMenuBar::item:selected { background-color: $bg_hover; border-radius: 4px; }
QMenu {
    background-color: $bg_raised;
    border: 1px solid $border_strong;
    border-radius: ${r_ctl}px;
    padding: 5px;
}
QMenu::item { padding: 6px 22px 6px 14px; border-radius: 4px; min-height: 20px; }
QMenu::item:selected { background-color: $accent_soft; }
QMenu::separator { height: 1px; background: $border; margin: 5px 8px; }

QSplitter::handle { background-color: $border; }
QSplitter::handle:horizontal { width: 1px; }
QProgressBar {
    background-color: $bg_inset; border: none; border-radius: 2px;
    max-height: 3px; min-height: 3px; text-align: center; color: transparent;
}
QProgressBar::chunk { background-color: $accent_ink; border-radius: 2px; }
""")


def _quote_family(family: str) -> str:
    """Quote a family name for QSS if it contains anything but word characters."""
    return f'"{family}"' if not family.replace("-", "").isalnum() else family


def _first_available(candidates: tuple[str, ...], generic: str) -> str:
    """Build a QSS font-family list containing only families Qt actually has.

    Naming a family Qt does not know is not merely useless — it makes Qt walk its entire
    alias table on every lookup, and on macOS several system faces ("SF Pro Text",
    "SF Mono") are present on disk but absent from Qt's database.
    """
    try:
        available = set(QFontDatabase.families())
    except Exception:  # noqa: BLE001 - no QApplication yet; fall back to the generic
        return generic
    present = [_quote_family(name) for name in candidates if name in available]
    return ", ".join([*present, generic])


def resolve_fonts() -> tuple[str, str]:
    """Return ``(ui_family_list, mono_family_list)`` for the current platform.

    Must be called after a ``QApplication`` exists. The result is cached because the font
    database does not change during a run.
    """
    global _RESOLVED_FONTS
    if _RESOLVED_FONTS is None:
        app = QGuiApplication.instance()
        default_ui = app.font().family() if isinstance(app, QGuiApplication) else ""
        # The platform's default family is only worth naming if Qt's database actually
        # knows it. On some platforms app.font().family() returns a placeholder
        # ("Sans Serif", ".AppleSystemUIFont") that is not a real database entry, and
        # naming it costs an alias-table walk for no benefit.
        # Order matters: the named preference first, then the platform's own UI font, then
        # the generic fallbacks. Putting the platform default ahead of "Helvetica Neue"
        # is what makes the app look native on macOS, where the system face is exposed as
        # ".AppleSystemUIFont" rather than "SF Pro Text".
        head, *rest = UI_FONT_CANDIDATES
        ui_candidates = (head, default_ui, *rest) if default_ui else UI_FONT_CANDIDATES
        _RESOLVED_FONTS = (
            _first_available(ui_candidates, "sans-serif"),
            _first_available(MONO_FONT_CANDIDATES, "monospace"),
        )
    return _RESOLVED_FONTS


_RESOLVED_FONTS: tuple[str, str] | None = None


def mono_family() -> str:
    """The first available monospace family name, for code that sets a ``QFont`` directly.

    Cached: this is called once per MonoValue, and rebuilding the whole font-database set
    each time is needless work on every section construction and every theme switch.
    """
    global _MONO_FAMILY
    if _MONO_FAMILY is None:
        try:
            available = set(QFontDatabase.families())
        except Exception:  # noqa: BLE001
            return "monospace"
        _MONO_FAMILY = next((n for n in MONO_FONT_CANDIDATES if n in available), "monospace")
    return _MONO_FAMILY


_MONO_FAMILY: str | None = None


def build_qss(palette: Palette) -> str:
    """Render the stylesheet template for a palette."""
    font_ui, font_mono = resolve_fonts()
    return _QSS.substitute(
        bg_base=palette.bg_base,
        bg_raised=palette.bg_raised,
        bg_inset=palette.bg_inset,
        bg_hover=palette.bg_hover,
        border=palette.border,
        border_strong=palette.border_strong,
        text_hi=palette.text_hi,
        text_mid=palette.text_mid,
        text_lo=palette.text_lo,
        accent=palette.accent,
        accent_hover=palette.accent_hover,
        accent_soft=palette.accent_soft,
        verified=palette.verified,
        verified_soft=palette.verified_soft,
        verified_border=palette.verified_border,
        unconfirmed=palette.unconfirmed,
        unconfirmed_soft=palette.unconfirmed_soft,
        unconfirmed_border=palette.unconfirmed_border,
        experimental=palette.experimental,
        experimental_soft=palette.experimental_soft,
        experimental_border=palette.experimental_border,
        experimental_header=palette.experimental_header,
        danger=palette.danger,
        danger_soft=palette.danger_soft,
        danger_border=palette.danger_border,
        on_accent=palette.on_accent,
        outline=palette.outline,
        accent_ink=palette.accent_ink,
        primary_edge=palette.primary_edge,
        primary_edge_hover=palette.primary_edge_hover,
        # A thicker border adds to the box, so the padding gives back what the border takes: controls keep
        # their size in every theme.
        ow=palette.outline_width,
        pv_btn=7 - palette.outline_width,
        ph_btn=15 - palette.outline_width,
        ph_seg=17 - palette.outline_width,
        pv_in=7 - palette.outline_width,
        ph_in=11 - palette.outline_width,
        pv_spin=6 - palette.outline_width,
        font_ui=font_ui,
        font_mono=font_mono,
        fs_body=FS_BODY,
        fs_small=FS_SMALL,
        fs_micro=FS_MICRO,
        r_ctl=R_CTL,
        r_panel=R_PANEL,
        r_badge=R_BADGE,
        r_chip=R_CHIP,
        r_device_chip=R_DEVICE_CHIP,
        h_ctl=H_CONTROL,
        h_nav=H_NAV_ROW,
        h_jog=H_JOG,
    )


def build_qpalette(palette: Palette) -> QPalette:
    """Build the matching ``QPalette``.

    QSS does not reach the text cursor colour, the selection colour inside
    ``QPlainTextEdit``, or the tooltip base in every code path, so both must be set.
    """
    qp = QPalette()
    base = QColor(palette.bg_inset)
    text = QColor(palette.text_hi)
    qp.setColor(QPalette.ColorRole.Window, QColor(palette.bg_base))
    qp.setColor(QPalette.ColorRole.WindowText, text)
    qp.setColor(QPalette.ColorRole.Base, base)
    qp.setColor(QPalette.ColorRole.AlternateBase, QColor(palette.bg_raised))
    qp.setColor(QPalette.ColorRole.Text, text)
    qp.setColor(QPalette.ColorRole.Button, QColor(palette.bg_raised))
    qp.setColor(QPalette.ColorRole.ButtonText, text)
    qp.setColor(QPalette.ColorRole.Highlight, QColor(palette.accent))
    qp.setColor(QPalette.ColorRole.HighlightedText, QColor(palette.on_accent))
    qp.setColor(QPalette.ColorRole.ToolTipBase, QColor(palette.bg_raised))
    qp.setColor(QPalette.ColorRole.ToolTipText, text)
    qp.setColor(QPalette.ColorRole.PlaceholderText, QColor(palette.text_lo))
    qp.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.Text, QColor(palette.text_lo))
    qp.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.ButtonText, QColor(palette.text_lo))
    qp.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.WindowText, QColor(palette.text_lo))
    return qp


def system_prefers_dark() -> bool:
    """Whether the system is currently in dark mode.

    ``QStyleHints.colorScheme()`` exists from Qt 6.5; the palette-lightness check is the
    fallback for anything older.
    """
    hints = QGuiApplication.styleHints()
    scheme = getattr(hints, "colorScheme", None)
    if callable(scheme):
        try:
            return bool(scheme() == Qt.ColorScheme.Dark)
        except (AttributeError, TypeError):  # pragma: no cover - binding-version dependent
            pass
    app = QGuiApplication.instance()
    if not isinstance(app, QGuiApplication):  # pragma: no cover - only without a QApplication
        return True
    return bool(app.palette().window().color().lightness() < 128)


def resolve_palette(mode: ThemeMode) -> Palette:
    """Turn a user preference into a concrete palette."""
    if mode is ThemeMode.LIGHT:
        return LIGHT
    if mode is ThemeMode.PAPER:
        return PAPER
    if mode is ThemeMode.DARK:
        return DARK
    return DARK if system_prefers_dark() else LIGHT


def apply_theme(app: QApplication, palette: Palette) -> None:
    """Apply a palette application-wide."""
    app.setStyleSheet(build_qss(palette))
    app.setPalette(build_qpalette(palette))


def set_prop(widget: QWidget, name: str, value: object) -> None:
    """Set a dynamic property and force a restyle, including descendants.

    Qt does **not** re-evaluate stylesheet rules when a dynamic property changes after the
    widget has been polished. Forgetting the unpolish/polish dance is the single most
    common reason a property-driven design silently fails, so every property change in this
    app goes through here.

    Descendants are repolished too, and that is not optional: rules of the form
    ``QFrame#Panel[muted="true"] QLabel`` are matched against the *child*, so repolishing
    only the widget whose property changed leaves every such rule stale. That is exactly
    how the calibration step dimming came to render correctly on first paint and then never
    update again.
    """
    widget.setProperty(name, value)
    style = widget.style()
    style.unpolish(widget)
    style.polish(widget)
    for child in widget.findChildren(QWidget):
        style.unpolish(child)
        style.polish(child)
    widget.update()
