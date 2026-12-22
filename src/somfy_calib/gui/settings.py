"""Preference persistence via QSettings.

The PIN is persisted so it survives restarts, but it is **never** defaulted in source and
the field starts empty on a fresh install. It lands in the app's settings file in
plain text; docs/TECHNICAL.md says so rather than dressing it up. A motor-label PIN is a
low-value secret and Keychain integration would be disproportionate — but the user should
know, and "Forget PIN" clears it.
"""

from __future__ import annotations

from PySide6.QtCore import QByteArray, QSettings

from .tokens import ThemeMode

ORGANISATION = "tasoglou"
APPLICATION = "somfy-calib"

_KEY_PIN = "motor/pin"
_KEY_DEVICE_ADDRESS = "device/address"
_KEY_DEVICE_NAME = "device/name"
_KEY_SOMFY_ONLY = "scan/somfy_only"
_KEY_SCAN_SECONDS = "scan/duration"
_KEY_STEP = "movement/step"
_KEY_THEME = "ui/theme"
_KEY_GEOMETRY = "ui/geometry"
_KEY_SPLITTER = "ui/splitter"
_KEY_SECTION = "ui/section"


class Settings:
    """Typed wrapper over :class:`QSettings`.

    ``QSettings.value`` is untyped and, on macOS, round-trips numbers through the
    preferences plist as strings often enough that the ``type=`` hint alone is not
    dependable. The private coercion helpers below narrow every read and fall back to the
    supplied default rather than raising, so a hand-edited or stale plist degrades to
    defaults instead of preventing the app from starting.
    """

    def __init__(self) -> None:
        self._s = QSettings(ORGANISATION, APPLICATION)

    def _str(self, key: str, default: str = "") -> str:
        value = self._s.value(key, default)
        return value if isinstance(value, str) else default

    def _int(self, key: str, default: int) -> int:
        value = self._s.value(key, default)
        if isinstance(value, bool):  # bool is an int subclass; never what we want here
            return default
        if isinstance(value, int):
            return value
        if isinstance(value, (str, float)):
            try:
                return int(float(value))
            except ValueError:
                return default
        return default

    def _float(self, key: str, default: float) -> float:
        value = self._s.value(key, default)
        if isinstance(value, bool):
            return default
        if isinstance(value, (int, float)):
            return float(value)
        if isinstance(value, str):
            try:
                return float(value)
            except ValueError:
                return default
        return default

    def _bool(self, key: str, default: bool) -> bool:
        value = self._s.value(key, default)
        if isinstance(value, bool):
            return value
        if isinstance(value, str):
            # Qt writes booleans as "true"/"false" into the plist on macOS.
            return value.strip().lower() in ("true", "1", "yes")
        return default

    # ─── Motor ──────────────────────────────────────────────────────────────

    @property
    def pin(self) -> str:
        """The stored PIN, or an empty string. Never has a hardcoded default."""
        return self._str(_KEY_PIN)

    @pin.setter
    def pin(self, value: str) -> None:
        self._s.setValue(_KEY_PIN, value)

    def forget_pin(self) -> None:
        self._s.remove(_KEY_PIN)

    # ─── Device ─────────────────────────────────────────────────────────────

    @property
    def device_address(self) -> str:
        """Last-used device identifier.

        On macOS this is a CoreBluetooth UUID, which is per-host: it is meaningless on
        another Mac, and the app says so when a remembered device fails to reappear.
        """
        return self._str(_KEY_DEVICE_ADDRESS)

    @device_address.setter
    def device_address(self, value: str) -> None:
        self._s.setValue(_KEY_DEVICE_ADDRESS, value)

    @property
    def device_name(self) -> str:
        return self._str(_KEY_DEVICE_NAME)

    @device_name.setter
    def device_name(self, value: str) -> None:
        self._s.setValue(_KEY_DEVICE_NAME, value)

    # ─── Scanning ───────────────────────────────────────────────────────────

    @property
    def somfy_only(self) -> bool:
        """The "Show only likely Somfy motors" filter. On by default, as specified."""
        return self._bool(_KEY_SOMFY_ONLY, True)

    @somfy_only.setter
    def somfy_only(self, value: bool) -> None:
        self._s.setValue(_KEY_SOMFY_ONLY, value)

    @property
    def scan_seconds(self) -> float:
        return self._float(_KEY_SCAN_SECONDS, 6.0)

    @scan_seconds.setter
    def scan_seconds(self, value: float) -> None:
        self._s.setValue(_KEY_SCAN_SECONDS, value)

    # ─── Movement ───────────────────────────────────────────────────────────

    @property
    def step(self) -> int:
        return self._int(_KEY_STEP, 500)

    @step.setter
    def step(self, value: int) -> None:
        self._s.setValue(_KEY_STEP, value)

    # ─── UI ─────────────────────────────────────────────────────────────────

    @property
    def theme(self) -> ThemeMode:
        raw = self._str(_KEY_THEME, ThemeMode.SYSTEM.value)
        try:
            return ThemeMode(raw)
        except ValueError:
            return ThemeMode.SYSTEM

    @theme.setter
    def theme(self, value: ThemeMode) -> None:
        self._s.setValue(_KEY_THEME, value.value)

    @property
    def geometry(self) -> QByteArray | None:
        value = self._s.value(_KEY_GEOMETRY)
        return value if isinstance(value, QByteArray) else None

    @geometry.setter
    def geometry(self, value: QByteArray) -> None:
        self._s.setValue(_KEY_GEOMETRY, value)

    @property
    def splitter_state(self) -> QByteArray | None:
        value = self._s.value(_KEY_SPLITTER)
        return value if isinstance(value, QByteArray) else None

    @splitter_state.setter
    def splitter_state(self, value: QByteArray) -> None:
        self._s.setValue(_KEY_SPLITTER, value)

    @property
    def section(self) -> int:
        return self._int(_KEY_SECTION, 0)

    @section.setter
    def section(self, value: int) -> None:
        self._s.setValue(_KEY_SECTION, value)

    def sync(self) -> None:
        self._s.sync()


__all__ = ["Settings"]
