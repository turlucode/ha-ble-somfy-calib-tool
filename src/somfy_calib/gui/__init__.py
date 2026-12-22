"""PySide6 user interface.

Imports the protocol and BLE layers; nothing in those layers imports this one, so the
protocol code stays testable without Qt installed at import time.
"""

from __future__ import annotations

__all__ = ["MainWindow"]


def __getattr__(name: str) -> object:
    # Lazy so that ``import somfy_calib.gui`` does not construct Qt classes as a side
    # effect of package import.
    if name == "MainWindow":
        from .main_window import MainWindow

        return MainWindow
    raise AttributeError(name)
