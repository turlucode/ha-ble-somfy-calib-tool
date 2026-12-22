# Somfy Sonesse2 BLE Calibration Tool

A desktop app that sets the **top and bottom limits** of Somfy Sonesse2 Zigbee blinds over Bluetooth, so
they work in Home Assistant. A new motor ignores every Zigbee move command until both limits are set.

![The app on its Calibrate page](https://raw.githubusercontent.com/turlucode/ha-ble-somfy-calib-tool/HEAD/docs/images/app-window.png)

## Install

You need a computer with Bluetooth and Python 3.11 or newer. Tested on macOS. It should also run on
Linux, but nobody has tried it there with a real motor yet.

```bash
pip install somfy-calib
```

Or with [uv](https://docs.astral.sh/uv/), which keeps the app separate from your other Python packages:

```bash
uv tool install somfy-calib
```

Then start it with `somfy-calib`.

## Use

The [illustrated guide](https://github.com/turlucode/ha-ble-somfy-calib-tool#readme) goes from a motor
in a box to a blind that moves: finding the PIN, connecting, setting the limits and joining Home
Assistant.

## Help us test

The guide lists the [motors and computers tested so far](https://github.com/turlucode/ha-ble-somfy-calib-tool#tested-with). If you tried
another one, please [report how it went](https://github.com/turlucode/ha-ble-somfy-calib-tool/issues/new?template=tested-motor.yml),
even if it failed. Never post your PIN, install code or a photo of the label.

Not affiliated with or endorsed by Somfy. MIT license.
