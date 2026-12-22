# Somfy Sonesse2 BLE Calibration Tool: technical notes

> The illustrated step-by-step guide for home users is in the [README](../README.md). This page keeps the technical background: why the tool exists, features and confidence labels, setup, macOS and Linux specifics, project layout and development.

A desktop app for configuring and recovering **Somfy Sonesse2 Zigbee** blind
motors over Bluetooth LE, using the computer's own radio. Tested on macOS; it should also run on Linux, but
nobody has tried it there with a real motor yet.

It is a port of the ESP32 serial-CLI tool in
[`somfy-sonesse2-ble-calib-tool-esp`](https://github.com/magik6k/somfy-sonesse2-ble-calib-tool-esp) — same protocol,
same capabilities, driven from a Qt GUI instead of a USB serial console and an ESP32.

## Why this exists

Sonesse2 Zigbee motors use the standard Zigbee Window Covering cluster, with a catch:
**the motor ignores every Zigbee movement command unless it has valid end limits
configured.** A motor in that state looks healthy — it stays on the network, answers
attribute reads, blinks its LED when you send it commands — and simply does not move.

The official recovery paths all need something most people do not have: the TaHoma Pro app
(gated behind a Somfy installer account), a Ysia Zigbee remote (~$80), or physical access
to a PROG button that is usually buried inside the blind tube.

The motors also expose a BLE GATT interface that accepts configuration after
authenticating with the PIN printed on the motor's label. That is what this app drives.

## What it does

- Scan, select, connect, disconnect
- Authenticate with the motor's label PIN
- Read device info: name, manufacturer, HW/SW revision, firmware, battery, Zigbee channel,
  PAN ID, EUI64, install code
- **Set the upper and lower end limits** — the core job
- Configure range (start / half / full), set rotation direction
- Movement: open, close and a percentage slider in the always-visible bottom bar, jog up/down
  with a step size, stop, go-to-position, slat orientation, tilt jog, venetian open/close
- Read and write the motor's internal CBOR config files — including `Application`, which
  decides whether a motor behaves as a Roller or a Venetian
- Leave the Zigbee network (needed for new motors, which ship as their own coordinator)
- Factory reset and delivery mode, behind a three-step confirmation
- Raw characteristic read/write by UUID prefix
- A live log panel showing every command sent and every response
- A Help menu with three walkthroughs

Roughly a third of the command surface is reverse-engineered rather than confirmed on
hardware. The app marks those operations **UNTESTED** or **EXPERIMENTAL**; anything without a
label has been run on a real motor. See [PROTOCOL.md](PROTOCOL.md) for the per-operation confidence table
and the line-by-line provenance of every byte sequence.

## Setup

To use the app, install it from [PyPI](https://pypi.org/project/somfy-calib/):

```bash
uv tool install somfy-calib     # or: pip install somfy-calib
```

To work on the code, install [uv](https://docs.astral.sh/uv/) and run this in the project folder. It
creates `.venv` with the exact versions in `uv.lock`, including the development tools:

```bash
make install
```

Requires Python 3.11+. uv downloads one if needed.

## Running

```bash
somfy-calib             # the installed app
uv run somfy-calib      # the code in this folder
```

Add `-v` for debug logging on stderr.

### macOS Bluetooth permission

The first launch triggers a system prompt asking to use Bluetooth. It must be granted, or
scanning silently returns nothing. If you dismissed it, re-enable the app under
**System Settings → Privacy & Security → Bluetooth**.

When running from a terminal, the permission attaches to the *terminal app* (Terminal,
iTerm, your IDE), not to `somfy-calib` — so it is that app you need to look for in the
list.

### Linux

Bluetooth goes through BlueZ, so its service must be running and the adapter switched on. If the
window does not open, install the libraries Qt needs. On Debian and Ubuntu:

```bash
sudo apt install libegl1 libxcb-cursor0 libxcb-icccm4 libxcb-keysyms1 libxkbcommon-x11-0
```

Linux shows real Bluetooth addresses, so there the manual entry field takes the EUI48 from the label.

## Quick start: making a dead motor move again

1. Find the **PIN** on the motor's label. It is a decimal number, not the Zigbee install
   code.
2. Make sure nothing else is connected to the motor over BLE — links are 1:1, so a phone or
   an ESPHome Bluetooth proxy will block the app.
3. Launch the app, go to **Connect**, press **Scan**, pick the motor, press **Connect**.
4. Type the PIN, press **Send PIN**, then press **Identify**. *The motor should jog.*
   If it does not, the PIN is wrong — nothing after this will work.
5. Go to **Calibrate**. If **Up** moves the blind down, pick the other **Direction** first.
   Then press **Start**.
6. Hold **Down** to where the blind should stop closing (step 100, then 10 for the last
   bit), press **Save bottom**.
7. Hold **Up** to where it should stop opening, press **Save top**. The blind moves a little by itself when both are saved.

The motor should now respond to Home Assistant / ZHA. The Help menu has the full version of
this, plus a separate walkthrough for getting a motor onto a Zigbee network in the first
place.

## macOS and MAC addresses

Motors that broadcast their label address (EUI48) show it in the scan list, which is how to
tell two motors with the same name apart.

The ESP32 tool targets motors by MAC address. **That is not possible on macOS.**
CoreBluetooth replaces peer MAC addresses with an opaque identifier that is unique to each
Mac, so the motor has to be picked from a scan.

Consequences:

- The device list is the primary way to select a motor. An **Only Somfy motors**
  filter is on by default and matches on the advertised name (`Somfy`, `Sonesse`) or a
  Somfy service UUID. Untick it if your motor advertises neither.
- The manual-entry field (under **Motor not appearing?**) also accepts a MAC, which works on
  Linux, but on a Mac the app warns that it cannot work.
- The remembered device identifier is only valid on the Mac that recorded it.
- The BLE MAC shown in Device Info is derived from the Zigbee EUI64 (by dropping the
  `FFFE` padding). It is there for cross-referencing with zigbee2mqtt or ZHA — it cannot be
  used to connect.

## PIN storage

The PIN field is **empty by default and the PIN is never hardcoded anywhere in the source.**

If "Remember this PIN on this computer" is ticked, which is the default, it is stored via `QSettings`, which means
the app's preferences plist on macOS and a file under `~/.config` on Linux — **in plain text**. A motor-label PIN is a low-value
secret and Keychain integration would be disproportionate, but you should know where it
lands. Untick the box before you send the PIN to keep it out of storage (this also removes one
saved earlier), or use **Forget stored PIN** to
clear it. The activity log hides the PIN, so a copied log is safe to share in that respect; it
still contains the motor's Bluetooth identifiers.

## Project layout

```
src/somfy_calib/
  protocol/          Pure protocol layer — no I/O, no Qt, no Bleak
    uuids.py           GATT UUIDs, the characteristic table, confidence grades
    commands.py        Command payload encoding
    config_files.py    WriteData framing + CBOR encode/decode
    device_info.py     Device-info parsing, EUI64 → BLE MAC
    scanning.py        Scan filtering, macOS address classification
  ble/               Async BLE, no Qt except in worker.py
    transport.py       Transport protocol + the Bleak implementation
    client.py          High-level motor client and operation sequencing
    worker.py          The asyncio ↔ Qt bridge (dedicated thread)
  gui/               PySide6 UI
    tokens.py          Design tokens (colours, spacing, type)
    style.py           Stylesheet generation, theming, font resolution
    icons.py           Icons drawn with QPainter — no asset files
    widgets.py         Reusable building blocks
    sections.py        The eight content sections
    logpanel.py        Activity log + inspector
    main_window.py     Window, wiring, task submission
    dialogs.py         Destructive-action confirmation, help viewer
    help_content.py    The Help menu walkthroughs
    settings.py        QSettings persistence
  app.py             Entry point
```

The protocol layer imports nothing from `ble` or `gui`, and `ble.client` imports no
Bluetooth library — so the entire protocol and sequencing surface is testable with a fake
transport and no hardware.

## Development

```bash
make format     # isort and black
make check      # isort, black, flake8 and mypy, without changing anything
make test       # the test suite, without opening windows
```

`make check` and `make test` must both pass before a change goes in. Every tool uses a line length
of 120. The settings are in `pyproject.toml`, except flake8's, which are in `.flake8` because
flake8 cannot read `pyproject.toml`. For coverage, run `uv run pytest --cov`.

### Tests

The suite covers the protocol layer against byte sequences derived from the reference
implementation, and drives the client end-to-end through a fake transport
(`tests/conftest.py`) so no Bluetooth adapter is needed. Tests name the reference function
or README line each expectation comes from, so a future change that "fixes" a deliberate
quirk — like the config-file close-command asymmetry — fails loudly instead of silently
diverging.

### Releasing a version

The version lives in `pyproject.toml`; the window title and Help > About read it from there. Raise it,
commit, then push a matching tag:

```bash
uv version --bump minor        # or patch, or major
git commit -am "Release 0.2.0"
git tag v0.2.0
git push origin main v0.2.0
```

The first release needs no version change: once the tests on `main` are green, tag it `v0.1.0`.

Every push to `main` and every pull request runs the checks and tests (`.github/workflows/ci.yml`).
The tag starts `.github/workflows/release.yml`, which runs them again, builds the package,
uploads it to PyPI and then lists it under Releases on GitHub, with the changes since the last
version. It stops before uploading if the tag and the version differ. PyPI never
accepts the same version twice, so a mistake needs a new version number.

This needs a one-time setup, and no password or token is stored on GitHub. For the
first release, sign in to PyPI, open **Publishing** in the account sidebar and add a pending GitHub
publisher. This does not reserve the name; the first upload does.

| Field | Value |
|---|---|
| PyPI project name | `somfy-calib` |
| Owner | `turlucode` |
| Repository name | `ha-ble-somfy-calib-tool` |
| Workflow name | `release.yml` |
| Environment name | `pypi` |

## Documents

- **[PROTOCOL.md](PROTOCOL.md)** — the extracted BLE protocol, with a confidence rating
  and source citation for every operation, and the places where the reference contradicts
  itself.
- **[DESIGN.md](DESIGN.md)** — the two UI directions explored, why one was chosen, and
  the reasoning behind the asyncio/Qt bridge, the theming approach and the destructive-action
  gating.

## Credits

The BLE protocol was reverse-engineered by
[mrmelair](https://mrmelair.com/2024/07/10/hacking-the-somfy-sonesse2-zigbee-motors/) by
decompiling the TaHoma Pro Android app, and implemented in the
[ESP32 tool](https://github.com/magik6k/somfy-sonesse2-ble-calib-tool-esp) by magik6k (MIT licensed) that this
app is ported from. Nothing about the protocol here was invented.

## License

MIT
