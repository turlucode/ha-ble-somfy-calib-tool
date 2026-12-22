"""Command payload encoding for the Somfy Sonesse2 BLE interface.

Pure functions only: bytes in, bytes out, no I/O and no BLE imports. Every encoder here
corresponds to a specific function in the reference ``.ino``, named in its docstring, so
the byte sequences can be checked against the original without a motor present.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from .uuids import (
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
)

# ─── Limits taken verbatim from the reference ────────────────────────────────

MIN_STEP = 1
MAX_STEP = 500
"""Reference clamps step to 1..500 in cmdMoveUp/cmdMoveDown (lines 1303-1304)."""

DEFAULT_LIFT_STEP = 500
"""The reference defaults to 100 (line 1700); this port defaults to the maximum.

Changed after hardware use: 100 is a small fraction of a blind's travel, so reaching an end
limit took an impractical number of steps. 500 is the protocol maximum (``MAX_STEP``) and
covers ground quickly; the step control is right beside the jog buttons for dropping to 10
or so when approaching the limit.
"""

DEFAULT_TILT_STEP = 50
"""Reference default for ``tilt-up``/``tilt-down`` (line 1702)."""

MIN_POSITION = 0
MAX_POSITION = 32767
"""0 = fully open, 32767 = fully closed. Reference cmdGoto lines 1352-1353."""

MAX_PIN = 0xFFFFFF
"""The PIN is written as three bytes, so it cannot exceed 16777215."""


@dataclass(frozen=True)
class Command:
    """One BLE write: which characteristic, what bytes, and how sure we are.

    Carrying :attr:`confidence` on the command itself means the log panel and the button
    that triggered it cannot drift apart — both read the same field.
    """

    uuid: str
    payload: bytes
    description: str
    confidence: Confidence


def format_hex(data: bytes) -> str:
    """Format bytes the way the reference's ``printHex`` does: ``"01 E2 40"``."""
    return " ".join(f"{b:02X}" for b in data)


def parse_hex(text: str) -> bytes:
    """Parse a loose hex string into bytes, for the raw-write escape hatch.

    Accepts the forms a user actually types: ``"01 E2 40"``, ``"01e240"``, ``"0x01 0xE2"``,
    and comma- or colon-separated variants. Raises :class:`ValueError` on anything that
    is not an even number of hex digits.
    """
    cleaned = text.replace("0x", " ").replace("0X", " ")
    for separator in (",", ":", "-", "\n", "\t"):
        cleaned = cleaned.replace(separator, " ")
    compact = "".join(cleaned.split())
    if not compact:
        raise ValueError("no hex bytes given")
    if len(compact) % 2 != 0:
        raise ValueError(f"hex string has an odd number of digits ({len(compact)})")
    try:
        return bytes.fromhex(compact)
    except ValueError as exc:
        raise ValueError(f"not valid hex: {text!r}") from exc


def _u16_le(value: int) -> bytes:
    return bytes((value & 0xFF, (value >> 8) & 0xFF))


def _clamp(value: int, low: int, high: int) -> int:
    return max(low, min(high, value))


# ─── Authentication ──────────────────────────────────────────────────────────


def encode_pin(pin: str) -> bytes:
    """Encode the motor's label PIN as the 3-byte little-endian value the motor expects.

    Reference: ``processCommand`` ``auth`` branch, lines 1682-1693. The PIN is parsed as
    a *decimal* integer and split into three little-endian bytes::

        123456 (0x01E240)  ->  40 E2 01

    Raises :class:`ValueError` for non-numeric input or a value that will not fit in three
    bytes. The reference silently truncated both cases; failing loudly is better here
    because a silently-mangled PIN looks identical to a wrong PIN.
    """
    text = pin.strip()
    if not text:
        raise ValueError("PIN is empty")
    # isascii() matters: str.isdigit() is True for superscripts ("\u00b2", which then
    # raises in int()) and for non-Latin digit sets ("\u0661\u0662\u0663", which would
    # silently become 123). The reference's isDigit() is ASCII-only.
    if not (text.isascii() and text.isdigit()):
        raise ValueError("PIN must be ASCII digits only (it is a decimal number on the motor label)")
    value = int(text, 10)
    if value > MAX_PIN:
        raise ValueError(f"PIN must be at most {MAX_PIN} — it is sent as a 3-byte value")
    return bytes((value & 0xFF, (value >> 8) & 0xFF, (value >> 16) & 0xFF))


def authenticate(pin: str) -> Command:
    """Build the authentication write. Confidence: TESTED."""
    payload = encode_pin(pin)
    return Command(CHAR_AUTH, payload, "Authenticate with PIN", Confidence.TESTED)


