"""BLE layer: an abstract transport, the motor client, and the Qt bridge.

:mod:`.client` and :mod:`.transport` are Qt-free and testable against a fake transport.
Only :mod:`.worker` imports PySide6, so importing the client in a test does not pull in Qt.
"""

from __future__ import annotations

from .client import ConnectionState, LogEntry, LogLevel, SomfyClient
from .transport import BleakTransport, BleError, NotConnectedError, Transport

__all__ = [
    "BleError",
    "BleakTransport",
    "ConnectionState",
    "LogEntry",
    "LogLevel",
    "NotConnectedError",
    "SomfyClient",
    "Transport",
]
