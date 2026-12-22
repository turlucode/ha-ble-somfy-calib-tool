"""Desktop tool for calibrating Somfy Sonesse2 Zigbee motors over BLE.

The package is split so that everything protocol-related is importable and testable
without a GUI or a Bluetooth radio:

``somfy_calib.protocol``
    Pure functions and constants: UUIDs, payload encoding, CBOR helpers. No I/O.
``somfy_calib.ble``
    Async BLE transport built on Bleak, plus the high-level motor client.
``somfy_calib.gui``
    PySide6 user interface. Imports the layers above; nothing imports it back.
"""

from importlib.metadata import version

# Set in pyproject.toml, so the app and the published package cannot disagree.
__version__ = version("somfy-calib")

__all__ = ["__version__"]
