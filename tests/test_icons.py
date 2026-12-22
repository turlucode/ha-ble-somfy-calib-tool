"""Regression tests for the code-drawn icon set.

These exist because of a real bug: ``QPixmap.setDevicePixelRatio()`` already makes QPainter
work in logical coordinates, so an additional ``painter.scale()`` drew every glyph at
double size and shipped only its top-left quadrant. Nothing caught it until it was seen on
screen — these tests would have.

They need a QApplication (Qt refuses to build a QPixmap without one) but no display: the
offscreen platform plugin is enough, and is forced below so running the suite never opens
a window.
"""

from __future__ import annotations

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

QtGui = pytest.importorskip("PySide6.QtGui")
QtWidgets = pytest.importorskip("PySide6.QtWidgets")

from somfy_calib.gui import icons  # noqa: E402


@pytest.fixture(scope="module")
def qapp() -> object:
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    yield app


def _coverage(name: str, size: int) -> tuple[float, tuple[int, int, int, int]]:
    """Return the fraction of opaque pixels and the ink bounding box, in logical units."""
    image = icons.icon(name, "#FFFFFF", size).pixmap(size, size).toImage()
    width, height = image.width(), image.height()
    min_x, min_y, max_x, max_y, painted = width, height, -1, -1, 0
    for y in range(height):
        for x in range(width):
            if QtGui.qAlpha(image.pixel(x, y)) > 24:
                painted += 1
                min_x, max_x = min(min_x, x), max(max_x, x)
                min_y, max_y = min(min_y, y), max(max_y, y)
    return painted / (width * height), (min_x, min_y, max_x, max_y)


@pytest.mark.parametrize("name", sorted(icons._PAINTERS))
def test_every_icon_is_visible_centred_and_unclipped(qapp: object, name: str) -> None:
    """The double-scaling bug left ink hard against the top-left corner and off-centre."""
    icons.clear_cache()
    fraction, _ = _coverage(name, 14)  # the smallest size the app uses, where a glyph would vanish first
    assert fraction > 0.015, f"{name} disappears at 14px (coverage {fraction:.3f})"

    size = 32  # large enough that legitimate antialiasing never reaches an edge
    _, (min_x, min_y, max_x, max_y) = _coverage(name, size)
    assert sum((min_x == 0, min_y == 0, max_x == size - 1, max_y == size - 1)) <= 1, f"{name} overflows its canvas"
    assert abs((min_x + max_x) / 2 - size / 2) <= size * 0.12, f"{name} is off-centre horizontally"
    assert abs((min_y + max_y) / 2 - size / 2) <= size * 0.12, f"{name} is off-centre vertically"


def test_unknown_names_yield_an_empty_icon_rather_than_raising(qapp: object) -> None:
    assert icons.icon("no-such-icon", "#FFFFFF", 16).isNull()


def test_icons_are_cached_per_name_colour_and_size(qapp: object) -> None:
    icons.clear_cache()
    assert icons.icon("check", "#FFFFFF", 16) is icons.icon("check", "#FFFFFF", 16)
    assert icons.icon("check", "#FFFFFF", 16) is not icons.icon("check", "#FF0000", 16)
    assert icons.icon("check", "#FFFFFF", 16) is not icons.icon("check", "#FFFFFF", 20)
