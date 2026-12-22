"""The WriteData/CBOR config-file protocol on characteristic ``00040001``.

Pure encoding and decoding. The step *sequencing* (and the mandatory delays between
steps) lives in :mod:`somfy_calib.ble.client`; this module only says what the bytes are.

Reference: the ``WDATA_*`` constants (lines 68-73), ``configFileReadAsync`` (line 804),
``configFileWriteAsync`` (line 829), the ``CFG_WRITE_*`` states (lines 692-728),
``pollFileStatus`` (line 573) and ``cmdConfigSet`` (line 888).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any

import cbor2

from .uuids import Confidence


class WriteDataOp(Enum):
    """First byte of every WriteData command. Reference lines 68-73."""

    OPEN = 0x00
    SIZE = 0x01
    WRITE = 0x02
    READ = 0x03
    CLOSE = 0x04


class FileMode(Enum):
    """Mode byte of an OPEN command. Reference lines 76-77."""

    READ = 0x00
    WRITE = 0x01


@dataclass(frozen=True)
class ConfigFile:
    """One of the motor's internal config files."""

    key: str
    file_id: int
    title: str
    summary: str
    read_only: bool = False

    @property
    def id_bytes(self) -> bytes:
        """The file ID as it goes on the wire: little-endian, low byte first.

        ``0x00C4`` is sent as ``C4 00``. Reference: ``configFileReadAsync`` line 818,
        confirmed by README line 120.
        """
        return bytes((self.file_id & 0xFF, (self.file_id >> 8) & 0xFF))


CONFIG_FILES: dict[str, ConfigFile] = {
    f.key: f
    for f in (
        ConfigFile(
            "motor",
            0x00C4,
            "Motor",
            "Application type, LiftRange, TiltRange, ReversedDirection, NominalSpeed, ramps, "
            "intermediate positions.",
        ),
        ConfigFile(
            "radio",
            0x00C3,
            "Radio / product",
            "DeviceName, EndProduct, ZigbeeTxPower, BleTxPower, StepLiftConversion, StepTiltConversion.",
        ),
        ConfigFile(
            "type",
            0x00D2,
            "Type / firmware",
            "Firmware versions, hardware info, motor model.",
            read_only=True,
        ),
        ConfigFile("hmi", 0x00C2, "HMI", "HMI configuration. Often empty.", read_only=True),
    )
}

#: The field that decides whether a motor behaves as a roller or a venetian blind. A
#: venetian motor shipped with this set to "Roller" has tilt disabled entirely.
APPLICATION_KEY = "Application"

#: FileStatus (00040003) values the TaHoma Pro app treats as success.
#: Reference ``pollFileStatus`` lines 578-581.
FILE_STATUS_SUCCESS = (bytes((0x05, 0x00)), bytes((0x05, 0x64)))

#: Delay between config-file steps. This is the reference's *read*-path spacing
#: (``CMD_QUEUE_DELAY_MS``, line 741), where it is explicit that the motor needs
#: "human-scale spacing between file commands" — a motor requirement, not an ESP32
#: workaround. Its write path is quicker (``CFG_STEP_DELAY``, 500 ms, line 632); this port
#: uses the slower value for both, which is strictly more conservative on the path that
#: can corrupt motor configuration.
STEP_DELAY_SECONDS = 1.8

#: Attempts and spacing for the post-write status poll (``pollFileStatus``, line 719 uses
#: 5 attempts; the loop delays 500 ms, line 583).
STATUS_POLL_ATTEMPTS = 5
STATUS_POLL_DELAY_SECONDS = 0.5


def encode_open(config_file: ConfigFile, mode: FileMode) -> bytes:
    """``OPEN``: ``00 <id_lo> <id_hi> <mode>``.

    Reference ``configFileReadAsync`` line 818 (read) and ``configFileWriteAsync`` line
    837 (write). Both include the file ID; the two paths agree here.
    """
    return bytes((WriteDataOp.OPEN.value,)) + config_file.id_bytes + bytes((mode.value,))


def encode_read(config_file: ConfigFile) -> bytes:
    """``READ``: ``03 <id_lo> <id_hi>``.

    The reference's own comment block (lines 588-596) documents ``READ`` as taking *no*
    file ID, but the code it ships (line 820) sends one, and the README (line 122) states
    the file-ID form is what works reliably on hardware.
    """
    return bytes((WriteDataOp.READ.value,)) + config_file.id_bytes


def encode_write(cbor_payload: bytes) -> bytes:
    """``WRITE``: ``02`` followed by CBOR, with *no* file ID.

    Reference ``CFG_WRITE_OPEN_SENT`` state, lines 692-706, and README line 123: the write
    path follows TaHoma Pro, which omits the file ID.
    """
    return bytes((WriteDataOp.WRITE.value,)) + cbor_payload


