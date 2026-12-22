"""Config-file (WriteData/CBOR) protocol tests.

The framing tests assert the reference's *shipped* byte sequences, including the
asymmetries its own comments contradict — those quirks are load-bearing.
"""

from __future__ import annotations

import cbor2
import pytest

from somfy_calib.protocol import config_files as cf

# ─── File IDs ────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("key", "file_id", "wire"),
    [
        # README lines 128-133; ID goes on the wire little-endian (README line 120).
        ("motor", 0x00C4, bytes((0xC4, 0x00))),
        ("radio", 0x00C3, bytes((0xC3, 0x00))),
        ("type", 0x00D2, bytes((0xD2, 0x00))),
        ("hmi", 0x00C2, bytes((0xC2, 0x00))),
    ],
)
def test_file_ids_and_wire_order(key: str, file_id: int, wire: bytes) -> None:
    config_file = cf.CONFIG_FILES[key]
    assert config_file.file_id == file_id
    assert config_file.id_bytes == wire


def test_type_and_hmi_are_read_only() -> None:
    assert cf.CONFIG_FILES["type"].read_only
    assert cf.CONFIG_FILES["hmi"].read_only
    assert not cf.CONFIG_FILES["motor"].read_only


# ─── Framing ─────────────────────────────────────────────────────────────────


def test_open_for_read_matches_reference_queue() -> None:
    """Reference configFileReadAsync line 818: 'write 00040001 00 <lo> <hi> 00'."""
    payload = cf.encode_open(cf.CONFIG_FILES["motor"], cf.FileMode.READ)
    assert payload == bytes((0x00, 0xC4, 0x00, 0x00))


def test_open_for_write_matches_reference() -> None:
    """Reference configFileWriteAsync line 837: mode byte 0x01."""
    payload = cf.encode_open(cf.CONFIG_FILES["motor"], cf.FileMode.WRITE)
    assert payload == bytes((0x00, 0xC4, 0x00, 0x01))


def test_read_includes_file_id_by_default() -> None:
    """Reference line 820 and README line 122: the file-ID form is what works on hardware."""
    assert cf.encode_read(cf.CONFIG_FILES["motor"]) == bytes((0x03, 0xC4, 0x00))


def test_write_carries_no_file_id() -> None:
    """Reference CFG_WRITE_OPEN_SENT lines 694-698 and README line 123."""
    payload = cf.encode_write(b"\xa1\x61\x41\x81\x01")
    assert payload == b"\x02\xa1\x61\x41\x81\x01"


def test_close_asymmetry_is_preserved() -> None:
    """The read path closes WITH the file ID (line 824); the write path WITHOUT (line 709).

    This asymmetry is in the reference. Reproducing it is deliberate — "fixing" it would
    diverge from the only sequence anyone has observed working.
    """
    assert cf.encode_close(cf.CONFIG_FILES["motor"]) == bytes((0x04, 0xC4, 0x00))
    assert cf.encode_close(None) == b"\x04"


# ─── File status ─────────────────────────────────────────────────────────────


@pytest.mark.parametrize("status", [b"\x05\x00", b"\x05\x64", b"\x05\x00\xff\xff"])
def test_status_success_codes(status: bytes) -> None:
    """Reference pollFileStatus lines 578-581; trailing bytes are ignored."""
    assert cf.is_status_success(status)


@pytest.mark.parametrize("status", [b"", b"\x05", b"\x00\x00", b"\x05\x01", b"\x06\x00"])
def test_status_failure_codes(status: bytes) -> None:
    assert not cf.is_status_success(status)


def test_timing_constants_match_reference() -> None:
    """CMD_QUEUE_DELAY_MS = 1800 (line 741); poll is 5 attempts 500ms apart (lines 583, 719)."""
    assert cf.STEP_DELAY_SECONDS == pytest.approx(1.8)
    assert cf.STATUS_POLL_ATTEMPTS == 5
    assert cf.STATUS_POLL_DELAY_SECONDS == pytest.approx(0.5)


# ─── CBOR write encoding ─────────────────────────────────────────────────────


def test_application_write_matches_reference_worked_example() -> None:
    """The reference's own example: setting motor.Application = Venetian.

    Hand-derived from cmdConfigSet lines 913-976:
        A1                              map(1)
        6B "Application"                text(11)
        81                              array(1)
        68 "Venetian"                   text(8)
    """
    expected = b"\xa1" b"\x6b" + b"Application" + b"\x81" b"\x68" + b"Venetian"
    assert cf.encode_field_write("Application", "Venetian") == expected


@pytest.mark.parametrize(
    ("text", "value"),
    [
        # Reference cmdConfigSet lines 935-976, in the order it checks them.
        ("true", True),
        ("false", False),
        ("null", None),
        ("0", 0),
        ("23", 23),
        ("24", 24),
        ("255", 255),
        ("65535", 65535),
        ("Venetian", "Venetian"),
        ("", ""),
        ("1.5", "1.5"),  # not all-digits, so it stays a string — as the reference does
        ("-1", "-1"),  # ditto: the reference has no negative-integer path
    ],
)
def test_value_coercion_follows_reference_rules(text: str, value: object) -> None:
    assert cf.coerce_value(text) == value
    assert type(cf.coerce_value(text)) is type(value)


def test_boolean_uses_cbor_simple_values() -> None:
    assert cf.encode_field_write_from_text("X", "true").endswith(b"\xf5")
    assert cf.encode_field_write_from_text("X", "false").endswith(b"\xf4")
    assert cf.encode_field_write_from_text("X", "null").endswith(b"\xf6")


