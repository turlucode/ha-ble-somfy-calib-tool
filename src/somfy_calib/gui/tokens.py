"""Design tokens for the "Console" direction. See docs/DESIGN.md.

Widgets never hardcode a colour. They set an ``objectName`` or a dynamic property and let
the stylesheet decide. The only exceptions are the four custom-painted widgets, which take
a :class:`Palette` and repaint when the theme changes.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


@dataclass(frozen=True)
class Palette:
    """A complete colour set. Field names are the substitution keys in the QSS template."""

    name: str
    is_dark: bool

    bg_base: str
    bg_raised: str
    bg_inset: str
    bg_hover: str
    border: str
    border_strong: str

    text_hi: str
    text_mid: str
    text_lo: str

    accent: str
    accent_hover: str
    accent_soft: str

    verified: str
    verified_soft: str
    verified_border: str

    # The middle tier: recovered from the TaHoma Pro APK but never seen working on a motor.
    # Deliberately not green — it is not confirmation — and not amber, which would overstate
    # the doubt for a byte sequence that is very likely correct.
    unconfirmed: str
    unconfirmed_soft: str
    unconfirmed_border: str

    experimental: str
    experimental_soft: str
    experimental_border: str
    experimental_header: str

    danger: str
    danger_soft: str
    danger_border: str

    on_accent: str

    # What differs between themes beyond colour. The blue themes keep a 1px hairline outline on
    # controls and have no separate "accent as ink" or blind colours, so they read as before.
    outline: str
    """Border colour of things you press: buttons, inputs, jog buttons."""
    outline_width: int
    """Border width of those, in px. The stylesheet pads the controls so their size does not change."""
    accent_ink: str
    """The accent where it is a thin line, a checked box or text, which needs more contrast than a fill."""
    primary_edge: str
    primary_edge_hover: str
    blind_head: str
    blind_rail: str


DARK = Palette(
    name="dark",
    is_dark=True,
    bg_base="#0E1116",
    bg_raised="#161B22",
    bg_inset="#0A0D12",
    bg_hover="#1D242E",
    border="#252C37",
    border_strong="#39424F",
    text_hi="#E6EDF3",
    text_mid="#9DA7B3",
    text_lo="#7F8B98",
    accent="#2F6FE4",
    accent_hover="#2A62CC",
    accent_soft="rgba(59, 130, 246, 0.16)",
    verified="#2DD4A7",
    verified_soft="rgba(45, 212, 167, 0.13)",
    verified_border="rgba(45, 212, 167, 0.38)",
    unconfirmed="#7AA7D9",
    unconfirmed_soft="rgba(122, 167, 217, 0.13)",
    unconfirmed_border="rgba(122, 167, 217, 0.38)",
    experimental="#E0A93B",
    experimental_soft="rgba(224, 169, 59, 0.13)",
    experimental_border="rgba(224, 169, 59, 0.40)",
    experimental_header="#1D1809",
    danger="#F0563E",
    danger_soft="#1C1312",
    danger_border="rgba(240, 86, 62, 0.45)",
    on_accent="#FFFFFF",
    outline="#39424F",
    outline_width=1,
    accent_ink="#3B82F6",
    primary_edge="#2F6FE4",
    primary_edge_hover="#2A62CC",
    blind_head="#9DA7B3",
    blind_rail="#9DA7B3",
)

# Light-mode amber deliberately stays dark and slightly muddy: #9A6B00 clears 4.5:1 on
# white, while a brighter, prettier #F0A800 does not.
LIGHT = Palette(
    name="light",
    is_dark=False,
    bg_base="#F4F6F9",
    bg_raised="#FFFFFF",
    bg_inset="#EEF1F5",
    bg_hover="#E7ECF2",
    border="#DDE3EA",
    border_strong="#BFC8D2",
    text_hi="#131920",
    text_mid="#525C68",
    text_lo="#626D7A",
    accent="#1F6FEB",
    accent_hover="#1A5FD0",
    accent_soft="rgba(31, 111, 235, 0.11)",
    verified="#0F7A5C",
    verified_soft="rgba(15, 122, 92, 0.11)",
    verified_border="rgba(15, 122, 92, 0.34)",
    unconfirmed="#3A6EA5",
    unconfirmed_soft="rgba(58, 110, 165, 0.11)",
    unconfirmed_border="rgba(58, 110, 165, 0.34)",
    experimental="#9A6B00",
    experimental_soft="rgba(154, 107, 0, 0.11)",
    experimental_border="rgba(154, 107, 0, 0.34)",
    experimental_header="#FFFBF0",
    danger="#C4341C",
    danger_soft="#FEF7F5",
    danger_border="rgba(196, 52, 28, 0.36)",
    on_accent="#FFFFFF",
    outline="#BFC8D2",
    outline_width=1,
    accent_ink="#1F6FEB",
    primary_edge="#1F6FEB",
    primary_edge_hover="#1A5FD0",
    blind_head="#525C68",
    blind_rail="#525C68",
)

# The light look of the printed guide: warm paper, ink outlines, one orange. Text on the orange is ink,
# because white on #F26B1D is only 3.05:1; where the orange is a line or text on paper it is the darker
# #B8480B. Orange is solid only on the primary button and the active step dot.
PAPER = Palette(
    name="paper",
    is_dark=False,
    bg_base="#FAF6EC",
    bg_raised="#FFFFFF",
    bg_inset="#F1EBDC",
    bg_hover="#EFE7D6",
    border="#DDD6C4",
    border_strong="#8F8878",
    text_hi="#1B1B1B",
    text_mid="#5A5548",
    text_lo="#6B6558",
    accent="#F26B1D",
    accent_hover="#FF8A3D",
    accent_soft="rgba(242, 107, 29, 0.14)",
    verified="#0F7A5C",
    verified_soft="rgba(15, 122, 92, 0.10)",
    verified_border="rgba(15, 122, 92, 0.40)",
    unconfirmed="#3A6EA5",
    unconfirmed_soft="rgba(58, 110, 165, 0.11)",
    unconfirmed_border="rgba(58, 110, 165, 0.34)",
    experimental="#8A5A00",
    experimental_soft="rgba(138, 90, 0, 0.11)",
    experimental_border="rgba(138, 90, 0, 0.34)",
    experimental_header="#FFFBF0",
    danger="#C23A22",
    danger_soft="#FEF7F5",
    danger_border="rgba(194, 58, 34, 0.75)",
    on_accent="#1B1B1B",
    outline="#1B1B1B",
    outline_width=2,
    accent_ink="#B8480B",
    primary_edge="#1B1B1B",
    primary_edge_hover="#1B1B1B",
    blind_head="#1B1B1B",
    blind_rail="#F26B1D",
)


class ThemeMode(str, Enum):
    """User-selectable theme preference, persisted in QSettings."""

    SYSTEM = "system"
    LIGHT = "light"
    DARK = "dark"
    PAPER = "paper"


# ─── Spacing, radii, sizing ──────────────────────────────────────────────────

S4, S8, S12, S16, S24, S32 = 4, 8, 12, 16, 24, 32

R_CTL = 6
R_PANEL = 10

# Qt does NOT clamp border-radius to half the box: a radius larger than the element
# degrades to *square* corners rather than a pill. So these are real half-heights, not a
# large sentinel value.
# Heights below are the *rendered* heights, measured in the assembled window — not the
# QSS `min-height`, which is only the content box and excludes padding and border.
R_BADGE = 9  # confidence badges render at 18px
R_CHIP = 14  # filter chips render at 28px
R_DEVICE_CHIP = 11  # the header device chip renders at 23px

H_HEADER = 56
H_CONTROL = 30
H_NAV_ROW = 34
H_JOG = 64

W_NAV_RAIL = 216
W_LOG_PANEL = 372
W_CONTENT_MAX = 720

# ─── Typography ──────────────────────────────────────────────────────────────

# Font families are resolved at runtime against Qt's font database rather than hardcoded
# — see :func:`somfy_calib.gui.style.resolve_fonts`. Two macOS-specific traps motivate
# that:
#
# 1. QSS needs family names containing spaces to be **quoted**. An unquoted one makes Qt
#    reject the entire stylesheet ("Could not parse application stylesheet"), and because
#    parsing is lazy that only surfaces when the first widget is polished — long after the
#    call that caused it.
# 2. "SF Pro Text" and "SF Mono" ship with macOS but are not exposed to Qt's font database
#    on every system. Naming a missing family makes Qt walk its whole alias table on every
#    startup, which it reports as a cost.
#
# These are the candidate lists; the first family actually present wins, with the
# platform's own default UI font as the final fallback.
UI_FONT_CANDIDATES = ("SF Pro Text", "Helvetica Neue", "Segoe UI")
MONO_FONT_CANDIDATES = ("SF Mono", "Menlo", "Monaco", "Consolas", "DejaVu Sans Mono")

#: Fallbacks used before a QApplication exists (e.g. in tests importing tokens alone).
FONT_UI = "sans-serif"
FONT_MONO = "monospace"

FS_MICRO = 11
FS_SMALL = 12
FS_META = 12
FS_BODY = 13
FS_SECTION = 15
FS_TITLE = 20
FS_READOUT = 28
