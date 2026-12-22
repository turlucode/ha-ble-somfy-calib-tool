"""Identifying Somfy motors in a BLE scan, and the macOS addressing caveat.

The reference targets a motor by its BLE MAC address. That is impossible on macOS:
CoreBluetooth replaces peer MAC addresses with an opaque per-host, per-device ``NSUUID``,
so a scan result's "address" is a UUID that is only meaningful on this machine. Everything
in this module exists to make that difference explicit rather than surprising.
"""

from __future__ import annotations

import re
import sys
from dataclasses import dataclass, field

from .uuids import SOMFY_SERVICE_UUIDS

#: Advertised-name substrings that mark a device as probably a Somfy motor. Real motors
#: advertise names like "Sonesse2 40 Zigbee" (reference README line 509).
SOMFY_NAME_HINTS = ("somfy", "sonesse")

#: macOS hides Bluetooth addresses and guards the radio behind a permission; Linux does neither.
ON_MACOS: bool = sys.platform == "darwin"

#: Bluetooth company identifier in Somfy's manufacturer data, and Somfy's MAC prefix.
SOMFY_COMPANY_ID = 1480
SOMFY_MAC_PREFIX = "4C:C2:06"

_MAC_RE = re.compile(r"^[0-9a-f]{2}([:-][0-9a-f]{2}){5}$", re.IGNORECASE)
_UUID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$", re.IGNORECASE)


@dataclass(frozen=True)
class ScanResult:
    """One device seen during a scan."""

    address: str
    """CoreBluetooth UUID on macOS; a MAC address on Linux/Windows."""

    name: str | None
    rssi: int | None = None
    service_uuids: tuple[str, ...] = field(default_factory=tuple)

    label_mac: str | None = None
    """The EUI48 printed on the motor's label, when the motor broadcasts it."""

    @property
    def display_name(self) -> str:
        return self.name or "(unnamed)"

    @property
    def matches_somfy_name(self) -> bool:
        lowered = (self.name or "").lower()
        return any(hint in lowered for hint in SOMFY_NAME_HINTS)

    @property
    def advertises_somfy_service(self) -> bool:
        advertised = {uuid.strip().lower() for uuid in self.service_uuids}
        return bool(advertised.intersection(SOMFY_SERVICE_UUIDS))

    @property
    def is_likely_somfy(self) -> bool:
        """Whether the "Show only likely Somfy motors" filter should keep this device.

        Matches on either the advertised name or the presence of a Somfy service UUID in
        the advertisement. A motor that advertises neither will be missed — which is
        exactly why the filter is a defeatable checkbox and not a hard rule. The reference
        tool performs no filtering at all.

        In practice on macOS this reduces to the name check. Each Somfy service UUID is
        128-bit, so it costs 16 of the 31 bytes in a legacy advertisement — a device
        advertising a name like "Sonesse2 40 Zigbee" has no room left for one. The service
        path is kept because it costs nothing and does fire on extended advertisements,
        but it should not be relied on.
        """
        return self.matches_somfy_name or self.advertises_somfy_service


def parse_label_mac(manufacturer_data: dict[int, bytes]) -> str | None:
    """Extract the EUI48 that Sonesse2 motors put in their advertisement.

    Observed on two real motors, one checked against its label: one byte, then the address
    in reverse byte order. Not in the reference, so anything without Somfy's own prefix is
    ignored rather than shown as an address.
    """
    mac = ":".join(f"{byte:02X}" for byte in reversed(manufacturer_data.get(SOMFY_COMPANY_ID, b"")[1:7]))
    return mac if len(mac) == 17 and mac.startswith(SOMFY_MAC_PREFIX) else None


def filter_results(results: list[ScanResult], somfy_only: bool) -> list[ScanResult]:
    """Apply the "likely Somfy" filter and sort strongest-signal first.

    Sorting by RSSI matters in practice: the motor you are standing next to should be at
    the top of the list. Devices with no RSSI sort last.
    """
    kept = [r for r in results if r.is_likely_somfy] if somfy_only else list(results)
    return sorted(kept, key=lambda r: (r.rssi is None, -(r.rssi or 0), r.display_name.lower()))


class AddressKind(str):
    """Marker strings for :func:`classify_address`."""


def classify_address(text: str) -> tuple[str, str | None]:
    """Classify a manually entered device identifier.

    Returns ``(kind, warning)`` where *kind* is ``"uuid"``, ``"mac"`` or ``"unknown"``,
    and *warning* is a message to show the user, or ``None``.

    A MAC address is accepted rather than rejected — the user may have obtained it from
    the motor label or from zigbee2mqtt, and the app runs on platforms other than macOS —
    but on macOS the connection attempt cannot succeed — Bleak resolves an address by
    matching it against CoreBluetooth's per-host UUIDs, which a MAC never matches — and
    saying so up front is better than an opaque Bleak error.
    """
    candidate = text.strip()
    if not candidate:
        return "unknown", "Enter a device identifier."
    if _UUID_RE.match(candidate):
        if ON_MACOS:
            return "uuid", None
        return "uuid", "That identifier comes from a Mac and only works there. Use the MAC address (EUI48) instead."
    if _MAC_RE.match(candidate):
        if not ON_MACOS:
            return "mac", None
        return (
            "mac",
            "That looks like a MAC address. macOS identifies peers by a per-host UUID and "
            "never exposes their MAC, so connecting by MAC cannot work here — pick the "
            "motor from a scan instead. Sent as-is anyway.",
        )
    return (
        "unknown",
        "Unrecognised identifier format. Expected an identifier from a scan or a MAC address. Sent as-is anyway.",
    )