def identify() -> Command:
    """Make the motor jog so it can be identified. Reference line 1695. TESTED.

    This doubles as the only way to confirm that authentication actually worked, since
    the auth write returns nothing.
    """
    return Command(CHAR_IDENTIFY, b"\x01", "Identify (motor should jog)", Confidence.TESTED)


# ─── Movement ────────────────────────────────────────────────────────────────


class Direction(Enum):
    """Which way a jog moves the lift."""

    UP = "up"
    DOWN = "down"


def move(direction: Direction, step: int = DEFAULT_LIFT_STEP) -> Command:
    """Simple 2-byte lift jog. Reference ``cmdMoveUp``/``cmdMoveDown`` lines 1302-1318.

    ``step`` is clamped to 1..500 exactly as the reference does, rather than rejected —
    a clamped jog is harmless and matches the behaviour the reference's users are used to.
    Confidence: TESTED.
    """
    clamped = _clamp(step, MIN_STEP, MAX_STEP)
    uuid = CHAR_MOVE_UP if direction is Direction.UP else CHAR_MOVE_DOWN
    return Command(uuid, _u16_le(clamped), f"Move {direction.value} (step={clamped})", Confidence.TESTED)


class MoveDimension(Enum):
    """Which physical axis a dimensioned move drives.

    Reference ``cmdMoveDimension`` lines 1320-1338, values from the TaHoma Pro APK.
    """

    MAIN = 0
    """Main / lift."""

    SECONDARY = 1
    """Secondary / tilt."""

    BOTH = 2


class SpeedMode(Enum):
    """Speed profile byte of a dimensioned move. Values from the TaHoma Pro APK."""

    NOMINAL = 2
    QUIET = 4
    VERY_HIGH = 5


def move_dimensioned(
    direction: Direction,
    step: int = DEFAULT_TILT_STEP,
    dimension: MoveDimension = MoveDimension.SECONDARY,
    release: int = 0,
    speed: SpeedMode = SpeedMode.NOMINAL,
) -> Command:
    """EXPERIMENTAL 5-byte dimensioned move, used for tilt.

    Reference ``cmdMoveDimension`` (lines 1320-1338). Wire format::

        [step_lo] [step_hi] [release] [dimension] [speed_mode]

    The field layout comes from decompiling TaHoma Pro, but the reference never confirms
    that it actually moves a motor — its own README offers a raw-write fallback with
    ``release=2`` for when it does nothing (README lines 435-440). That fallback is
    reachable here by passing ``release=2``.

    Confidence: GUESSED. This is surfaced as EXPERIMENTAL in the UI.
    """
    clamped = _clamp(step, MIN_STEP, MAX_STEP)
    if not 0 <= release <= 0xFF:
        raise ValueError("release must fit in one byte")
    uuid = CHAR_MOVE_UP if direction is Direction.UP else CHAR_MOVE_DOWN
    payload = _u16_le(clamped) + bytes((release, dimension.value, speed.value))
    description = (
        f"Move {direction.value} dimension={dimension.name.lower()} "
        f"(step={clamped}, release={release}, speed={speed.name.lower()})"
    )
    return Command(uuid, payload, description, Confidence.GUESSED)


def stop() -> Command:
    """Stop movement. Reference ``cmdStop`` line 1346. TESTED."""
    return Command(CHAR_STOP, b"\x01", "Stop", Confidence.TESTED)


def goto_position(position: int) -> Command:
    """Go to an absolute lift position, 0 (open) to 32767 (closed).

    Reference ``cmdGoto`` lines 1351-1358. TESTED.
    """
    clamped = _clamp(position, MIN_POSITION, MAX_POSITION)
    return Command(CHAR_GOTO_POSITION, _u16_le(clamped), f"Go to position {clamped}", Confidence.TESTED)


def orientation(percent: int) -> Command:
    """Go to a slat orientation, 0-100 %.

    Reference ``cmdOrient`` lines 1360-1368: the percentage is scaled to the same 0..32767
    range the lift uses, with integer division::

        value = pct * 32767 // 100

    Confidence: GUESSED. The reference makes two incompatible claims about characteristic
    00000008 in the same file — go-to-orientation in its code, boolean 'tilt_open' in its
    label table. If the label table is right, this writes a scaled 16-bit value to an
    endpoint that expects a flag.
    """
    clamped = _clamp(percent, 0, 100)
    raw = clamped * 32767 // 100
    return Command(CHAR_ORIENTATION, _u16_le(raw), f"Slat orientation {clamped}%", Confidence.GUESSED)


