"""Application entry point: ``somfy-calib``."""

from __future__ import annotations

import logging
import signal
import sys

from PySide6.QtCore import QTimer
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QApplication

from . import __version__
from .ble.worker import BleWorker
from .gui.main_window import MainWindow
from .gui.settings import Settings
from .gui.style import apply_theme, resolve_palette
from .gui.tokens import ThemeMode


def _configure_logging(verbose: bool) -> None:
    logging.basicConfig(
        level=logging.DEBUG if verbose else logging.INFO,
        format="%(asctime)s %(levelname)-7s %(name)s  %(message)s",
    )
    # Bleak is chatty at DEBUG and its output duplicates the app's own log panel.
    logging.getLogger("bleak").setLevel(logging.WARNING)


def main(argv: list[str] | None = None) -> int:
    """Launch the GUI. Returns the Qt exit code."""
    args = sys.argv if argv is None else [sys.argv[0], *argv]
    _configure_logging("-v" in args or "--verbose" in args)

    app = QApplication(args)
    app.setApplicationName("Somfy Sonesse2 Calibration Tool")
    app.setOrganizationName("tasoglou")
    # Linux adds this name to any window title that does not already end with it.
    app.setApplicationDisplayName(f"Somfy Sonesse2 Calibration Tool {__version__}")

    # Fusion honours QSS fully; the macOS native style ignores large parts of it —
    # notably button backgrounds. See docs/DESIGN.md.
    app.setStyle("Fusion")

    settings = Settings()
    palette = resolve_palette(settings.theme)
    apply_theme(app, palette)

    worker = BleWorker()
    worker.start()

    window = MainWindow(worker, settings, palette)
    window.show()

    # Follow the system appearance while the preference is "match system".
    hints = QGuiApplication.styleHints()
    changed = getattr(hints, "colorSchemeChanged", None)
    if changed is not None:
        changed.connect(
            lambda _scheme: (
                window.apply_palette(resolve_palette(settings.theme)) if settings.theme is ThemeMode.SYSTEM else None
            )
        )

    # Let Ctrl-C in a terminal actually quit. The handler alone is not enough: Python only
    # runs signal handlers between bytecodes, and while blocked in app.exec() the
    # interpreter is never scheduled. The idle timer gives it a chance to run.
    signal.signal(signal.SIGINT, lambda *_: app.quit())
    interrupt_timer = QTimer()
    interrupt_timer.timeout.connect(lambda: None)
    interrupt_timer.start(200)

    try:
        return int(app.exec())
    finally:
        worker.shutdown()


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
