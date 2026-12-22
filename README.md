<img src="docs/images/hero.svg" width="720" alt="The app sets the blind's limits over Bluetooth, then the blind moves from Home Assistant">

# Somfy Sonesse2 BLE Calibration Tool

A desktop app that sets the **top and bottom limits** of Somfy Sonesse2 Zigbee blinds over Bluetooth, so they work in Home Assistant.

A new motor looks healthy but **ignores every Zigbee move command until its two limits are set**. This guide gets you from a motor in a box to a blind that moves. Not every motor needs every chapter: if the limits are already set, skip to Chapter 3.

**[Install](#install)** · **[Tested with](#tested-with)** · **[Find the sticker](#before-you-start-find-the-sticker)** · **[1. Connect](#chapter-1-connect-to-a-new-motor)** · **[2. Set the limits](#chapter-2-set-the-limits-calibrate)** · **[3. Home Assistant](#chapter-3-zigbee-so-home-assistant-finds-it)** · **[Troubleshooting](#troubleshooting)** · **[Printable PDF](docs/guide.pdf)**

<img src="docs/images/app-window.png" width="720" alt="The app on its Calibrate page, showing a picture of the blind and the next button to press">

## Install

You need a computer with Bluetooth. The app is on [PyPI](https://pypi.org/project/somfy-calib/), so you can install it from Terminal in one of two ways.

**With [uv](https://docs.astral.sh/uv/getting-started/installation/)** (recommended; it also gets Python for you if needed):

```bash
uv tool install somfy-calib
```

**With pip**, if you already have Python 3.11 or newer:

```bash
pip install somfy-calib
```

Then start the app:

```bash
somfy-calib
```

To update later, run `uv tool upgrade somfy-calib` or `pip install --upgrade somfy-calib`. If pip says *externally managed environment*, use uv instead. More options are in [docs/TECHNICAL.md](docs/TECHNICAL.md).

## Tested with

**Tested on macOS. It should also run on Linux, but nobody has tried it there with a real motor yet.** Bluetooth behaves differently on each system, so please treat Linux as an experiment.

| Motor | Computer | Connect and PIN | Set limits | Open / Close | Home Assistant |
|---|---|---|---|---|---|
| Sonesse2 28 Zigbee Li-ion | macOS 27 | Works | Works | Works | Works |
| Any motor | Linux | Not tested yet | Not tested yet | Not tested yet | Not tested yet |

**Did you try another motor or computer? [Tell us how it went](https://github.com/turlucode/ha-ble-somfy-calib-tool/issues/new?template=tested-motor.yml)**, even if it failed, and we will add it here. Never post your PIN, install code or a photo of the label.

## Before you start: find the sticker

<img src="docs/images/sticker.svg" width="720" alt="A motor label showing EUI48 and Pin Code highlighted, and EUI64 and Install Code not highlighted">

Your motor has a label with four codes. **Write them down or take a photo.** Two of them matter:

| Code | What it is | Used for |
|---|---|---|
| **EUI48** | The motor's Bluetooth ID | Picking the right motor in the app's scan list |
| **Pin Code** | The motor's PIN | Signing in to the motor |
| EUI64 | Zigbee address | Not needed for these steps |
| Install Code | Zigbee install code | Not needed here. **It is not the PIN.** |

<img src="docs/images/where.svg" width="720" alt="Four places the label may be: on the blind's bottom bar, on the motor once the tube is removed, on the packaging, or in an email from the supplier">

The label may be on the **bottom bar** of the blind (a sticker), on the **motor** (visible once the motor tube is removed), on the **packaging**, or in an **email from the supplier**.

The app shows the EUI48 with colons (like `4C:C2:06:AA:BB:CC`). The label may print it without them. The letters and digits are the same.

## Chapter 1: Connect to a new motor

### 1. Open the app

<img src="docs/images/c1-1-open.svg" width="720" alt="The app window with an Open the app button">

Install it (see Install above), then start it with `somfy-calib`.

### 2. Allow Bluetooth

<img src="docs/images/c1-2-permission.svg" width="720" alt="A macOS dialog asking to allow Bluetooth, with Allow highlighted">

**On a Mac**, click **Allow** when macOS asks. If you missed it: System Settings > Privacy & Security > Bluetooth. If you started the app from a terminal, switch on the **terminal app**, not `somfy-calib`. Without permission the scan finds nothing.

### 3. Scan

<img src="docs/images/c1-3-scan.svg" width="720" alt="Press Scan; a list of motors appears with the EUI48 under each name">

Stand near the blind and press **Scan**. Leave *Only Somfy motors* ticked. Motor not in the list? See *Something went wrong* below.

<details>
<summary>See it in the app</summary>
<br>

<img src="docs/images/app-scan.png" width="560" alt="Screenshot: Scan">

</details>

### 4. Pick your motor

<img src="docs/images/c1-4-match.svg" width="720" alt="The EUI48 on the sticker matches one entry in the list">

Pick the motor whose code **matches the sticker's EUI48**, then press **Connect**. Two motors can share a name; the code is what tells them apart.

### 5. Send the PIN

<img src="docs/images/c1-5-pin.svg" width="720" alt="Press Connect, then type the PIN and press Send PIN">

Type the number next to *Pin Code* on the sticker (not the long install code) and press **Send PIN**. **Then nothing visible happens. That is normal:** the motor never replies to a PIN. Go straight to the next step.

<details>
<summary>See it in the app</summary>
<br>

<img src="docs/images/app-pin.png" width="560" alt="Screenshot: Send the PIN">
<img src="docs/images/app-pin-sent.png" width="560" alt="Screenshot: Send the PIN">

</details>

### 6. Identify

<img src="docs/images/c1-6-identify.svg" width="720" alt="Press Identify and watch the blind jog briefly">

Press **Identify: make it jog** and watch the blind. **The blind moving is the success signal.** It should jog briefly.

<details>
<summary>See it in the app</summary>
<br>

<img src="docs/images/app-identify.png" width="560" alt="Screenshot: Identify">

</details>

### 7. Confirm

<img src="docs/images/c1-7-confirm.svg" width="720" alt="Press Yes, the motor jogged; the app asks what you want to do next">

It jogged? Press **Yes, the motor jogged**. The app then asks *What do you want to do?*: **Set the limits**, **Add to Home Assistant** or **See motor details**. **Limits already set? Skip Chapter 2.**

<details>
<summary>See it in the app</summary>
<br>

<img src="docs/images/app-next.png" width="560" alt="Screenshot: Confirm">

</details>

### Something went wrong?

<img src="docs/images/c1-help.svg" width="720" alt="Three problems: the wrong blind moved, nothing moved, the motor is not in the list">

- **The wrong blind moved:** press Disconnect, pick the other motor.
- **Nothing moved:** the PIN is probably wrong. Check it, type it again, press Send PIN, then Identify again.
- **The motor is not in the list:** it does not advertise Bluetooth all the time. **Press PROG briefly** on the motor head (see [the button on the motor](#good-to-know-the-button-on-the-motor-prog)). **Do not hold it:** a long hold erases the limits. Or switch the motor's power off and on and scan again straight away. Move closer. Make sure nothing else holds the connection: phones, the TaHoma app and ESPHome Bluetooth proxies can block it, because a motor talks to one device at a time. Untick *Only Somfy motors* if it still does not show.

> [!NOTE]
> **Do I need the PIN?**
>
> **Always use it.** On one real motor, with **no PIN sent**, the app could still read the battery level, the manufacturer, and the hardware and software revision. It was refused the firmware version and the Zigbee details ("Read Not Permitted"). So at least some functions are protected.
>
> Whether moving the blind and setting limits need the PIN has **not been tested**. The motor never says whether a PIN was right, so let the jog after Identify be your proof.

## Chapter 2: Set the limits (calibrate)

Only needed for a new blind, or one that stops in the wrong place. **Limits already set? Skip to Chapter 3.** Open **Calibrate** in the left list. The app shows one step at a time.

### 1. Start

<img src="docs/images/c2-1-start.svg" width="720" alt="Press Start">

Press **Start**. Without it the motor does not keep what you save.

<details>
<summary>See it in the app</summary>
<br>

<img src="docs/images/app-calibrate-step1.png" width="560" alt="Screenshot: Start">

</details>

### 2. Lower the blind

<img src="docs/images/c2-2-down.svg" width="720" alt="Hold Down until the blind is where it should stop when closing">

Hold **Down** in the bottom bar until the blind is where it should stop. Use step 100 to cover ground, then about 10 and tap.

<details>
<summary>See it in the app</summary>
<br>

<img src="docs/images/app-jogbar.png" width="560" alt="Screenshot: Lower the blind">

</details>

### 3. Save the bottom

<img src="docs/images/c2-3-lower.svg" width="720" alt="Press Save bottom">

Press **Save bottom**.

<details>
<summary>See it in the app</summary>
<br>

<img src="docs/images/app-calibrate-step2.png" width="560" alt="Screenshot: Save the bottom">

</details>

### 4. Raise the blind

<img src="docs/images/c2-4-up.svg" width="720" alt="Hold Up until the blind is where it should stop when opening">

Hold **Up** until the blind is where it should stop.

<details>
<summary>See it in the app</summary>
<br>

<img src="docs/images/app-calibrate-step3.png" width="560" alt="Screenshot: Raise the blind">

</details>

### 5. Save the top

<img src="docs/images/c2-5-upper.svg" width="720" alt="Press Save top; the blind moves a little by itself">

Press **Save top**. The blind moves a little by itself: both stops are saved. It did not move? Press **Start again**.

<details>
<summary>See it in the app</summary>
<br>

<img src="docs/images/app-calibrate-step4.png" width="560" alt="Screenshot: Save the top">

</details>

### 6. Done. Try it

<img src="docs/images/c2-7-test.svg" width="720" alt="Test with Open, Close and the position slider in the bottom bar">

There is **no command to stop or finish**. Try **Open**, **Close** and the Position slider.

<details>
<summary>See it in the app</summary>
<br>

<img src="docs/images/app-calibrate-step5.png" width="560" alt="Screenshot: Done. Try it">

</details>

<img src="docs/images/c2-order.svg" width="720" alt="Right order: start, bottom, top. Saving the top first fails silently">

- **Up moves the blind down?** Pick the other **Direction** on the Calibrate page before you save the stops.
- **Only want a new top?** Press **Close**, then **Start**, then **Save bottom** straight away. Now set the new top.
- **Only want a new bottom?** Set it, then go back up to the old top and save that too. Saving a single end on its own has not been shown to work.

## Good to know: the button on the motor (PROG)

The motor head has one button, **PROG**, next to a small light. How long you hold it decides what it does. **Watch the blind, not the clock:** Somfy gives no times in seconds.

<img src="docs/images/prog.svg" width="720" alt="Three presses of the PROG button: brief press wakes Bluetooth, hold until one move starts pairing mode, keep holding until three moves erases everything">

- **Press briefly: wake up, for Bluetooth.** The blind moves up and down once and the light is green for 2 seconds. Now press **Scan** in the app. If the motor has no limits or is not paired, it also becomes ready to pair for 3 minutes and the light blinks orange.
- **Hold until it moves once: pairing mode.** Hold PROG until the blind moves up and down **once** and the light blinks orange, then **let go**. It stays in pairing mode for 3 minutes. Somfy describes this for its own remotes and app; it is **not tested** with Home Assistant.

> [!CAUTION]
> **Keep holding until it moves three times and everything is erased.** Limits, paired remotes and settings are all gone, and you have to set the limits again. Let go after the first movement.

> [!NOTE]
> **Where this comes from.** The presses, lights and movements are from Somfy's manual for the Sonesse2 28 Zigbee Li-ion (5178497A); other models may differ. The manual describes pairing with Somfy's own remotes and app, not Home Assistant, and it does not say which press turns on Bluetooth. To join Home Assistant, use **Leave network** in the app (Chapter 3).

## Chapter 3: Zigbee, so Home Assistant finds it

A new motor runs **its own Zigbee network** and will not join yours until told to leave it.

### 1. Open pairing first

<img src="docs/images/c3-1-pairing.svg" width="720" alt="In Home Assistant, open pairing: Add device for ZHA, or Permit join for zigbee2mqtt">

ZHA: Settings > Devices & Services > Zigbee Home Automation > *Add device*. zigbee2mqtt: *Permit join*. Leave it open.

### 2. Make the motor leave its own network

<img src="docs/images/c3-2-ab.svg" width="720" alt="Press Leave network in the app. The PROG button is an untested alternative">

**A. From the app (tested).** Open **Zigbee**, tick the box, press **Leave network...**, type `yes-leave`, press **Leave Zigbee network**.<br><br>**B. With the PROG button (not tested with Home Assistant).** With pairing open, hold PROG until the blind moves up and down **once**, then let go. Details: [the button on the motor](#good-to-know-the-button-on-the-motor-prog).

<details>
<summary>See it in the app</summary>
<br>

<img src="docs/images/app-zigbee.png" width="560" alt="Screenshot: Make the motor leave its own network">

</details>

### 3. It appears

<img src="docs/images/c3-3-found.svg" width="720" alt="The motor appears in Home Assistant as a new device">

The motor shows up as a new device. Try Open and Close from Home Assistant.

- **Joined but will not move:** its limits are missing (do Chapter 2), or switch the motor's power off and on.
- **It left the network after calibration:** that can happen. Open pairing again and repeat the steps above.

## Troubleshooting

| Problem | Try this |
|---|---|
| Scan finds no devices at all | On a Mac, allow Bluetooth for the app (or your terminal app) in System Settings > Privacy & Security > Bluetooth. |
| Motor not in the list | Press PROG **briefly** (never hold), or power-cycle; move closer; free its Bluetooth link; untick *Only Somfy motors*. |
| Identify: wrong blind jogs | Disconnect, pick the other motor. |
| Identify: nothing jogs | Check the Pin Code and press Send PIN again. See *Do I need the PIN?* |
| The blind did not move after Save top | The stops were not saved. Press Start again. |
| Up moves the blind down | Pick the other Direction on the Calibrate page. |
| Open / Close do nothing | Both limits must be saved first. |
| Not found in Home Assistant | Open pairing first, then press Leave network in the app. |
| Joined but does not move | Set the limits (Chapter 2), or power-cycle the motor. |
| Limits and remotes vanished | The PROG button was held too long and erased everything. Set the limits again. |

## All the documents

| Document | Read it for |
|---|---|
| README.md | This guide: from a new motor to a blind that moves. |
| [docs/guide.pdf](docs/guide.pdf) | The same guide, to print. |
| [docs/TECHNICAL.md](docs/TECHNICAL.md) | Features, macOS and Linux notes, where the PIN is stored, working on the code and releasing a version. |
| [docs/PROTOCOL.md](docs/PROTOCOL.md) | The Bluetooth commands the motor understands, and how sure we are about each one. |
| [docs/DESIGN.md](docs/DESIGN.md) | Why the app looks and works the way it does. |
| [docs/PYPI.md](docs/PYPI.md) | The short description shown on the PyPI package page. |

The app also has walkthroughs in its **Help** menu, including one for the PROG button.

## Credits

The Bluetooth protocol was worked out by [mrmelair](https://mrmelair.com/2024/07/10/hacking-the-somfy-sonesse2-zigbee-motors/) by decompiling the TaHoma Pro Android app. This app is a port of the [ESP32 tool](https://github.com/magik6k/somfy-sonesse2-ble-calib-tool-esp) by magik6k (also MIT licensed), which put it to work. Nothing about the protocol here was invented.

This is a hobby project, **not affiliated with or endorsed by Somfy**. Somfy, Sonesse and TaHoma are trademarks of their owner. You use it at your own risk.

## Licence

MIT, see [LICENSE](LICENSE).