def open_venetian() -> Command:
    """Full open, venetian motors only. Reference line 1710. REVERSE_ENGINEERED."""
    from .uuids import CHAR_OPEN

    return Command(CHAR_OPEN, b"\x01", "Open (venetian)", Confidence.REVERSE_ENGINEERED)


def close_venetian() -> Command:
    """Full close, venetian motors only. Reference line 1711. REVERSE_ENGINEERED."""
    from .uuids import CHAR_CLOSE

    return Command(CHAR_CLOSE, b"\x01", "Close (venetian)", Confidence.REVERSE_ENGINEERED)


# ─── Calibration ─────────────────────────────────────────────────────────────


class RangeMode(Enum):
    """Argument to the ``configure range`` command.

    Byte values from ``cmdConfigRange`` (reference lines 1380-1389). Note the wire order:
    the reference fills ``data[0]``, ``data[1]`` and writes them in that order, so *start*
    is ``00 00``, *full* is ``00 01`` and *half* is ``00 02``.
    """

    START = (0x00, 0x00)
    FULL = (0x00, 0x01)
    HALF = (0x00, 0x02)


def configure_range(mode: RangeMode) -> Command:
    """Begin or conclude a range-configuration session.

    ``START`` must precede limit capture. ``FULL``/``HALF`` conclude a tilt range capture
    in the TaHoma Pro validation flow. Confidence: REVERSE_ENGINEERED.
    """
    return Command(
        CHAR_CONFIGURE_RANGE,
        bytes(mode.value),
        f"Configure range: {mode.name.lower()}",
        Confidence.REVERSE_ENGINEERED,
    )


class Limit(Enum):
    """Which end limit to capture at the motor's current position."""

    UPPER = 0x00
    LOWER = 0x01


def set_limit(limit: Limit) -> Command:
    """Capture the current position as the upper or lower end limit.

    Reference ``cmdSetLimit`` lines 1391-1397. This is the operation the whole tool exists
    for: without both limits the motor ignores every Zigbee movement command.
    Confidence: REVERSE_ENGINEERED.
    """
    return Command(
        CHAR_SET_LIMIT,
        bytes((limit.value,)),
        f"Set {limit.name.lower()} end limit at current position",
        Confidence.REVERSE_ENGINEERED,
    )


class Rotation(Enum):
    """Motor rotation direction. Reference ``cmdSetDir`` line 1400: cw=0x01, ccw=0x00."""

    CCW = 0x00
    CW = 0x01


def set_direction(rotation: Rotation) -> Command:
    """Set the motor's rotation direction. Confidence: REVERSE_ENGINEERED."""
    return Command(
        CHAR_SET_DIRECTION,
        bytes((rotation.value,)),
        f"Set rotation direction {rotation.name}",
        Confidence.REVERSE_ENGINEERED,
    )


# ─── Danger zone ─────────────────────────────────────────────────────────────


def factory_reset() -> Command:
    """Erase limits, network membership, direction and speed.

    Reference ``yes-reset`` branch, lines 1720-1726. Afterwards the motor enters
    programming mode for three minutes (LED blinks amber) and tries to join a Zigbee
    network. Confidence: REVERSE_ENGINEERED.
    """
    return Command(CHAR_FACTORY_RESET, b"\x01", "FACTORY RESET", Confidence.REVERSE_ENGINEERED)


def leave_network() -> Command:
    """Make the motor leave its Zigbee network so it can join yours.

    Reference ``yes-leave`` branch, lines 1728-1734. Required for new motors, which ship
    acting as their own coordinator. Confidence: TESTED.
    """
    return Command(CHAR_LEAVE_NETWORK, b"\x01", "Leave Zigbee network", Confidence.TESTED)


def delivery_mode() -> Command:
    """Switch the motor off until a physical button press.

    Reference ``delivery-mode`` branch, lines 1735-1739. Treated as destructive here: if
    the motor's button is buried inside the blind tube, this is unrecoverable without
    dismantling the blind. Confidence: REVERSE_ENGINEERED.
    """
    return Command(
        CHAR_DELIVERY_MODE, b"\x01", "Delivery mode (motor off until button press)", Confidence.REVERSE_ENGINEERED
    )


def raw_write(uuid_or_prefix: str, payload: bytes) -> Command:
    """Escape hatch: write arbitrary bytes to any characteristic.

    Mirrors the reference's ``write <prefix> <hex>`` command (``cmdWriteRaw``, line 1430),
    including its prefix expansion. Confidence is reported as UNKNOWN regardless of the
    target, because the user is by definition off the map here.
    """
    from .uuids import somfy_uuid

    uuid = somfy_uuid(uuid_or_prefix)
    return Command(uuid, payload, f"Raw write to {uuid_or_prefix}", Confidence.UNKNOWN)
