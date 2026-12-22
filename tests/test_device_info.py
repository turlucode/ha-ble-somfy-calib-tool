"""Device-info parsing tests, including the EUI64 → BLE MAC derivation."""

from __future__ import annotations

import pytest

from somfy_calib.protocol import device_info as di
from somfy_calib.protocol.uuids import (
    CHAR_BATTERY_LEVEL,
    CHAR_DEVICE_NAME,
    CHAR_FIRMWARE_VERSION,
    CHAR_MANUFACTURER,
    CHAR_ZIGBEE_CHANNEL,
    CHAR_ZIGBEE_EUI64,
    CHAR_ZIGBEE_PAN_ID,
)

#: The reference's worked example, README line 517: EUI64 4CC206FF:FEAABBCC.
#: Stored little-endian on the wire, so the display order is the reverse.
EUI64_LE = bytes((0xCC, 0xBB, 0xAA, 0xFE, 0xFF, 0x06, 0xC2, 0x4C))


def test_parse_eui64_matches_reference_display_order() -> None:
    """Reference lines 1116-1125: bytes 7..0, with a separator after index 4."""
    assert di.parse_eui64(EUI64_LE) == "4CC206FF:FEAABBCC"


def test_derive_ble_mac_drops_the_fffe_padding() -> None:
    """Reference lines 1127-1132 formats buffer indices 7,6,5,2,1,0."""
    assert di.derive_ble_mac(EUI64_LE) == "4C:C2:06:AA:BB:CC"


@pytest.mark.parametrize("short", [b"", b"\x01", bytes(7)])
def test_eui64_helpers_need_eight_bytes(short: bytes) -> None:
    assert di.parse_eui64(short) is None
    assert di.derive_ble_mac(short) is None


def test_parse_pan_id_is_little_endian() -> None:
    """Reference line 1106: tmp[0] | (tmp[1] << 8), printed as 0x%04X."""
    assert di.parse_pan_id(bytes((0x62, 0x1A))) == "0x1A62"


def test_parse_pan_id_needs_two_bytes() -> None:
    assert di.parse_pan_id(b"\x62") is None


@pytest.mark.parametrize(
    ("data", "expected"),
    [
        (b"Sonesse2 40 Zigbee", "Sonesse2 40 Zigbee"),
        (b"Somfy\x00\x00\x00", "Somfy"),  # NUL-terminated, as the reference assumes
        (b"  padded  ", "padded"),
        (b"", None),
        (b"\x00", None),
    ],
)
def test_parse_ascii(data: bytes, expected: str | None) -> None:
    assert di.parse_ascii(data) == expected


def test_parse_ascii_tolerates_invalid_utf8() -> None:
    assert di.parse_ascii(b"ab\xffcd") is not None


def test_parse_u8_and_u16() -> None:
    assert di.parse_u8(b"\x0b") == 11
    assert di.parse_u8(b"") is None
    assert di.parse_u16_le(bytes((0x34, 0x12))) == 0x1234
    assert di.parse_u16_le(b"\x34") is None


def test_build_device_info_assembles_a_full_sweep() -> None:
    info = di.build_device_info(
        {
            CHAR_DEVICE_NAME: b"Sonesse2 40 Zigbee",
            CHAR_MANUFACTURER: b"Somfy",
            CHAR_BATTERY_LEVEL: b"\x64",
            CHAR_ZIGBEE_CHANNEL: b"\x0b",
            CHAR_ZIGBEE_PAN_ID: bytes((0x62, 0x1A)),
            CHAR_ZIGBEE_EUI64: EUI64_LE,
            CHAR_FIRMWARE_VERSION: b"1.4.2",
        }
    )
    assert info.device_name == "Sonesse2 40 Zigbee"
    assert info.manufacturer == "Somfy"
    assert info.battery_percent == 100
    assert info.zigbee_channel == 11
    assert info.zigbee_pan_id == "0x1A62"
    assert info.zigbee_eui64 == "4CC206FF:FEAABBCC"
    assert info.derived_ble_mac == "4C:C2:06:AA:BB:CC"
    assert info.firmware_release == "1.4.2"


def test_build_device_info_tolerates_a_partial_sweep() -> None:
    """Reads are best-effort: an absent characteristic omits a field, it does not fail."""
    info = di.build_device_info({CHAR_DEVICE_NAME: b"Sonesse2"})
    assert info.device_name == "Sonesse2"
    assert info.battery_percent is None
    assert info.zigbee_eui64 is None


def test_rows_omit_missing_fields_and_keep_reference_order() -> None:
    info = di.build_device_info(
        {CHAR_DEVICE_NAME: b"Sonesse2", CHAR_MANUFACTURER: b"Somfy", CHAR_BATTERY_LEVEL: b"\x5a"}
    )
    labels = [name for name, _ in info.rows()]
    assert labels == ["Device Name", "Manufacturer", "Battery"]
    assert dict(info.rows())["Battery"] == "90%"


def test_battery_state_is_rendered_as_hex() -> None:
    from somfy_calib.protocol.uuids import CHAR_BATTERY_POWER_STATE

    info = di.build_device_info({CHAR_BATTERY_POWER_STATE: b"\x0f"})
    assert dict(info.rows())["Battery State"] == "0x0F"
