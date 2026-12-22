"""Render real GUI panels offscreen into docs/images/*.png.  No Bluetooth, no real Settings.

Run:  QT_SCALE_FACTOR=2 python docs/scripts/make_screenshots.py     (from the repo root)
"""

import os
import sys
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ.setdefault("QT_SCALE_FACTOR", "2")
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
OUT = ROOT / "docs" / "images"

from PySide6 import QtWidgets  # noqa: E402

from somfy_calib.ble.client import ConnectionState as CS  # noqa: E402
from somfy_calib.ble.worker import BleWorker  # noqa: E402
from somfy_calib.gui.main_window import MainWindow  # noqa: E402
from somfy_calib.gui.settings import ThemeMode  # noqa: E402
from somfy_calib.gui.style import apply_theme  # noqa: E402
from somfy_calib.gui.tokens import PAPER  # noqa: E402
from somfy_calib.protocol.scanning import ScanResult  # noqa: E402

ADDR = "A1B2C3D4-0000-4000-8000-000000000001"


class Stub:  # in-memory Settings: never touches the saved PIN
    pin = "123456"
    device_address = ""
    device_name = ""
    somfy_only = True
    scan_seconds = 6.0
    step = 100
    theme = ThemeMode.PAPER
    geometry = None
    splitter_state = None
    section = 0

    def forget_pin(self):
        pass

    def sync(self):
        pass


app = QtWidgets.QApplication([])
app.setStyle("Fusion")
apply_theme(app, PAPER)


def scan_results():
    return [
        ScanResult(ADDR, "Sonesse2 40 Zigbee", -58, (), "4C:C2:06:AA:BB:CC"),
        ScanResult("E5F6A7B8-0000-4000-8000-000000000002", "Sonesse2 40 Zigbee", -71, (), "4C:C2:06:AA:BB:02"),
    ]


def window(state, confirmed, row, identify_ran=False, connected_to=True, scan=False):
    s = Stub()
    if connected_to:
        s.device_address, s.device_name = ADDR, "Sonesse2 40 Zigbee"
    w = MainWindow(BleWorker(), s, PAPER)
    w.resize(1180, 820)
    if scan:
        w.connect_section.set_scan_results(scan_results(), 3)
    if connected_to:
        w.connect_section.picked_label.setText("Sonesse2 40 Zigbee  \u00b7  4C:C2:06:AA:BB:CC")
    w._worker._state = state
    w._worker._auth_confirmed = confirmed
    w.connect_section._identify_ran = identify_ran
    w._refresh_state()
    w.nav.setCurrentRow(row)
    w.show()
    app.processEvents()
    w.log_panel.clear()  # drop any stray log lines
    app.processEvents()
    return w


def save(widget, name):
    widget.grab().save(str(OUT / name))


def finish(w):
    w._worker.shutdown()
    w.close()


w = window(CS.DISCONNECTED, False, 0, connected_to=False, scan=True)
save(w.connect_section.pick_panel, "app-scan.png")
finish(w)

w = window(CS.CONNECTED, False, 0, scan=True)
save(w.connect_section.pin_panel, "app-pin.png")
finish(w)

w = window(CS.AUTHENTICATED, False, 0, identify_ran=False)
save(w.connect_section.pin_panel, "app-pin-sent.png")
save(w.connect_section.verify_panel, "app-identify.png")
finish(w)

w = window(CS.AUTHENTICATED, True, 0)
save(w.connect_section.next_panel, "app-next.png")
finish(w)

w = window(CS.AUTHENTICATED, True, 3)
cal = w.calibrate_section
for stage in range(5):  # start, bottom, top, check, all done
    if stage:
        cal.mark_complete(stage - 1)
    w._refresh_state()
    app.processEvents()
    save(cal.card, f"app-calibrate-step{stage + 1}.png")
    if stage == 1:
        save(w, "app-window.png")
save(w.jog_bar, "app-jogbar.png")
finish(w)

w = window(CS.AUTHENTICATED, True, 5)
from somfy_calib.gui.widgets import Panel  # noqa: E402

w.zigbee_section.leave_ack.setChecked(True)
app.processEvents()
panel = w.zigbee_section.leave_button
while not isinstance(panel, Panel):
    panel = panel.parentWidget()
save(panel, "app-zigbee.png")
finish(w)

print("ok")
