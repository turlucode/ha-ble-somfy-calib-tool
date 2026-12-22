"""Parsing of the device-information sweep.

Pure decoding of the raw byte values the info sweep reads. The reads themselves live in
:mod:`somfy_calib.ble.client`; everything here is testable with byte literals.

Reference: ``cmdInfo``, ``somfy-ble-cli.ino`` lines 1019-1154.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .commands import format_hex


def parse_ascii(data: bytes) -> str | None:
    """Decode a GATT string characteristic, tolerating trailing NULs and bad bytes.

    Returns ``None`` for empty or all-NUL data so callers can omit the row entirely, which
    is what the reference does (it only prints a field when the read returned bytes).
    """
    if not data:
        return None
    text = data.split(b"\x00", 1)[0].decode("utf-8", errors="replace").strip()
    return text or None


def parse_u8(data: bytes) -> int | None:
    """First byte, or ``None`` if nothing was read."""
    return data[0] if data else None


def parse_u16_le(data: bytes) -> int | None:
    """Little-endian u16. Reference reads PAN ID as ``tmp[0] | (tmp[1] << 8)`` (line 1106)."""
    if len(data) < 2:
        return None
    return data[0] | (data[1] << 8)


def parse_pan_id(data: bytes) -> str | None:
    """PAN ID formatted the way the reference prints it: ``0x1A62``."""
    value = parse_u16_le(data)
    return None if value is None else f"0x{value:04X}"


def parse_eui64(data: bytes) -> str | None:
    """Format an 8-byte little-endian EUI64 in human (big-endian) order.

    Reference lines 1116-1125 print bytes 7 down to 0, inserting a separator after index 4
    to visually delimit the ``FFFE`` padding::

        4CC206FF:FEAABBCC
    """
    if len(data) < 8:
        return None
    high = "".join(f"{data[i]:02X}" for i in range(7, 4, -1))
    mid = f"{data[4]:02X}"
    low = "".join(f"{data[i]:02X}" for i in range(3, -1, -1))
    return f"{high}{mid}:{low}"


def derive_ble_mac(data: bytes) -> str | None:
    """Derive the motor's BLE MAC from its EUI64 by dropping the ``FFFE`` padding.

    Reference lines 1127-1132 formats buffer indices ``7,6,5,2,1,0``::

        EUI64  4C C2 06 FF FE AA BB CC   (display order)
        MAC    4C:C2:06:AA:BB:CC

    On macOS this value **cannot be used to connect** — CoreBluetooth never exposes peer
    MAC addresses. It is shown only for cross-referencing with zigbee2mqtt or ZHA, and the
    UI labels it as such.
    """
    if len(data) < 8:
        return None
    order = (7, 6, 5, 2, 1, 0)
    return ":".join(f"{data[i]:02X}" for i in order)


@dataclass
class DeviceInfo:
    """Everything the info sweep managed to read.

    Every field is optional: the reference treats each read as best-effort and simply
    omits rows it could not obtain, rather than failing the whole sweep.
    """

    device_name: str | None = None
    hardware_revision: str | None = None
    software_revision: str | None = None
    manufacturer: str | None = None
    pnp_id: str | None = None
    battery_percent: int | None = None
    battery_state: int | None = None
    firmware_release: str | None = None
    zigbee_channel: int | None = None
    zigbee_pan_id: str | None = None
    zigbee_eui64: str | None = None
    zigbee_role: int | None = None
    derived_ble_mac: str | None = None
    install_code: str | None = None
    errors: list[str] = field(default_factory=list)

    def rows(self) -> list[tuple[str, str]]:
        """Ordered ``(label, value)`` pairs for display, omitting anything unread.

        Order follows the reference's ``cmdInfo`` output so the two tools can be compared
        side by side.
        """
        candidates: list[tuple[str, str | None]] = [
            ("Device Name", self.device_name),
            ("Manufacturer", self.manufacturer),
            ("HW Revision", self.hardware_revision),
            ("SW Revision", self.software_revision),
            ("FW Release", self.firmware_release),
            ("PnP ID", self.pnp_id),
            ("Battery", None if self.battery_percent is None else f"{self.battery_percent}%"),
            ("Battery State", None if self.battery_state is None else f"0x{self.battery_state:02X}"),
            ("Zigbee Channel", None if self.zigbee_channel is None else str(self.zigbee_channel)),
            ("Zigbee PAN ID", self.zigbee_pan_id),
            ("Zigbee Role", None if self.zigbee_role is None else f"0x{self.zigbee_role:02X}"),
            ("Zigbee EUI64", self.zigbee_eui64),
            ("BLE MAC (derived)", self.derived_ble_mac),
            ("Install Code", self.install_code),
        ]
        return [(label, value) for label, value in candidates if value is not None]


def build_device_info(raw: dict[str, bytes]) -> DeviceInfo:
    """Assemble a :class:`DeviceInfo` from a UUID-keyed map of raw read results.

    Missing keys simply produce missing fields. This keeps the parsing testable without
    any BLE stack: the caller hands over whatever it managed to read.
    """
    from .uuids import (
        CHAR_BATTERY_LEVEL,
        CHAR_BATTERY_POWER_STATE,
        CHAR_DEVICE_NAME,
        CHAR_FIRMWARE_VERSION,
        CHAR_HW_REVISION,
        CHAR_MANUFACTURER,
        CHAR_PNP_ID,
        CHAR_SW_REVISION,
        CHAR_ZIGBEE_CHANNEL,
        CHAR_ZIGBEE_EUI64,
        CHAR_ZIGBEE_INSTALL_CODE,
        CHAR_ZIGBEE_PAN_ID,
        CHAR_ZIGBEE_ROLE,
    )

    def get(uuid: str) -> bytes:
        return raw.get(uuid, b"")

    eui64_raw = get(CHAR_ZIGBEE_EUI64)
    install_code = get(CHAR_ZIGBEE_INSTALL_CODE)
    pnp = get(CHAR_PNP_ID)

    return DeviceInfo(
        device_name=parse_ascii(get(CHAR_DEVICE_NAME)),
        hardware_revision=parse_ascii(get(CHAR_HW_REVISION)),
        software_revision=parse_ascii(get(CHAR_SW_REVISION)),
        manufacturer=parse_ascii(get(CHAR_MANUFACTURER)),
        pnp_id=format_hex(pnp) if pnp else None,
        battery_percent=parse_u8(get(CHAR_BATTERY_LEVEL)),
        battery_state=parse_u8(get(CHAR_BATTERY_POWER_STATE)),
        firmware_release=parse_ascii(get(CHAR_FIRMWARE_VERSION)),
        zigbee_channel=parse_u8(get(CHAR_ZIGBEE_CHANNEL)),
        zigbee_pan_id=parse_pan_id(get(CHAR_ZIGBEE_PAN_ID)),
        zigbee_role=parse_u8(get(CHAR_ZIGBEE_ROLE)),
        zigbee_eui64=parse_eui64(eui64_raw),
        derived_ble_mac=derive_ble_mac(eui64_raw),
        install_code=format_hex(install_code) if install_code else None,
    )
