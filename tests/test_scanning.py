"""Scan filtering and the macOS addressing caveat."""

from __future__ import annotations

import pytest

from somfy_calib.protocol import scanning
from somfy_calib.protocol.scanning import ScanResult, classify_address, filter_results, parse_label_mac
from somfy_calib.protocol.uuids import SERVICE_OPERATIONAL


def make(name: str | None, rssi: int | None = -60, services: tuple[str, ...] = ()) -> ScanResult:
    return ScanResult(address="00000000-1111-2222-3333-444444444444", name=name, rssi=rssi, service_uuids=services)


@pytest.mark.parametrize(
    "name",
    ["Sonesse2 40 Zigbee", "SOMFY Motor", "somfy", "my sonesse", "Sonesse2"],
)
def test_names_that_identify_a_motor(name: str) -> None:
    assert make(name).is_likely_somfy


@pytest.mark.parametrize("name", ["AirPods", "MacBook Pro", None, "", "Sonos One"])
def test_names_that_do_not(name: str | None) -> None:
    assert not make(name).is_likely_somfy


def test_advertised_somfy_service_identifies_a_motor_without_a_name() -> None:
    assert make(None, services=(SERVICE_OPERATIONAL,)).is_likely_somfy


def test_service_matching_is_case_insensitive() -> None:
    assert make(None, services=(SERVICE_OPERATIONAL.upper(),)).is_likely_somfy


def test_filter_keeps_only_motors_when_enabled() -> None:
    results = [make("Sonesse2 40"), make("AirPods"), make(None, services=(SERVICE_OPERATIONAL,))]
    assert len(filter_results(results, somfy_only=True)) == 2
    assert len(filter_results(results, somfy_only=False)) == 3


def test_filter_sorts_strongest_signal_first() -> None:
    """The motor you are standing next to should be at the top of the list."""
    results = [make("Sonesse2 far", -90), make("Sonesse2 near", -40), make("Sonesse2 mid", -65)]
    ordered = [r.name for r in filter_results(results, somfy_only=True)]
    assert ordered == ["Sonesse2 near", "Sonesse2 mid", "Sonesse2 far"]


def test_devices_without_rssi_sort_last() -> None:
    results = [make("Sonesse2 unknown", None), make("Sonesse2 weak", -95)]
    assert [r.name for r in filter_results(results, somfy_only=True)] == ["Sonesse2 weak", "Sonesse2 unknown"]


def test_display_name_falls_back_for_unnamed_devices() -> None:
    assert make(None).display_name == "(unnamed)"


# ─── Manual identifier entry ─────────────────────────────────────────────────


@pytest.fixture(autouse=True)
def _on_macos(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(scanning, "ON_MACOS", True)


def test_linux_connects_by_mac_and_refuses_an_identifier_from_a_mac(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(scanning, "ON_MACOS", False)
    assert classify_address("4C:C2:06:AA:BB:CC") == ("mac", None)
    kind, warning = classify_address("A1B2C3D4-1111-2222-3333-444455556666")
    assert kind == "uuid"
    assert warning is not None and "MAC address" in warning


def test_a_corebluetooth_uuid_is_accepted_without_warning() -> None:
    kind, warning = classify_address("A1B2C3D4-1111-2222-3333-444455556666")
    assert kind == "uuid"
    assert warning is None


def test_a_mac_is_accepted_but_warned_about() -> None:
    """macOS cannot connect by MAC, but the field still forwards it — with an explanation."""
    kind, warning = classify_address("4C:C2:06:AA:BB:CC")
    assert kind == "mac"
    assert warning is not None
    assert "macOS" in warning


def test_a_hyphenated_mac_is_recognised() -> None:
    assert classify_address("4C-C2-06-AA-BB-CC")[0] == "mac"


@pytest.mark.parametrize("text", ["", "   "])
def test_empty_input_is_reported(text: str) -> None:
    kind, warning = classify_address(text)
    assert kind == "unknown"
    assert warning is not None


def test_unrecognised_input_still_gets_forwarded_with_a_warning() -> None:
    kind, warning = classify_address("not-an-address")
    assert kind == "unknown"
    assert warning is not None and "as-is" in warning


def test_label_mac_is_read_from_somfy_manufacturer_data() -> None:
    """Two motors both called "Sonesse2" can only be told apart by the address on the label."""
    assert parse_label_mac({1480: bytes.fromhex("00ccbbaa06c24c0100")}) == "4C:C2:06:AA:BB:CC"


@pytest.mark.parametrize(
    "data",
    [{}, {1480: b""}, {1480: bytes.fromhex("00ccbb")}, {1480: bytes(9)}, {76: bytes.fromhex("00ccbbaa06c24c0100")}],
)
def test_anything_else_is_not_shown_as_an_address(data: dict[int, bytes]) -> None:
    assert parse_label_mac(data) is None
