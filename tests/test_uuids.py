"""The characteristic table and the log annotator.

The table is what the UI reads to decide whether a control is badged VERIFIED or
EXPERIMENTAL, so drift between it and docs/PROTOCOL.md is a user-visible correctness problem,
not a documentation nit.
"""

from __future__ import annotations

import pytest

from somfy_calib.protocol import commands as cmd
from somfy_calib.protocol.uuids import (
    CHAR_CLOSE,
    CHAR_OPEN,
    CHARACTERISTICS,
    SERVICE_OPERATIONAL,
    Access,
    Confidence,
    describe_uuid,
    is_somfy_uuid,
    sig_uuid,
    somfy_uuid,
)


def test_every_characteristic_prefix_is_well_formed() -> None:
    for prefix, info in CHARACTERISTICS.items():
        assert len(prefix) == 8
        assert info.prefix == prefix
        assert info.uuid == somfy_uuid(prefix)
        assert info.name


def test_the_operations_that_matter_are_in_the_verified_tier() -> None:
    """These are the commands the app leads with; badging them EXPERIMENTAL would be wrong."""
    for prefix in ("0000000b", "00000001", "00010007", "00010008", "00010009", "00020001"):
        assert not CHARACTERISTICS[prefix].confidence.is_experimental


def test_the_operations_the_reference_only_guessed_stay_experimental() -> None:
    """Guarding against a well-meaning future upgrade of these to VERIFIED."""
    guessed = ("00000003", "00000004", "00000007", "0001000a", "00020003", "00020006")
    unknown = ("00000002", "00020007", "00020008", "00040002")
    for prefix in guessed + unknown:
        assert CHARACTERISTICS[prefix].confidence.is_experimental


def test_contradictory_characteristics_carry_an_explanatory_note() -> None:
    """The reference disagrees with itself about 00000008/00000009, so they cannot be shown as verified."""
    for prefix in ("00000008", "00000009"):
        assert CHARACTERISTICS[prefix].confidence.is_experimental
        note = CHARACTERISTICS[prefix].note.lower()
        assert "incompatible" in note or "contradict" in note
        assert "label" in note, "the note must name where the contradiction lives"


def test_access_directions_are_recorded() -> None:
    assert CHARACTERISTICS["0000000b"].access is Access.WRITE
    assert CHARACTERISTICS["00010002"].access is Access.READ
    assert CHARACTERISTICS["00040001"].access is Access.READ_WRITE


def test_is_somfy_uuid_rejects_sig_uuids() -> None:
    assert not is_somfy_uuid(sig_uuid("2a00"))
    assert is_somfy_uuid(somfy_uuid("00000001"))


def test_sig_uuid_expansion() -> None:
    assert sig_uuid("2A19") == "00002a19-0000-1000-8000-00805f9b34fb"


# ─── describe_uuid, used by the log panel ────────────────────────────────────


def test_describe_names_a_standard_characteristic() -> None:
    assert describe_uuid(sig_uuid("2a19")) == "Battery Level"


def test_describe_names_a_standard_service() -> None:
    assert describe_uuid(sig_uuid("180f")) == "Battery Service"


def test_describe_names_a_somfy_service() -> None:
    assert describe_uuid(SERVICE_OPERATIONAL) == "Somfy Operational"


def test_describe_marks_experimental_characteristics_in_the_log() -> None:
    """Confidence must be visible in the log too, not just on the button."""
    assert "[EXPERIMENTAL]" in describe_uuid(somfy_uuid("0001000a"))
    assert "[EXPERIMENTAL]" not in describe_uuid(somfy_uuid("0000000b"))


def test_describe_handles_an_unlisted_somfy_uuid() -> None:
    assert "unlisted" in describe_uuid(somfy_uuid("00ff00ff"))


def test_describe_passes_through_an_unrecognised_uuid() -> None:
    other = "12345678-1234-1234-1234-123456789abc"
    assert describe_uuid(other) == other


def test_describe_is_case_insensitive() -> None:
    assert describe_uuid(sig_uuid("2a19").upper()) == "Battery Level"


# ─── Venetian open/close ─────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("factory", "uuid"),
    [(cmd.open_venetian, CHAR_OPEN), (cmd.close_venetian, CHAR_CLOSE)],
)
def test_venetian_open_close(factory: object, uuid: str) -> None:
    """Reference lines 1710-1711. Not present on every motor variant."""
    command = factory()  # type: ignore[operator]
    assert command.uuid == uuid
    assert command.payload == b"\x01"
    assert command.confidence is Confidence.REVERSE_ENGINEERED