def encode_close(config_file: ConfigFile | None = None) -> bytes:
    """``CLOSE``: ``04 <id_lo> <id_hi>`` on the read path, bare ``04`` on the write path.

    This asymmetry is present in the reference and is deliberately reproduced rather than
    "fixed": the read flow closes with the file ID (line 824) while the write flow closes
    without it (line 709). Pass ``None`` for the write-path form.
    """
    head = bytes((WriteDataOp.CLOSE.value,))
    return head if config_file is None else head + config_file.id_bytes


def is_status_success(status: bytes) -> bool:
    """True if a FileStatus read indicates the write succeeded.

    Reference ``pollFileStatus``: the first two bytes must be ``05 00`` or ``05 64``.
    Extra trailing bytes are ignored, as in the reference.
    """
    return len(status) >= 2 and bytes(status[:2]) in FILE_STATUS_SUCCESS


# ─── CBOR encoding for writes ────────────────────────────────────────────────


def coerce_value(text: str) -> Any:
    """Apply the reference's value-type detection to a user-typed string.

    Reference ``cmdConfigSet`` lines 935-976, in order:

    * ``"true"`` / ``"false"`` / ``"null"`` become CBOR simple values
    * an all-digits string becomes an unsigned integer
    * everything else stays a text string

    Deliberately *not* extended: adding float or negative-integer handling would produce
    CBOR the reference never emits, and there is no way to verify the motor accepts it.
    """
    if text == "true":
        return True
    if text == "false":
        return False
    if text == "null":
        return None
    # ASCII-only, for the same reason as encode_pin(): str.isdigit() accepts superscripts
    # and non-Latin digit sets that either raise in int() or convert surprisingly.
    if text.isascii() and text.isdigit():
        return int(text, 10)
    return text


def encode_field_write(key: str, value: Any) -> bytes:
    """Build the CBOR body for setting one config field.

    TaHoma Pro wraps the value in a one-element array, so the payload is a one-entry map
    whose value is a one-element list (reference lines 913-933)::

        {"Application": ["Venetian"]}
        A1 6B 41 70 70 ... 81 68 56 65 6E ...

    The reference hand-rolls this encoding; ``cbor2`` produces the identical canonical
    bytes for these shapes, which the tests assert against the reference's own worked
    example.
    """
    if not key:
        raise ValueError("config field key is empty")
    encoded: bytes = cbor2.dumps({key: [value]}, canonical=True)
    return encoded


def encode_field_write_from_text(key: str, text: str) -> bytes:
    """Convenience wrapper: coerce a typed string, then encode it."""
    return encode_field_write(key, coerce_value(text))


# ─── CBOR decoding for reads ─────────────────────────────────────────────────


@dataclass
class ConfigEntry:
    """One decoded ``key: [value, metadata]`` pair from a config file.

    The metadata keys are the ones the reference's ``cborPrintMeta`` understands
    (lines 346-441).
    """

    key: str
    value: Any
    writable: bool = False
    low: int | None = None
    high: int | None = None
    unit: str | None = None
    initial: Any = None
    enum_values: tuple[str, ...] = ()
    raw_metadata: dict[str, Any] = field(default_factory=dict)

    @property
    def display_value(self) -> str:
        """Render the value the way the reference's decoder prints it."""
        return format_cbor_value(self.value)

    @property
    def constraint_text(self) -> str:
        """The parenthesised annotation: ``(writable, 480-48000 pulse)``."""
        parts = ["writable" if self.writable else "read-only"]
        if self.low is not None and self.high is not None:
            parts.append(f"{self.low}-{self.high}")
        if self.unit:
            parts.append(self.unit)
        return ", ".join(parts[:1]) + ("" if len(parts) == 1 else " " + " ".join(parts[1:]))


def format_cbor_value(value: Any) -> str:
    """Format a decoded CBOR value for display, following the reference's conventions."""
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, bytes):
        return "h'" + "".join(f"{b:02X}" for b in value) + "'"
    if isinstance(value, str):
        return f'"{value}"'
    if isinstance(value, list):
        if len(value) > 2:
            return f"[{len(value)} items]"
        return "[" + ", ".join(format_cbor_value(v) for v in value) + "]"
    if isinstance(value, dict):
        return f"{{map:{len(value)}}}"
    return str(value)


@dataclass
class ConfigFileContents:
    """A decoded config file, plus how confident we are that we saw all of it."""

    entries: list[ConfigEntry]
    raw: bytes
    truncated: bool = False
    decode_error: str | None = None

    def get(self, key: str) -> ConfigEntry | None:
        for entry in self.entries:
            if entry.key == key:
                return entry
        return None


def _parse_metadata(meta: Any) -> dict[str, Any]:
    return dict(meta) if isinstance(meta, dict) else {}


