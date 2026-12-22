"""Protocol encoding tests.

Byte sequences are asserted against the reference implementation
(``somfy-sonesse2-ble-calib-tool-esp``), not against this port's own behaviour. Each test
names the reference function or README line it was derived from, so a future change that
"fixes" a deliberate quirk fails loudly.
"""

from __future__ import annotations

import pytest

from somfy_calib.protocol import commands as cmd
from somfy_calib.protocol.uuids import (
    CHAR_AUTH,
    CHAR_CONFIGURE_RANGE,
    CHAR_DELIVERY_MODE,
    CHAR_FACTORY_RESET,
    CHAR_GOTO_POSITION,
    CHAR_IDENTIFY,
    CHAR_LEAVE_NETWORK,
    CHAR_MOVE_DOWN,
    CHAR_MOVE_UP,
    CHAR_ORIENTATION,
    CHAR_SET_DIRECTION,
    CHAR_SET_LIMIT,
    CHAR_STOP,
    Confidence,
    somfy_uuid,
)

# ─── UUID expansion ──────────────────────────────────────────────────────────


def test_somfy_uuid_expands_prefix() -> None:
    """Reference cmdWriteRaw line 1440: prefix + '-cad9-46c6-a2ea-2ca16d57b4a5'."""
    assert somfy_uuid("0000000b") == "0000000b-cad9-46c6-a2ea-2ca16d57b4a5"


def test_somfy_uuid_is_case_insensitive_and_idempotent() -> None:
    full = "0001000B-CAD9-46C6-A2EA-2CA16D57B4A5"
    assert somfy_uuid(full) == somfy_uuid("0001000b")


@pytest.mark.parametrize("bad", ["", "000b", "zzzzzzzz", "0000000b-cad9", "000000001"])
def test_somfy_uuid_rejects_malformed_input(bad: str) -> None:
    with pytest.raises(ValueError):
        somfy_uuid(bad)


# ─── Authentication ──────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("pin", "expected"),
    [
        # Reference lines 1685-1687: 3-byte little-endian of the decimal PIN.
        ("123456", bytes((0x40, 0xE2, 0x01))),  # 0x01E240
        ("0", bytes((0x00, 0x00, 0x00))),
        ("255", bytes((0xFF, 0x00, 0x00))),
        ("256", bytes((0x00, 0x01, 0x00))),
        ("65536", bytes((0x00, 0x00, 0x01))),
        ("16777215", bytes((0xFF, 0xFF, 0xFF))),  # the maximum a 3-byte field holds
    ],
)
def test_encode_pin_matches_reference(pin: str, expected: bytes) -> None:
    assert cmd.encode_pin(pin) == expected


@pytest.mark.parametrize("bad", ["", "  ", "12ab", "1.5", "-1", "abcdef"])
def test_encode_pin_rejects_non_numeric(bad: str) -> None:
    with pytest.raises(ValueError):
        cmd.encode_pin(bad)


def test_encode_pin_rejects_overflow() -> None:
    """The reference silently truncated; failing loudly is better than a mangled PIN."""
    with pytest.raises(ValueError, match="3-byte"):
        cmd.encode_pin("16777216")


def test_authenticate_targets_the_auth_characteristic() -> None:
    command = cmd.authenticate("123456")
    assert command.uuid == CHAR_AUTH
    assert command.payload == bytes((0x40, 0xE2, 0x01))
    assert command.confidence is Confidence.TESTED


def test_identify_payload() -> None:
    """Reference line 1695."""
    command = cmd.identify()
    assert command.uuid == CHAR_IDENTIFY
    assert command.payload == b"\x01"


# ─── Movement ────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("direction", "step", "uuid", "expected"),
    [
        # Reference cmdMoveUp/cmdMoveDown lines 1302-1318: u16 little-endian.
        (cmd.Direction.UP, 100, CHAR_MOVE_UP, bytes((0x64, 0x00))),
        (cmd.Direction.DOWN, 100, CHAR_MOVE_DOWN, bytes((0x64, 0x00))),
        (cmd.Direction.UP, 500, CHAR_MOVE_UP, bytes((0xF4, 0x01))),
        (cmd.Direction.DOWN, 1, CHAR_MOVE_DOWN, bytes((0x01, 0x00))),
        (cmd.Direction.UP, 256, CHAR_MOVE_UP, bytes((0x00, 0x01))),
    ],
)
def test_move_encoding(direction: cmd.Direction, step: int, uuid: str, expected: bytes) -> None:
    command = cmd.move(direction, step)
    assert command.uuid == uuid
    assert command.payload == expected