def test_empty_key_is_rejected() -> None:
    with pytest.raises(ValueError):
        cf.encode_field_write("", "x")


# ─── CBOR decoding ───────────────────────────────────────────────────────────


def _motor_file() -> bytes:
    """A config file shaped like the reference's documented output (README lines 281-288)."""
    return cbor2.dumps(
        {
            "Application": ["Roller", {"w": True, "e": ["Roller", "Venetian", "Zebra", "Sheer"]}],
            "LiftRange": [4635, {"w": True, "l": 480, "h": 48000, "u": "pulse", "i": 500}],
            "ReversedDirection": [False, {"w": True}],
            "IntermediatePositionsLift": [[1, 2, 3, 4], {"w": False}],
            "MediaSoftRelease": ["1.2.3", {"w": False}],
        }
    )


def test_decode_extracts_values_and_metadata() -> None:
    contents = cf.decode_config_file(_motor_file())
    assert contents.decode_error is None
    assert len(contents.entries) == 5

    application = contents.get("Application")
    assert application is not None
    assert application.value == "Roller"
    assert application.writable
    assert application.enum_values == ("Roller", "Venetian", "Zebra", "Sheer")

    lift = contents.get("LiftRange")
    assert lift is not None
    assert lift.value == 4635
    assert (lift.low, lift.high, lift.unit, lift.initial) == (480, 48000, "pulse", 500)


def test_decode_handles_a_bare_value_without_metadata() -> None:
    contents = cf.decode_config_file(cbor2.dumps({"Plain": 42}))
    entry = contents.get("Plain")
    assert entry is not None
    assert entry.value == 42
    assert not entry.writable


def test_decode_reports_truncation_rather_than_raising() -> None:
    """BLE MTU truncation is expected; the reference shows what it got and says so."""
    truncated = _motor_file()[:20]
    contents = cf.decode_config_file(truncated)
    assert contents.truncated
    assert contents.decode_error is not None
    assert contents.entries == []


def test_decode_of_empty_data_is_reported() -> None:
    contents = cf.decode_config_file(b"")
    assert contents.decode_error == "no data returned"


def test_decode_rejects_a_non_map_top_level() -> None:
    contents = cf.decode_config_file(cbor2.dumps([1, 2, 3]))
    assert contents.decode_error is not None
    assert "map" in contents.decode_error


@pytest.mark.parametrize(
    ("value", "rendered"),
    [
        (None, "null"),
        (True, "true"),
        (False, "false"),
        ("Roller", '"Roller"'),
        (4635, "4635"),
        (b"\x01\xff", "h'01FF'"),
        ([1, 2], "[1, 2]"),
        ([1, 2, 3, 4], "[4 items]"),
    ],
)
def test_value_formatting_follows_reference_conventions(value: object, rendered: str) -> None:
    assert cf.format_cbor_value(value) == rendered


def test_constraint_text_reads_like_the_reference_annotation() -> None:
    contents = cf.decode_config_file(cbor2.dumps({"LiftRange": [1, {"w": True, "l": 480, "h": 48000, "u": "pulse"}]}))
    entry = contents.get("LiftRange")
    assert entry is not None
    assert entry.constraint_text == "writable 480-48000 pulse"


# ─── CBOR integer/string length boundaries ───────────────────────────────────
# These are the branch boundaries in the reference's hand-rolled encoder (lines 949-963
# for ints, 925-928/968-972 for strings). We use cbor2 rather than hand-rolling, so these
# tests pin the literal bytes at every boundary to prove the two agree. Without them,
# dropping `canonical=True` — which is what guarantees minimal-length integer forms — would
# pass silently.


@pytest.mark.parametrize(
    ("value", "encoded"),
    [
        (0, b"\x00"),
        (23, b"\x17"),  # last value encodable in the initial byte
        (24, b"\x18\x18"),  # reference switches to the 1-byte form here
        (255, b"\x18\xff"),
        (256, b"\x19\x01\x00"),  # 2-byte form
        (65535, b"\x19\xff\xff"),
        (65536, b"\x1a\x00\x01\x00\x00"),  # 4-byte form
        (4294967295, b"\x1a\xff\xff\xff\xff"),
    ],
)
def test_integer_encoding_at_every_reference_branch_boundary(value: int, encoded: bytes) -> None:
    assert cf.encode_field_write("K", value) == b"\xa1\x61K\x81" + encoded


@pytest.mark.parametrize("length", [0, 1, 23, 24, 25, 255])
def test_string_length_encoding_at_the_reference_branch_boundary(length: int) -> None:
    """Reference switches from the packed form (0x60|len) to 0x78 <len> at 24 chars."""
    value = "v" * length
    expected_header = bytes((0x60 | length,)) if length < 24 else bytes((0x78, length))
    assert cf.encode_field_write("K", value) == b"\xa1\x61K\x81" + expected_header + value.encode()


@pytest.mark.parametrize("text", ["²", "١٢٣", "１２"])
def test_non_ascii_digits_are_treated_as_strings_not_numbers(text: str) -> None:
    """``str.isdigit()`` is True for these; ``int()`` either raises or converts surprisingly.

    The reference's ``isDigit()`` is ASCII-only, so these must stay strings.
    """
    assert cf.coerce_value(text) == text
    assert isinstance(cf.coerce_value(text), str)