def _salvage_partial_map(data: bytes) -> list[ConfigEntry]:
    """Decode as many leading key/value pairs as a truncated buffer allows.

    Reads the top-level map header, then pulls key/value pairs one at a time until the
    stream runs out. Anything recovered is real; the tail is simply missing.
    """
    import io

    entries: list[ConfigEntry] = []
    header = _map_header(data)
    if header is None:
        return entries

    offset, pair_count = header
    stream = io.BytesIO(data)
    stream.seek(offset)
    decoder = cbor2.CBORDecoder(stream)
    for _ in range(pair_count):
        try:
            key = decoder.decode()
            value = decoder.decode()
        except Exception:  # noqa: BLE001 - the stream ran out; keep what we already have
            break
        entries.append(_build_entry(key, value))
    return entries


def _map_header(data: bytes) -> tuple[int, int] | None:
    """Parse a definite-length CBOR map header, returning ``(body_offset, pair_count)``.

    ``None`` if the buffer does not begin with one — an indefinite-length or non-map top
    level is not worth guessing at.
    """
    if not data or data[0] >> 5 != 5:
        return None
    info = data[0] & 0x1F
    if info < 24:
        return 1, info
    if info == 24 and len(data) >= 2:
        return 2, data[1]
    if info == 25 and len(data) >= 3:
        return 3, (data[1] << 8) | data[2]
    return None


def _build_entry(key: object, wrapped: object) -> ConfigEntry:
    """Turn one decoded ``key -> [value, metadata]`` pair into a :class:`ConfigEntry`."""
    key_text = key if isinstance(key, str) else str(key)
    value: Any = wrapped
    metadata: dict[str, Any] = {}
    if isinstance(wrapped, list) and len(wrapped) == 2 and isinstance(wrapped[1], dict):
        value, metadata = wrapped[0], _parse_metadata(wrapped[1])

    enum_values = metadata.get("e") or ()
    return ConfigEntry(
        key=key_text,
        value=value,
        writable=bool(metadata.get("w", False)),
        low=metadata.get("l") if isinstance(metadata.get("l"), int) else None,
        high=metadata.get("h") if isinstance(metadata.get("h"), int) else None,
        unit=metadata.get("u") if isinstance(metadata.get("u"), str) else None,
        initial=metadata.get("i"),
        enum_values=tuple(str(v) for v in enum_values) if isinstance(enum_values, (list, tuple)) else (),
        raw_metadata=metadata,
    )


def decode_config_file(data: bytes) -> ConfigFileContents:
    """Decode a config-file CBOR blob into :class:`ConfigEntry` rows.

    The file is a map of ``key -> [current_value, metadata]``. Metadata keys, per the
    reference's ``cborPrintMeta``: ``w`` writable, ``l`` low, ``h`` high, ``u`` unit,
    ``i`` initial, ``e`` enum options.

    BLE MTU truncation is expected and is *not* an error: the reference reports "N bytes
    remaining, possibly truncated by BLE MTU" and shows what it managed to decode. This
    function does the same — a partial decode returns the entries it got with
    ``truncated=True`` rather than raising.
    """
    if not data:
        return ConfigFileContents(entries=[], raw=data, decode_error="no data returned")

    try:
        decoded = cbor2.loads(data)
    except Exception as exc:  # noqa: BLE001 - any decode failure is reported, not raised
        # Salvage what we can rather than returning nothing. The reference decodes
        # incrementally (cborPrintValue, .ino lines 444-560) and prints every key it reached
        # before reporting "N bytes remaining, possibly truncated by BLE MTU" — so a
        # truncated read still answered the user's question.
        #
        # That matters concretely: the Venetian workflow's first step is to read
        # `Application`, which is the *first* key in the motor file. Discarding a partial
        # decode would turn "here is your answer, plus a warning" into an empty table.
        salvaged = _salvage_partial_map(data)
        return ConfigFileContents(
            entries=salvaged,
            raw=data,
            truncated=True,
            decode_error=(
                f"CBOR decode incomplete ({exc}). "
                + (f"Recovered the first {len(salvaged)} field(s) before the data ran out." if salvaged else "")
            ).strip(),
        )

    if not isinstance(decoded, dict):
        return ConfigFileContents(
            entries=[], raw=data, decode_error=f"expected a CBOR map at the top level, got {type(decoded).__name__}"
        )

    # The Somfy pattern is [value, metadata_map]; anything else is taken as a bare value,
    # which is what the reference's decoder falls back to.
    entries = [_build_entry(key, wrapped) for key, wrapped in decoded.items()]
    return ConfigFileContents(entries=entries, raw=data)


#: Confidence of the config-file subsystem as a whole. The sequence is recovered from the
#: APK and confirmed against one motor by the reference author; the read-path file-ID
#: ambiguity keeps it out of the TESTED tier.
CONFIG_FILE_CONFIDENCE = Confidence.REVERSE_ENGINEERED