@pytest.mark.parametrize(("given", "clamped"), [(0, 1), (-50, 1), (501, 500), (10_000, 500)])
def test_move_clamps_step_like_the_reference(given: int, clamped: int) -> None:
    """Reference clamps rather than rejects (lines 1303-1304); a clamped jog is harmless."""
    assert cmd.move(cmd.Direction.UP, given).payload == cmd.move(cmd.Direction.UP, clamped).payload


def test_move_dimensioned_layout() -> None:
    """Reference cmdMoveDimension lines 1327-1333: step_lo, step_hi, release, dim, speed."""
    command = cmd.move_dimensioned(cmd.Direction.DOWN, 50)
    assert command.uuid == CHAR_MOVE_DOWN
    assert command.payload == bytes((0x32, 0x00, 0x00, 0x01, 0x02))
    assert command.confidence is Confidence.GUESSED
    assert command.confidence.is_experimental


def test_move_dimensioned_alternate_release_matches_readme_fallback() -> None:
    """README lines 437-439: 'write 00010008 32 00 02 01 02' is the documented fallback."""
    command = cmd.move_dimensioned(cmd.Direction.DOWN, 50, release=2)
    assert command.payload == bytes((0x32, 0x00, 0x02, 0x01, 0x02))


def test_move_dimensioned_speed_and_dimension_values() -> None:
    command = cmd.move_dimensioned(
        cmd.Direction.UP,
        100,
        dimension=cmd.MoveDimension.BOTH,
        speed=cmd.SpeedMode.VERY_HIGH,
    )
    assert command.payload == bytes((0x64, 0x00, 0x00, 0x02, 0x05))


def test_move_dimensioned_rejects_out_of_range_release() -> None:
    with pytest.raises(ValueError):
        cmd.move_dimensioned(cmd.Direction.UP, 10, release=256)


def test_stop_payload() -> None:
    """Reference cmdStop line 1347."""
    command = cmd.stop()
    assert command.uuid == CHAR_STOP
    assert command.payload == b"\x01"


@pytest.mark.parametrize(
    ("position", "expected"),
    [(0, bytes((0x00, 0x00))), (32767, bytes((0xFF, 0x7F))), (1000, bytes((0xE8, 0x03)))],
)
def test_goto_position(position: int, expected: bytes) -> None:
    """Reference cmdGoto lines 1351-1358."""
    command = cmd.goto_position(position)
    assert command.uuid == CHAR_GOTO_POSITION
    assert command.payload == expected


@pytest.mark.parametrize(("given", "expected"), [(-5, 0), (40000, 32767)])
def test_goto_clamps(given: int, expected: int) -> None:
    assert cmd.goto_position(given).payload == cmd.goto_position(expected).payload


@pytest.mark.parametrize(
    ("percent", "raw"),
    [
        # Reference cmdOrient line 1363: val = pct * 32767 / 100, integer division.
        (0, 0),
        (50, 16383),
        (100, 32767),
        (25, 8191),
    ],
)
def test_orientation_scaling(percent: int, raw: int) -> None:
    command = cmd.orientation(percent)
    assert command.uuid == CHAR_ORIENTATION
    assert command.payload == bytes((raw & 0xFF, (raw >> 8) & 0xFF))
    # EXPERIMENTAL on purpose: the reference contradicts itself about this characteristic.
    assert command.confidence.is_experimental


def test_orientation_clamps_to_percentage_range() -> None:
    assert cmd.orientation(-10).payload == cmd.orientation(0).payload
    assert cmd.orientation(180).payload == cmd.orientation(100).payload


# ─── Calibration ─────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("mode", "expected"),
    [
        # Reference cmdConfigRange lines 1382-1384, README line 78.
        (cmd.RangeMode.START, bytes((0x00, 0x00))),
        (cmd.RangeMode.FULL, bytes((0x00, 0x01))),
        (cmd.RangeMode.HALF, bytes((0x00, 0x02))),
    ],
)
def test_configure_range(mode: cmd.RangeMode, expected: bytes) -> None:
    command = cmd.configure_range(mode)
    assert command.uuid == CHAR_CONFIGURE_RANGE
    assert command.payload == expected


@pytest.mark.parametrize(
    ("limit", "expected"),
    # Reference cmdSetLimit line 1392: up=0x00, down=0x01.
    [(cmd.Limit.UPPER, b"\x00"), (cmd.Limit.LOWER, b"\x01")],
)
def test_set_limit(limit: cmd.Limit, expected: bytes) -> None:
    command = cmd.set_limit(limit)
    assert command.uuid == CHAR_SET_LIMIT
    assert command.payload == expected


