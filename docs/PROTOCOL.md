# Somfy Sonesse2 BLE Protocol

Everything in this document was extracted from the reference implementation in
[`somfy-sonesse2-ble-calib-tool-esp`](https://github.com/magik6k/somfy-sonesse2-ble-calib-tool-esp) (`somfy-ble-cli/somfy-ble-cli.ino` and its
`README.md`). Nothing here is invented. Where the reference itself is uncertain, that
uncertainty is carried forward verbatim into this document, into the code, and into the
GUI.

The reference in turn credits the original reverse engineering to
[mrmelair](https://mrmelair.com/2024/07/10/hacking-the-somfy-sonesse2-zigbee-motors/),
who decompiled the TaHoma Pro Android app.

## Confidence scale

The reference uses a star scale. This port maps it to two user-facing tiers plus an
internal grade, because "★ vs ?" is not a distinction a user can act on:

| Reference | This port (`Confidence` enum) | UI badge | Meaning |
|-----------|-------------------------------|----------|---------|
| ★★★ | `TESTED` | **TESTED** | Exercised against a real motor by the reference author |
| ★★ | `REVERSE_ENGINEERED` | **UNTESTED** | Recovered from the TaHoma Pro APK; nobody has reported seeing it work |
| ★ | `GUESSED` | **EXPERIMENTAL** | Inferred from context/pattern only |
| ? | `UNKNOWN` | **EXPERIMENTAL** | Characteristic exists; purpose unknown |

**Three tiers, not two — and the middle one matters most.** An earlier version of this port
collapsed the top two into a single "VERIFIED" badge. That was wrong. The reference's own
legends read `★★ = RE'd by mrmelair` (`.ino` line 136) and `** = confirmed by reverse
engineering` (README line 49); neither claims hardware. `★★` means *someone read the APK*.

Displaying that as VERIFIED overstated the evidence for **set end limit** and **set
direction** — the two operations this tool exists for — as well as factory reset, delivery
mode and configure range, three of which are irreversible. Those are now labelled
**UNTESTED**, which is what they are.

## Base UUID

All Somfy-custom characteristics share one 128-bit base, varying only in the first 32
bits:

```
XXXXXXXX-cad9-46c6-a2ea-2ca16d57b4a5
```

The reference addresses characteristics by their 8-hex-digit prefix and expands them with
this suffix (`cmdWriteRaw`, line 1440). This port does the same via
`somfy_calib.protocol.somfy_uuid()`.

Services are grouped by the high 16 bits of the prefix:

| Service UUID prefix | Group |
|---------------------|-------|
| `00000000` | Operational commands |
| `00010000` | Configuration / calibration |
| `00020000` | Network / Zigbee |
| `00040000` | Config files (WriteData/CBOR) |

Standard Bluetooth SIG services are also present and used: Generic Access (`1800`),
Device Information (`180a`), Battery Service (`180f`).

## Characteristic map

### Service `00000000` — Operational

| Prefix | Name | Access | Payload | Confidence |
|--------|------|--------|---------|:----------:|
| `00000001` | Identify (jog to identify) | write | `01` | TESTED |
| `00000002` | unknown | write | 0 bytes | UNKNOWN |
| `00000003` | unknown status flag | read | reads `0x00` | GUESSED |
| `00000004` | unknown position/counter | read | 2-byte LE uint | GUESSED |
| `00000005` | Go-to position (lift) | write | u16 LE, `0`=open … `32767`=closed | TESTED |
| `00000006` | Stop | write | `01` | TESTED |
| `00000007` | Tilt position/state | read | 1 byte on venetian | GUESSED |
| `00000008` | Go-to slat orientation | write | u16 LE, `pct * 32767 / 100` | **GUESSED** |
| `00000009` | Read slat orientation / tilt position | read | raw bytes | **GUESSED** |
| `0000000a` | Delivery mode | write | `01` | REVERSE_ENGINEERED |
| `0000000b` | **Authenticate** | write | PIN as 3-byte LE uint | TESTED |
| `0000000d` | Open (venetian only) | write | `01` | REVERSE_ENGINEERED |
| `0000000e` | Close (venetian only) | write | `01` | REVERSE_ENGINEERED |

Note on `00000008` / `00000009`: the `.ino` header comments (lines 26–27) name these
`ORIENTATION` (go-to slat orientation) and `TILT_POS` (read tilt), and the code uses them
that way (`cmdOrient`, `cmdTiltRead`). The `somfyLabels[]` table further down the same
file (lines 1173–1174) instead labels them `?tilt_open` / `?tilt_close`. **The reference
contradicts itself here.** This port follows the executable code, not the label table.

Both are graded **GUESSED**, deliberately. Following the code is a judgement call, not
knowledge — and a characteristic whose own source makes two incompatible claims about it
cannot honestly be shown to the user as VERIFIED. If the label table is right, `orient`
writes a scaled 16-bit value to an endpoint that expects a boolean. The README table (lines
60–62) sides with the label table, so two of the three places the reference describes this
characteristic disagree with the one we followed.

Expected symptom if we chose wrong: the slats slam fully open regardless of the percentage
requested, or nothing happens at all.

### Service `00010000` — Configuration / calibration

| Prefix | Name | Access | Payload | Confidence |
|--------|------|--------|---------|:----------:|
| `00010001` | **Factory reset** | write | `01` | REVERSE_ENGINEERED |
| `00010002` | Firmware version | read | ASCII string | REVERSE_ENGINEERED |
| `00010005` | Set direction | write | `00`=CCW, `01`=CW | REVERSE_ENGINEERED |
| `00010007` | **Set end limit (lift)** | write | `00`=upper, `01`=lower | REVERSE_ENGINEERED |
| `00010008` | Move down (lift) | write | u16 LE step, 1–500 | TESTED |
| `00010009` | Move up (lift) | write | u16 LE step, 1–500 | TESTED |
| `0001000a` | Tilt limit / config | read | reads `0x01` on venetian | GUESSED |
| `0001000b` | **Configure range** | write | 2 bytes, see below | REVERSE_ENGINEERED |

#### Configure range payloads

From `cmdConfigRange` (`.ino` lines 1380–1389). Note the byte order in the source: the
payload is built as `data[0], data[1]` and written in that order.

| Mode | Bytes on the wire |
|------|-------------------|
| Start | `00 00` |
| Full  | `00 01` |
| Half  | `00 02` |

The README (line 78) documents the same mapping. This is the sequence the TaHoma Pro app
uses for its validation action:

```
SomfyConfigureRangeStart -> ConfigureRangeStart -> 0001000B: 00 00
SomfyConfigureRange      -> ConfigureRangeFull  -> 0001000B: 00 01
```

#### Movement payloads

Two forms exist. Both are written to the same characteristics (`00010008` down,
`00010009` up).

**Simple form** (2 bytes) — `cmdMoveUp` / `cmdMoveDown`, lines 1302–1318. Confidence:
TESTED.

```
[step_lo] [step_hi]        step clamped to 1..500
```

**Dimensioned form** (5 bytes) — `cmdMoveDimension`, lines 1320–1338. Confidence:
GUESSED (the field layout comes from the APK, but the reference never confirms it moves a
motor; the README explicitly offers a fallback raw write if it does nothing).

```
[step_lo] [step_hi] [release] [dimension] [speed_mode]
```

| Field | Values |
|-------|--------|
| `dimension` | `0` = main/lift, `1` = secondary/tilt, `2` = both |
| `speed_mode` | `2` = nominal, `4` = quiet, `5` = very high speed |
| `release` | app default `0`; `2` = explicit dimension+mode release |

The reference's `tilt-up` / `tilt-down` use `dimension=1`, `release=0`, `speed_mode=2`.
Its documented fallback is `release=2` (README lines 435–440), which this port exposes as
a selectable release mode.

### Service `00020000` — Network / Zigbee

| Prefix | Name | Access | Payload | Confidence |
|--------|------|--------|---------|:----------:|
| `00020001` | **Leave Zigbee network** | write | `01` | TESTED |
| `00020002` | Zigbee channel | read | 1 byte | REVERSE_ENGINEERED |
| `00020003` | PAN ID / network address | read | 2 bytes LE | GUESSED |
| `00020004` | Zigbee role / network type | read | 1 byte | GUESSED |
| `00020005` | Zigbee EUI64 | read | 8 bytes, little-endian | REVERSE_ENGINEERED |
| `00020006` | Install code | read | 18 bytes | GUESSED |
| `00020007` | unknown | write | — | UNKNOWN |
| `00020008` | unknown | write | — | UNKNOWN |

#### EUI64 and the derived BLE MAC

`cmdInfo` (lines 1114–1133) reads 8 bytes little-endian and prints them reversed. It then
derives the BLE MAC by dropping the `FFFE` bytes that sit in the middle of the EUI64:

```
EUI64 (display order): 4C C2 06 FF FE AA BB CC
BLE MAC:               4C:C2:06:AA:BB:CC
```

In buffer-index terms the reference formats bytes `7,6,5,2,1,0`. This is reproduced
exactly in `parse_eui64()`.

On macOS this MAC is informational only — CoreBluetooth never exposes peer MAC addresses,
so it cannot be used to target a connection. See "macOS constraint" below.

### Service `00040000` — Config files (WriteData / CBOR)

| Prefix | Name | Access | Notes | Confidence |
|--------|------|--------|-------|:----------:|
| `00040001` | WriteData command channel | read/write | command byte + payload | REVERSE_ENGINEERED |
| `00040002` | unknown | read | reads empty | UNKNOWN |
| `00040003` | File status | read | 2 bytes | GUESSED |

## Authentication

From `processCommand`, `auth` branch (lines 1682–1693):

1. Parse the PIN as a **decimal integer** (`pinCode.toInt()`).
2. Encode as a **3-byte little-endian** unsigned integer.
3. Write those 3 bytes to `0000000b`.

```
PIN 123456 (0x01E240)  ->  40 E2 01
```

There is **no challenge/response, no nonce, no encryption** — it is a plain PIN write.
The motor does not return an auth result. The reference sets its `authenticated` flag
purely on the write succeeding and tells the user to run `identify` to confirm
(`"Auth sent! Use 'identify' to verify."`).

This port mirrors that honestly: after a successful auth write the state becomes
`AUTHENTICATED (unconfirmed)`, and the state only shows as confirmed once the user runs
Identify and reports the motor jogged. Since a 3-byte PIN is capped at 16,777,215, PIN
values are validated against `0 <= pin <= 0xFFFFFF`.

Confidence: **TESTED**.

## Writes: with-response vs without-response

`bleWriteFlexible` (lines 223–253) writes **with response first, falling back to without
response** on failure. The comment explains why: "Some Somfy endpoints error on the
implicit read that write-with-response triggers."

`bleWriteNoResp` exists for the WriteData path, with the comment that write-with-response
"consumes the read buffer (the BLE response read eats the queued config data)". In
practice the shipped config state machine calls `bleWriteFlexible` anyway — the
no-response helper is defined but unused. This port implements the flexible
with-response-then-without-response fallback as the default and notes the discrepancy.

## Config file protocol (CBOR over WriteData)

### File IDs

| Name | ID | Contents |
|------|----|----------|
| `motor` | `0x00C4` | Application, LiftRange, TiltRange, ReversedDirection, NominalSpeed, ramps, intermediate positions |
| `radio` | `0x00C3` | DeviceName, EndProduct, ZigbeeTxPower, BleTxPower, StepLiftConversion, StepTiltConversion |
| `type`  | `0x00D2` | Firmware/hardware info (read-only) |
| `hmi`   | `0x00C2` | HMI config (often empty) |

File IDs go on the wire **little-endian**: `0x00C4` is sent as `C4 00`.

### Operation bytes

```
0x00 OPEN    0x01 SIZE    0x02 WRITE    0x03 READ    0x04 CLOSE
```

Open modes: `0x00` = read, `0x01` = write.

### Read sequence — what the reference actually does

The `.ino` contains a documented protocol (comment block, lines 588–596) and a *different*
shipped implementation. The comment says:

```
OPEN_FILE:  [00] [id_hi] [id_lo] [mode]
SIZE:       [01]
WRITE:      [02] [cbor...]      (no fileId)
READ:       [03]                (no fileId)
CLOSE_FILE: [04]                (no fileId)
```

But `configFileReadAsync` (lines 804–826) queues these literal commands, and the README
(lines 120–124) confirms this is the form that works on real hardware:

```
write 00040001 00 <lo> <hi> 00     OPEN for read,  e.g. 00 C4 00 00
write 00040001 03 <lo> <hi>        READ + file ID, e.g. 03 C4 00
read  00040001                     fetch the CBOR payload
write 00040001 04 <lo> <hi>        CLOSE + file ID, e.g. 04 C4 00
```

Each step is spaced by `CMD_QUEUE_DELAY_MS = 1800` ms. The reference is emphatic that the
motor needs "human-scale spacing between file commands" — this is not an artifact of the
ESP32 stack alone, so **this port keeps the 1.8 s inter-step delay**.

`README.md` line 122 states reads "currently work reliably with `READ + file ID`". This
port implements the file-ID form as the default and keeps the no-file-ID variant available
as a fallback.

Confidence: **REVERSE_ENGINEERED** for the sequence, with the file-ID-vs-no-file-ID
ambiguity flagged in code.

### Write sequence

From `configFileWriteAsync` + the `CFG_WRITE_*` states (lines 692–728):

```
1. OPEN for write:   00 <lo> <hi> 01
2. WRITE:            02 <cbor bytes...>       (no file ID — per TaHoma Pro)
3. CLOSE:            04                        (no file ID on this path)
4. poll FileStatus (00040003) until 05 00 or 05 64, up to 5 attempts, 500 ms apart
```

Note the asymmetry, which is present in the reference: the read path sends CLOSE **with**
the file ID, the write path sends CLOSE **without** it. This port reproduces it rather
than "fixing" it.

Success codes `0x05 0x00` and `0x05 0x64` come from the TaHoma Pro app
(`pollFileStatus`, lines 573–586). A non-confirming status is reported as "may still have
worked" — the reference does not treat it as a hard failure.

After a successful write the reference tells the user to **power-cycle the motor** for
changes to take effect.

### CBOR value encoding for writes

`cmdConfigSet` (lines 888–1001) builds a one-entry map whose value is wrapped in a
**one-element array** — this wrapping is what TaHoma Pro does:

```
{"Application": ["Venetian"]}
```

Byte-level, for `Application = Venetian`:

```
A1                              map(1)
6B 41 70 70 6C 69 63 61 74 69 6F 6E     text(11) "Application"
81                              array(1)
68 56 65 6E 65 74 69 61 6E      text(8) "Venetian"
```

Value type detection in the reference: `true`/`false`/`null` → CBOR simple values
(`0xF5`/`0xF4`/`0xF6`); all-digit strings → unsigned int; anything else → text string.
This port keeps that exact rule so a value typed as `123` is written as a number, not a
string.

### CBOR structure of config files

Values are stored as `[current_value, metadata_map]`. The metadata keys the reference
decoder understands (`cborPrintMeta`, lines 346–441):

| Key | Meaning |
|-----|---------|
| `w` | writable (bool) |
| `l` | low bound |
| `h` | high bound |
| `u` | unit (text) |
| `i` | initial/default value |
| `e` | array of enum options |

Example decoded `motor` file:

```
Application: "Roller" (writable)
       enum: Roller, Venetian, Zebra, Sheer
LiftRange: 4635 (writable, 480-48000 pulse)
ReversedDirection: false (writable)
IntermediatePositionsLift: [16 items]
```

`Application` controls whether the motor behaves as `Roller`, `Venetian`, `Zebra` or
`Sheer`. A venetian motor shipped as `Roller` has tilt disabled entirely. Changing
`Application` **resets `LiftRange`/`TiltRange` to null**, requiring recalibration.

The reference reports "N bytes remaining, possibly truncated by BLE MTU" when a config
file does not fully decode. **That truncation is most likely an ESP32 artefact rather than
something this port will hit.** CoreBluetooth's `readValueForCharacteristic:` performs ATT
Read Blob transparently, returning values up to 512 bytes, and Bleak does no slicing on
top — whereas the reference is bounded by its own `CFG_BUF_SIZE` of 600 bytes and the
ESP32 stack's MTU handling.

This port therefore keeps graceful truncation handling as a fallback and reports it the
same way, but does not present it as the expected outcome.

macOS negotiates the ATT MTU itself and offers **no way to request a larger one** — Bleak
exposes no such control on this backend. It does expose the negotiated *result*, via
`BleakClient.mtu_size`, which this port reads after connecting and writes to the log. That
number is the first thing worth knowing if a config read ever does come back short.

*(Not verified on hardware: the claim that CoreBluetooth's transparent long read makes
truncation a non-issue here is derived from CoreBluetooth semantics and from the absence
of slicing in Bleak's backend, not from a measurement against a motor.)*

## Device info reads

`cmdInfo` (lines 1019–1154) reads, in order:

| UUID | Field |
|------|-------|
| `00002a00` | Device Name |
| `00002a27` | HW Revision |
| `00002a28` | SW Revision |
| `00002a29` | Manufacturer Name |
| `00002a50` | PnP ID (hex) |
| `00002a19` | Battery Level (%) |
| `00002a1a` | Battery Power State (hex) |
| `00020002` | Zigbee channel |
| `00020003` | Zigbee PAN ID (u16 LE) |
| `00020005` | Zigbee EUI64 (8 bytes LE) + derived BLE MAC |
| `00020006` | Install code (hex) |
| `00010002` | Firmware release string |

Every read is best-effort: a failure yields no value rather than aborting the sweep.

## Danger-zone operations

| Operation | Characteristic | Payload | Effect | Confidence |
|-----------|----------------|---------|--------|:----------:|
| Factory reset | `00010001` | `01` | Erases limits, network, direction, speed. Motor enters programming mode for 3 min (LED blinks amber) and attempts to join a Zigbee network. | REVERSE_ENGINEERED |
| Leave network | `00020001` | `01` | Motor leaves its Zigbee network and attempts to rejoin. Required for new motors, which ship as their own coordinator. | TESTED |
| Delivery mode | `0000000a` | `01` | Motor switches off until a physical button press. | REVERSE_ENGINEERED |

The reference gates factory reset and leave-network behind typing a literal confirmation
word (`yes-reset`, `yes-leave`). This port replaces that with a checkbox plus a modal
dialog.

Delivery mode is arguably the most dangerous of the three in practice — if the motor's
button is inaccessible inside the blind tube, the motor is bricked until it can be
reached. It is grouped with the destructive actions in this port even though the
reference lists it as merely a "danger zone" command.

## Zigbee side of the story (context, not BLE)

The reference documents these for completeness; they are **not BLE operations** and this
port only shows them as copyable reference text in the Help menu.

- `configStatus` = attribute 7 on cluster 258 (WindowCovering). Bit 0 = operational.
  A motor with no limits reads bit 0 = 0 and silently ignores all movement commands.
- `windowCoveringType` = attribute 0. `0` = Roller, `8` = Tilt Blind Lift+Tilt (Venetian).
- `windowCoveringMode` = attribute 23. Writing `2` enables calibration mode, `0` disables.

## macOS constraint

The reference targets a motor by its BLE MAC address (`BLEAddress addr(targetAddr)`).
**This is not possible on macOS.** CoreBluetooth replaces peer MAC addresses with an
opaque per-host, per-device `NSUUID`, so Bleak's `BLEDevice.address` on macOS is that
UUID, not a MAC.

Consequences on macOS (on Linux the address is the real MAC, so none of these apply):

- Devices must be selected from a live scan, not typed as a MAC.
- The address persisted by QSettings is a CoreBluetooth UUID, valid only on that Mac.
- The manual-entry field accepts either form; a MAC-shaped entry is forwarded, but
  the UI warns that macOS will most likely reject it.
- The BLE MAC derived from EUI64 is displayed for cross-referencing with zigbee2mqtt/ZHA,
  explicitly labelled as not usable for connecting.

Somfy motors advertise names such as `Sonesse2 40 Zigbee`. The "likely Somfy motors"
filter matches on name substrings (`somfy`, `sonesse`) or the presence of any of the four
Somfy service UUIDs in the advertisement. The reference performs no filtering at all —
this filter is an addition, and it is defeatable with a checkbox for exactly that reason.

## A caveat about the whole confidence scale

The tiers describe **what the reference author believed**, not what anyone has observed.
`TESTED` means *they* exercised it; `REVERSE_ENGINEERED` means it came out of the TaHoma Pro
APK and was never hardware-confirmed even by them.

This matters for the two operations this tool exists for: **`set_limit` and `set_direction`
are both `REVERSE_ENGINEERED`**, so the core function of the app rests on decompiled
behaviour that the reference author did not confirm against a motor either. Nothing in this
port has touched hardware at all.

## Summary confidence table

| Operation | Confidence | Notes |
|-----------|:----------:|-------|
| Connect / discover services | TESTED | |
| Authenticate with PIN | TESTED | No result returned; verify with Identify |
| Identify (jog) | TESTED | The canonical auth check |
| Move up / down (simple 2-byte) | TESTED | |
| Stop | TESTED | |
| Go to position | TESTED | |
| Leave Zigbee network | TESTED | |
| Read device info (standard GATT) | TESTED | |
| Set upper / lower limit | REVERSE_ENGINEERED | Core purpose of this tool |
| Configure range start/half/full | REVERSE_ENGINEERED | |
| Set direction CW/CCW | REVERSE_ENGINEERED | |
| Factory reset | REVERSE_ENGINEERED | |
| Delivery mode | REVERSE_ENGINEERED | |
| Firmware version read | REVERSE_ENGINEERED | |
| Zigbee channel / EUI64 read | REVERSE_ENGINEERED | |
| Config file read (CBOR) | REVERSE_ENGINEERED | Reference doc and code disagree on file-ID inclusion |
| Config file write (CBOR) | REVERSE_ENGINEERED | Reference warns status may not confirm |
| **Go-to slat orientation** | **GUESSED** | Reference contradicts itself on `00000008` |
| **Read tilt position** | **GUESSED** | Reference contradicts itself on `00000009` |
| Open / close (venetian) | REVERSE_ENGINEERED | Not present on all motors |
| **Dimensioned move (tilt jog)** | **GUESSED** | Layout from APK; never confirmed to move a motor |
| **Zigbee PAN ID / role / install code** | **GUESSED** | Byte layout assumed |
| **Tilt limit `0001000a`** | **GUESSED** | Purpose unknown |
| **Raw read/write** | n/a | Escape hatch; user assumes all risk |
