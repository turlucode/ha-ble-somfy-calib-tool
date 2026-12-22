"""GATT UUIDs for the Somfy Sonesse2 BLE interface.

Every value here was transcribed from the reference implementation
(``somfy-sonesse2-ble-calib-tool-esp/somfy-ble-cli/somfy-ble-cli.ino``). See docs/PROTOCOL.md
for the line-by-line provenance. Nothing in this module is guessed by this port; where
the *reference* was guessing, that is recorded in :data:`CHARACTERISTICS`.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import Enum

#: All Somfy-custom characteristics share this suffix; only the first 32 bits vary.
#: Reference: ``somfy-ble-cli.ino`` line 14 and ``cmdWriteRaw`` line 1440.
SOMFY_UUID_SUFFIX = "-cad9-46c6-a2ea-2ca16d57b4a5"

_PREFIX_RE = re.compile(r"^[0-9a-f]{8}$")
_FULL_UUID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")


def somfy_uuid(prefix: str) -> str:
    """Expand an 8-hex-digit Somfy characteristic prefix to a full 128-bit UUID.

    ``somfy_uuid("0000000b") -> "0000000b-cad9-46c6-a2ea-2ca16d57b4a5"``

    Accepts an already-expanded UUID unchanged so callers can pass either form. Raises
    :class:`ValueError` for anything else rather than silently building a bogus UUID.
    """
    normalised = prefix.strip().lower()
    if _FULL_UUID_RE.match(normalised):
        return normalised
    if not _PREFIX_RE.match(normalised):
        raise ValueError(f"expected an 8-hex-digit Somfy prefix or a full UUID, got {prefix!r}")
    return normalised + SOMFY_UUID_SUFFIX


def is_somfy_uuid(uuid: str) -> bool:
    """True if ``uuid`` belongs to the Somfy custom UUID family."""
    return uuid.strip().lower().endswith(SOMFY_UUID_SUFFIX)


class Confidence(Enum):
    """How much the reference implementation actually knew about an operation.

    **Three user-facing tiers, not two.** An earlier version of this port collapsed
    ``TESTED`` and ``REVERSE_ENGINEERED`` into a single "VERIFIED" badge. That was wrong,
    and wrong in the direction this app can least afford: the reference's own legends read
    ``★★ = RE'd by mrmelair`` (.ino line 136) and ``** = confirmed by reverse engineering``
    (README line 49). Neither claims hardware — ``★★`` means someone read the APK.

    Displaying that as "VERIFIED" overstated the evidence for, among others, **set end
    limit** and **set direction** — the two operations this tool exists for — plus factory
    reset and delivery mode, which are irreversible. A tool whose stated discipline is not
    claiming more than it knows must not use its strongest word for its least-evidenced
    destructive commands.
    """

    TESTED = 3
    """Exercised against real hardware by the reference author (reference: ★★★)."""

    REVERSE_ENGINEERED = 2
    """Recovered from the TaHoma Pro APK, consistent with observation (reference: ★★)."""

    GUESSED = 1
    """Inferred from context or byte patterns only (reference: ★)."""

    UNKNOWN = 0
    """Characteristic exists; its purpose was never established (reference: ?)."""

    @property
    def is_experimental(self) -> bool:
        """True when the operation was never established, only inferred."""
        return self.value <= Confidence.GUESSED.value

    @property
    def is_hardware_confirmed(self) -> bool:
        """True only for operations someone actually ran against a motor."""
        return self is Confidence.TESTED

    @property
    def tier(self) -> str:
        """Which of the three badge styles this grade uses."""
        if self.is_hardware_confirmed:
            return "confirmed"
        if self.is_experimental:
            return "experimental"
        return "unconfirmed"

    @property
    def label(self) -> str:
        """Short user-facing tier name."""
        return {
            "confirmed": "TESTED",
            "unconfirmed": "UNTESTED",
            "experimental": "EXPERIMENTAL",
        }[self.tier]

    @property
    def detail(self) -> str:
        """Long-form explanation, used for tooltips."""
        return {
            Confidence.TESTED: "Tested: someone ran this on a real motor and saw it work.",
            Confidence.REVERSE_ENGINEERED: (
                "Untested: this command was copied from Somfy's own app and should work, but we have no report "
                "of anyone seeing it work on a real motor. Check that the blind did what you expected."
            ),
            Confidence.GUESSED: (
                "Experimental: this is an educated guess. It may do nothing, or something you did not expect."
            ),
            Confidence.UNKNOWN: "Experimental: nobody knows what this does. Avoid writing to it.",
        }[self]


class Access(Enum):
    """Access pattern the reference used for a characteristic."""

    READ = "read"
    WRITE = "write"
    READ_WRITE = "read/write"


@dataclass(frozen=True)
class CharacteristicInfo:
    """Human-facing metadata for one characteristic, for the UI and the log annotator."""

    prefix: str
    name: str
    access: Access
    confidence: Confidence
    payload: str = ""
    note: str = ""

    @property
    def uuid(self) -> str:
        return somfy_uuid(self.prefix)


# ─── Service prefixes ────────────────────────────────────────────────────────

SERVICE_OPERATIONAL = somfy_uuid("00000000")
SERVICE_CONFIGURATION = somfy_uuid("00010000")
SERVICE_NETWORK = somfy_uuid("00020000")
SERVICE_CONFIG_FILES = somfy_uuid("00040000")

SOMFY_SERVICE_UUIDS = (
    SERVICE_OPERATIONAL,
    SERVICE_CONFIGURATION,
    SERVICE_NETWORK,
    SERVICE_CONFIG_FILES,
)

SERVICE_NAMES = {
    SERVICE_OPERATIONAL: "Somfy Operational",
    SERVICE_CONFIGURATION: "Somfy Configuration",
    SERVICE_NETWORK: "Somfy Network/Zigbee",
    SERVICE_CONFIG_FILES: "Somfy Config Files (WriteData)",
}

# ─── Operational service 00000000 ────────────────────────────────────────────

CHAR_IDENTIFY = somfy_uuid("00000001")
CHAR_GOTO_POSITION = somfy_uuid("00000005")
CHAR_STOP = somfy_uuid("00000006")
CHAR_ORIENTATION = somfy_uuid("00000008")
CHAR_TILT_POSITION = somfy_uuid("00000009")
CHAR_DELIVERY_MODE = somfy_uuid("0000000a")
CHAR_AUTH = somfy_uuid("0000000b")
CHAR_OPEN = somfy_uuid("0000000d")
CHAR_CLOSE = somfy_uuid("0000000e")

# ─── Configuration service 00010000 ──────────────────────────────────────────

CHAR_FACTORY_RESET = somfy_uuid("00010001")
CHAR_FIRMWARE_VERSION = somfy_uuid("00010002")
CHAR_SET_DIRECTION = somfy_uuid("00010005")
CHAR_SET_LIMIT = somfy_uuid("00010007")
CHAR_MOVE_DOWN = somfy_uuid("00010008")
CHAR_MOVE_UP = somfy_uuid("00010009")
CHAR_CONFIGURE_RANGE = somfy_uuid("0001000b")

# ─── Network service 00020000 ────────────────────────────────────────────────

CHAR_LEAVE_NETWORK = somfy_uuid("00020001")
CHAR_ZIGBEE_CHANNEL = somfy_uuid("00020002")
CHAR_ZIGBEE_PAN_ID = somfy_uuid("00020003")
CHAR_ZIGBEE_ROLE = somfy_uuid("00020004")
CHAR_ZIGBEE_EUI64 = somfy_uuid("00020005")
CHAR_ZIGBEE_INSTALL_CODE = somfy_uuid("00020006")

# ─── Config-file service 00040000 ────────────────────────────────────────────

CHAR_WRITEDATA = somfy_uuid("00040001")
CHAR_FILE_STATUS = somfy_uuid("00040003")

# ─── Standard Bluetooth SIG characteristics used by the info sweep ───────────


def sig_uuid(short: str) -> str:
    """Expand a 16-bit Bluetooth SIG short UUID to its full 128-bit form."""
    return f"0000{short.lower()}-0000-1000-8000-00805f9b34fb"


CHAR_DEVICE_NAME = sig_uuid("2a00")
CHAR_BATTERY_LEVEL = sig_uuid("2a19")
CHAR_BATTERY_POWER_STATE = sig_uuid("2a1a")
CHAR_HW_REVISION = sig_uuid("2a27")
CHAR_SW_REVISION = sig_uuid("2a28")
CHAR_MANUFACTURER = sig_uuid("2a29")
CHAR_PNP_ID = sig_uuid("2a50")

SIG_CHARACTERISTIC_NAMES = {
    sig_uuid("2a00"): "Device Name",
    sig_uuid("2a01"): "Appearance",
    sig_uuid("2a05"): "Service Changed",
    sig_uuid("2a19"): "Battery Level",
    sig_uuid("2a1a"): "Battery Power State",
    sig_uuid("2a27"): "HW Revision",
    sig_uuid("2a28"): "SW Revision",
    sig_uuid("2a29"): "Manufacturer Name",
    sig_uuid("2a50"): "PnP ID",
    sig_uuid("2b29"): "Client Supported Features",
    sig_uuid("2b2a"): "Database Hash",
}

SIG_SERVICE_NAMES = {
    sig_uuid("1800"): "Generic Access",
    sig_uuid("1801"): "Generic Attribute",
    sig_uuid("180a"): "Device Information",
    sig_uuid("180f"): "Battery Service",
}

# ─── The annotated characteristic table ──────────────────────────────────────
# Mirrors ``somfyLabels[]`` (reference lines 1165-1199) merged with the richer header
# comments (lines 13-56) and the README tables. Where the two disagree, the discrepancy
# is recorded in ``note`` rather than silently resolved.

CHARACTERISTICS: dict[str, CharacteristicInfo] = {
    info.prefix: info
    for info in (
        # Operational
        CharacteristicInfo("00000001", "Identify (jog)", Access.WRITE, Confidence.TESTED, "0x01"),
        CharacteristicInfo("00000002", "Unknown", Access.WRITE, Confidence.UNKNOWN, "0 bytes"),
        CharacteristicInfo("00000003", "Unknown status flag", Access.READ, Confidence.GUESSED, "reads 0x00"),
        CharacteristicInfo("00000004", "Unknown position/counter", Access.READ, Confidence.GUESSED, "u16 LE"),
        CharacteristicInfo(
            "00000005", "Go to position (lift)", Access.WRITE, Confidence.TESTED, "u16 LE, 0=open 32767=closed"
        ),
        CharacteristicInfo("00000006", "Stop", Access.WRITE, Confidence.TESTED, "0x01"),
        CharacteristicInfo("00000007", "Tilt position/state", Access.READ, Confidence.GUESSED, "1 byte on venetian"),
        CharacteristicInfo(
            "00000008",
            "Go to slat orientation",
            Access.WRITE,
            Confidence.GUESSED,
            "u16 LE, pct * 32767 / 100",
            note=(
                "Deliberately downgraded to GUESSED. The reference makes two incompatible claims "
                "about this characteristic in one file: its header comment (line 26) and cmdOrient() "
                "treat it as go-to-slat-orientation, while its own label table (line 1173) calls it "
                "'?tilt_open' at its lowest confidence. This port follows the executable code, but a "
                "characteristic whose own source disagrees with itself cannot honestly be shown as "
                "VERIFIED — if the label table is right, we are writing a scaled 16-bit value to a "
                "boolean open/close endpoint."
            ),
        ),
        CharacteristicInfo(
            "00000009",
            "Read slat orientation / tilt position",
            Access.READ,
            Confidence.GUESSED,
            "raw bytes",
            note=(
                "Same header-vs-label-table contradiction as 00000008, and downgraded for the same "
                "reason. Being a read, the cost of it being wrong is only a misread value."
            ),
        ),
        CharacteristicInfo(
            "0000000a",
            "Delivery mode",
            Access.WRITE,
            Confidence.REVERSE_ENGINEERED,
            "0x01",
            note="Motor switches off until a physical button press. Destructive if the button is unreachable.",
        ),
        CharacteristicInfo(
            "0000000b", "Authenticate", Access.WRITE, Confidence.TESTED, "PIN as 3-byte LE unsigned int"
        ),
        CharacteristicInfo(
            "0000000d", "Open (venetian)", Access.WRITE, Confidence.REVERSE_ENGINEERED, "0x01", "Not on all motors."
        ),
        CharacteristicInfo(
            "0000000e", "Close (venetian)", Access.WRITE, Confidence.REVERSE_ENGINEERED, "0x01", "Not on all motors."
        ),
        # Configuration
        CharacteristicInfo("00010001", "Factory reset", Access.WRITE, Confidence.REVERSE_ENGINEERED, "0x01"),
        CharacteristicInfo("00010002", "Firmware version", Access.READ, Confidence.REVERSE_ENGINEERED, "ASCII"),
        CharacteristicInfo(
            "00010005", "Set direction", Access.WRITE, Confidence.REVERSE_ENGINEERED, "0x00=CCW, 0x01=CW"
        ),
        CharacteristicInfo(
            "00010007", "Set end limit (lift)", Access.WRITE, Confidence.REVERSE_ENGINEERED, "0x00=upper, 0x01=lower"
        ),
        CharacteristicInfo("00010008", "Move down (lift)", Access.WRITE, Confidence.TESTED, "u16 LE step 1-500"),
        CharacteristicInfo("00010009", "Move up (lift)", Access.WRITE, Confidence.TESTED, "u16 LE step 1-500"),
        CharacteristicInfo("0001000a", "Tilt limit/config", Access.READ, Confidence.GUESSED, "reads 0x01 on venetian"),
        CharacteristicInfo(
            "0001000b",
            "Configure range",
            Access.WRITE,
            Confidence.REVERSE_ENGINEERED,
            "00 00=start, 00 01=full, 00 02=half",
        ),
        # Network
        CharacteristicInfo("00020001", "Leave Zigbee network", Access.WRITE, Confidence.TESTED, "0x01"),
        CharacteristicInfo("00020002", "Zigbee channel", Access.READ, Confidence.REVERSE_ENGINEERED, "1 byte"),
        CharacteristicInfo("00020003", "Zigbee PAN ID", Access.READ, Confidence.GUESSED, "u16 LE"),
        CharacteristicInfo("00020004", "Zigbee role/type", Access.READ, Confidence.GUESSED, "1 byte"),
        CharacteristicInfo("00020005", "Zigbee EUI64", Access.READ, Confidence.REVERSE_ENGINEERED, "8 bytes LE"),
        CharacteristicInfo("00020006", "Zigbee install code", Access.READ, Confidence.GUESSED, "18 bytes"),
        CharacteristicInfo("00020007", "Unknown", Access.WRITE, Confidence.UNKNOWN),
        CharacteristicInfo("00020008", "Unknown", Access.WRITE, Confidence.UNKNOWN),
        # Config files
        CharacteristicInfo(
            "00040001",
            "Config file R/W (WriteData)",
            Access.READ_WRITE,
            Confidence.REVERSE_ENGINEERED,
            "op byte + payload",
        ),
        CharacteristicInfo("00040002", "Unknown", Access.READ, Confidence.UNKNOWN, "reads empty"),
        CharacteristicInfo("00040003", "File status", Access.READ, Confidence.GUESSED, "2 bytes"),
    )
}


def describe_uuid(uuid: str) -> str:
    """Best-effort human label for any UUID seen on the wire, for the log panel."""
    normalised = uuid.strip().lower()
    if normalised in SIG_CHARACTERISTIC_NAMES:
        return SIG_CHARACTERISTIC_NAMES[normalised]
    if normalised in SIG_SERVICE_NAMES:
        return SIG_SERVICE_NAMES[normalised]
    if normalised in SERVICE_NAMES:
        return SERVICE_NAMES[normalised]
    if is_somfy_uuid(normalised):
        info = CHARACTERISTICS.get(normalised[:8])
        if info is not None:
            suffix = "" if info.confidence.is_hardware_confirmed else f"  [{info.confidence.label}]"
            return f"{info.name}{suffix}"
        return f"Somfy {normalised[:8]} (unlisted)"
    return normalised