@pytest.mark.parametrize(
    ("rotation", "expected"),
    # Reference cmdSetDir line 1400: cw=0x01, ccw=0x00.
    [(cmd.Rotation.CW, b"\x01"), (cmd.Rotation.CCW, b"\x00")],
)
def test_set_direction(rotation: cmd.Rotation, expected: bytes) -> None:
    command = cmd.set_direction(rotation)
    assert command.uuid == CHAR_SET_DIRECTION
    assert command.payload == expected


# ─── Danger zone ─────────────────────────────────────────────────────────────


def test_danger_commands_write_to_the_right_characteristic() -> None:
    """Reference lines 1722, 1730, 1737: a single 0x01 each, so only the UUID tells them apart."""
    for command, uuid in (
        (cmd.factory_reset(), CHAR_FACTORY_RESET),
        (cmd.leave_network(), CHAR_LEAVE_NETWORK),
        (cmd.delivery_mode(), CHAR_DELIVERY_MODE),
    ):
        assert (command.uuid, command.payload) == (uuid, b"\x01")


def test_leave_network_is_the_tested_tier() -> None:
    """The reference marks leave-network as tested on hardware; factory reset is not."""
    assert cmd.leave_network().confidence is Confidence.TESTED
    assert cmd.factory_reset().confidence is Confidence.REVERSE_ENGINEERED


# ─── Hex helpers ─────────────────────────────────────────────────────────────


def test_format_hex_matches_reference_printhex() -> None:
    assert cmd.format_hex(bytes((0x01, 0xE2, 0x40))) == "01 E2 40"
    assert cmd.format_hex(b"") == ""


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("01 E2 40", bytes((0x01, 0xE2, 0x40))),
        ("01e240", bytes((0x01, 0xE2, 0x40))),
        ("0x01 0xE2", bytes((0x01, 0xE2))),
        ("01:e2:40", bytes((0x01, 0xE2, 0x40))),
        ("01,e2", bytes((0x01, 0xE2))),
        ("  0A  ", b"\x0a"),
    ],
)
def test_parse_hex_accepts_the_forms_users_type(text: str, expected: bytes) -> None:
    assert cmd.parse_hex(text) == expected


@pytest.mark.parametrize("bad", ["", "   ", "abc", "zz", "01 2"])
def test_parse_hex_rejects_bad_input(bad: str) -> None:
    with pytest.raises(ValueError):
        cmd.parse_hex(bad)


def test_raw_write_reports_unknown_confidence() -> None:
    """Raw access is by definition off the map, whatever the target."""
    command = cmd.raw_write("0000000b", b"\x01")
    assert command.confidence is Confidence.UNKNOWN
    assert command.uuid == CHAR_AUTH


# ─── Confidence semantics ────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("confidence", "experimental", "label", "tier"),
    [
        (Confidence.TESTED, False, "TESTED", "confirmed"),
        (Confidence.REVERSE_ENGINEERED, False, "UNTESTED", "unconfirmed"),
        (Confidence.GUESSED, True, "EXPERIMENTAL", "experimental"),
        (Confidence.UNKNOWN, True, "EXPERIMENTAL", "experimental"),
    ],
)
def test_confidence_tiers(confidence: Confidence, experimental: bool, label: str, tier: str) -> None:
    assert confidence.is_experimental is experimental
    assert confidence.label == label
    assert confidence.tier == tier
    assert confidence.detail


def test_the_core_operations_are_honestly_labelled_unconfirmed() -> None:
    """set_limit and set_direction come from the APK and were never hardware-confirmed."""
    from somfy_calib.protocol.uuids import CHARACTERISTICS

    for prefix in ("00010007", "00010005", "00010001", "0000000a", "0001000b"):
        assert CHARACTERISTICS[prefix].confidence is Confidence.REVERSE_ENGINEERED
        assert CHARACTERISTICS[prefix].confidence.label == "UNTESTED"


@pytest.mark.parametrize("text", ["²", "١٢٣", "１２３"])
def test_encode_pin_rejects_non_ascii_digits(text: str) -> None:
    """``"²".isdigit()`` is True but ``int()`` raises; ``"١٢٣"`` would silently become 123.

    The reference's ``isDigit()`` is ASCII-only, so both must be rejected rather than
    crashing or being silently reinterpreted.
    """
    with pytest.raises(ValueError):
        cmd.encode_pin(text)
