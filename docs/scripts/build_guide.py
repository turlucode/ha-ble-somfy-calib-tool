"""Single source for the illustrated guide.  Writes README.md, docs/scripts/guide.html, docs/guide.pdf, docs/guide.png.

Run from the repo root with the project's Python:  uv run python docs/scripts/build_guide.py
(needs PySide6 with QtWebEngine, and `pdftoppm`; both already installed.  Sends nothing anywhere.)
Edit the CONTENT list below, then rebuild: README.md is generated, do not edit it by hand.
"""

import html
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DOCS = ROOT / "docs"

SCREEN_W = 560  # displayed width of app screenshots

# Block kinds: h1, h2, h3, p, img(name, alt, width), shot(name, alt, width), steps are just img+p,
# bullets(list), quote(list of lines, GitHub alert type), md(README only), table(header, rows), code(text), pagebreak
PROG = "#good-to-know-the-button-on-the-motor-prog"

CONTENT = [
    (
        "img",
        "hero.svg",
        "The app sets the blind's limits over Bluetooth, then the blind moves from Home Assistant",
        720,
    ),
    ("h1", "Somfy Sonesse2 BLE Calibration Tool"),
    (
        "p",
        "A desktop app that sets the **top and bottom limits** of Somfy Sonesse2 Zigbee blinds over Bluetooth, so they work in Home Assistant.",
    ),
    (
        "p",
        "A new motor looks healthy but **ignores every Zigbee move command until its two limits are set**. This guide gets you from a motor in a box to a blind that moves. Not every motor needs every chapter: if the limits are already set, skip to Chapter 3.",
    ),
    (
        "md",
        "**[Install](#install)** · **[Tested with](#tested-with)** · **[Find the sticker](#before-you-start-find-the-sticker)** · **[1. Connect](#chapter-1-connect-to-a-new-motor)** · **[2. Set the limits](#chapter-2-set-the-limits-calibrate)** · **[3. Home Assistant](#chapter-3-zigbee-so-home-assistant-finds-it)** · **[Troubleshooting](#troubleshooting)** · **[Printable PDF](docs/guide.pdf)**",
    ),
    (
        "md",
        '<img src="docs/images/app-window.png" width="720" alt="The app on its Calibrate page, showing a picture of the blind and the next button to press">',
    ),
    ("h2", "Install"),
    (
        "p",
        "You need a computer with Bluetooth. The app is on [PyPI](https://pypi.org/project/somfy-calib/), so you can install it from Terminal in one of two ways.",
    ),
    (
        "p",
        "**With [uv](https://docs.astral.sh/uv/getting-started/installation/)** (recommended; it also gets Python for you if needed):",
    ),
    ("code", "uv tool install somfy-calib"),
    ("p", "**With pip**, if you already have Python 3.11 or newer:"),
    ("code", "pip install somfy-calib"),
    ("p", "Then start the app:"),
    ("code", "somfy-calib"),
    (
        "p",
        "To update later, run `uv tool upgrade somfy-calib` or `pip install --upgrade somfy-calib`. If pip says *externally managed environment*, use uv instead. More options are in [docs/TECHNICAL.md](docs/TECHNICAL.md).",
    ),
    ("h2", "Tested with"),
    (
        "p",
        "**Tested on macOS. It should also run on Linux, but nobody has tried it there with a real motor yet.** Bluetooth behaves differently on each system, so please treat Linux as an experiment.",
    ),
    (
        "table",
        ["Motor", "Computer", "Connect and PIN", "Set limits", "Open / Close", "Home Assistant"],
        [
            ["Sonesse2 28 Zigbee Li-ion", "macOS 27", "Works", "Works", "Works", "Works"],
            ["Any motor", "Linux", "Not tested yet", "Not tested yet", "Not tested yet", "Not tested yet"],
        ],
    ),
    (
        "p",
        "**Did you try another motor or computer? [Tell us how it went](https://github.com/turlucode/ha-ble-somfy-calib-tool/issues/new?template=tested-motor.yml)**, even if it failed, and we will add it here. Never post your PIN, install code or a photo of the label.",
    ),
    ("h2", "Before you start: find the sticker"),
    (
        "img",
        "sticker.svg",
        "A motor label showing EUI48 and Pin Code highlighted, and EUI64 and Install Code not highlighted",
        720,
    ),
    ("p", "Your motor has a label with four codes. **Write them down or take a photo.** Two of them matter:"),
    (
        "table",
        ["Code", "What it is", "Used for"],
        [
            ["**EUI48**", "The motor's Bluetooth ID", "Picking the right motor in the app's scan list"],
            ["**Pin Code**", "The motor's PIN", "Signing in to the motor"],
            ["EUI64", "Zigbee address", "Not needed for these steps"],
            ["Install Code", "Zigbee install code", "Not needed here. **It is not the PIN.**"],
        ],
    ),
    (
        "img",
        "where.svg",
        "Four places the label may be: on the blind's bottom bar, on the motor once the tube is removed, on the packaging, or in an email from the supplier",
        720,
    ),
    (
        "p",
        "The label may be on the **bottom bar** of the blind (a sticker), on the **motor** (visible once the motor tube is removed), on the **packaging**, or in an **email from the supplier**.",
    ),
    (
        "p",
        "The app shows the EUI48 with colons (like `4C:C2:06:AA:BB:CC`). The label may print it without them. The letters and digits are the same.",
    ),
    ("h2", "Chapter 1: Connect to a new motor"),
    (
        "step",
        "c1-1-open.svg",
        "The app window with an Open the app button",
        "Open the app",
        "Install it (see Install above), then start it with `somfy-calib`.",
        None,
    ),
    (
        "step",
        "c1-2-permission.svg",
        "A macOS dialog asking to allow Bluetooth, with Allow highlighted",
        "Allow Bluetooth",
        "**On a Mac**, click **Allow** when macOS asks. If you missed it: System Settings > Privacy & Security > Bluetooth. If you started the app from a terminal, switch on the **terminal app**, not `somfy-calib`. Without permission the scan finds nothing.",
        None,
    ),
    (
        "step",
        "c1-3-scan.svg",
        "Press Scan; a list of motors appears with the EUI48 under each name",
        "Scan",
        "Stand near the blind and press **Scan**. Leave *Only Somfy motors* ticked. Motor not in the list? See *Something went wrong* below.",
        "app-scan.png",
    ),
    (
        "step",
        "c1-4-match.svg",
        "The EUI48 on the sticker matches one entry in the list",
        "Pick your motor",
        "Pick the motor whose code **matches the sticker's EUI48**, then press **Connect**. Two motors can share a name; the code is what tells them apart.",
        None,
    ),
    (
        "step",
        "c1-5-pin.svg",
        "Press Connect, then type the PIN and press Send PIN",
        "Send the PIN",
        "Type the number next to *Pin Code* on the sticker (not the long install code) and press **Send PIN**. **Then nothing visible happens. That is normal:** the motor never replies to a PIN. Go straight to the next step.",
        ["app-pin.png", "app-pin-sent.png"],
    ),
    (
        "step",
        "c1-6-identify.svg",
        "Press Identify and watch the blind jog briefly",
        "Identify",
        "Press **Identify: make it jog** and watch the blind. **The blind moving is the success signal.** It should jog briefly.",
        "app-identify.png",
    ),
    (
        "step",
        "c1-7-confirm.svg",
        "Press Yes, the motor jogged; the app asks what you want to do next",
        "Confirm",
        "It jogged? Press **Yes, the motor jogged**. The app then asks *What do you want to do?*: **Set the limits**, **Add to Home Assistant** or **See motor details**. **Limits already set? Skip Chapter 2.**",
        "app-next.png",
    ),
    ("h3", "Something went wrong?"),
    ("img", "c1-help.svg", "Three problems: the wrong blind moved, nothing moved, the motor is not in the list", 720),
    (
        "bullets",
        [
            "**The wrong blind moved:** press Disconnect, pick the other motor.",
            "**Nothing moved:** the PIN is probably wrong. Check it, type it again, press Send PIN, then Identify again.",
            f"**The motor is not in the list:** it does not advertise Bluetooth all the time. **Press PROG briefly** on the motor head (see [the button on the motor]({PROG})). **Do not hold it:** a long hold erases the limits. Or switch the motor's power off and on and scan again straight away. Move closer. Make sure nothing else holds the connection: phones, the TaHoma app and ESPHome Bluetooth proxies can block it, because a motor talks to one device at a time. Untick *Only Somfy motors* if it still does not show.",
        ],
    ),
    (
        "quote",
        [
            "**Do I need the PIN?**",
            '**Always use it.** On one real motor, with **no PIN sent**, the app could still read the battery level, the manufacturer, and the hardware and software revision. It was refused the firmware version and the Zigbee details ("Read Not Permitted"). So at least some functions are protected.',
            "Whether moving the blind and setting limits need the PIN has **not been tested**. The motor never says whether a PIN was right, so let the jog after Identify be your proof.",
        ],
        "NOTE",
    ),
    ("h2", "Chapter 2: Set the limits (calibrate)"),
    (
        "p",
        "Only needed for a new blind, or one that stops in the wrong place. **Limits already set? Skip to Chapter 3.** Open **Calibrate** in the left list. The app shows one step at a time.",
    ),
    (
        "step",
        "c2-1-start.svg",
        "Press Start",
        "Start",
        "Press **Start**. Without it the motor does not keep what you save.",
        "app-calibrate-step1.png",
    ),
    (
        "step",
        "c2-2-down.svg",
        "Hold Down until the blind is where it should stop when closing",
        "Lower the blind",
        "Hold **Down** in the bottom bar until the blind is where it should stop. Use step 100 to cover ground, then about 10 and tap.",
        "app-jogbar.png",
    ),
    (
        "step",
        "c2-3-lower.svg",
        "Press Save bottom",
        "Save the bottom",
        "Press **Save bottom**.",
        "app-calibrate-step2.png",
    ),
    (
        "step",
        "c2-4-up.svg",
        "Hold Up until the blind is where it should stop when opening",
        "Raise the blind",
        "Hold **Up** until the blind is where it should stop.",
        "app-calibrate-step3.png",
    ),
    (
        "step",
        "c2-5-upper.svg",
        "Press Save top; the blind moves a little by itself",
        "Save the top",
        "Press **Save top**. The blind moves a little by itself: both stops are saved. It did not move? Press **Start again**.",
        "app-calibrate-step4.png",
    ),
    (
        "step",
        "c2-7-test.svg",
        "Test with Open, Close and the position slider in the bottom bar",
        "Done. Try it",
        "There is **no command to stop or finish**. Try **Open**, **Close** and the Position slider.",
        "app-calibrate-step5.png",
    ),
    ("img", "c2-order.svg", "Right order: start, bottom, top. Saving the top first fails silently", 720),
    (
        "bullets",
        [
            "**Up moves the blind down?** Pick the other **Direction** on the Calibrate page before you save the stops.",
            "**Only want a new top?** Press **Close**, then **Start**, then **Save bottom** straight away. Now set the new top.",
            "**Only want a new bottom?** Set it, then go back up to the old top and save that too. Saving a single end on its own has not been shown to work.",
        ],
    ),
    ("h2", "Good to know: the button on the motor (PROG)"),
    (
        "p",
        "The motor head has one button, **PROG**, next to a small light. How long you hold it decides what it does. **Watch the blind, not the clock:** Somfy gives no times in seconds.",
    ),
    (
        "img",
        "prog.svg",
        "Three presses of the PROG button: brief press wakes Bluetooth, hold until one move starts pairing mode, keep holding until three moves erases everything",
        720,
    ),
    (
        "bullets",
        [
            "**Press briefly: wake up, for Bluetooth.** The blind moves up and down once and the light is green for 2 seconds. Now press **Scan** in the app. If the motor has no limits or is not paired, it also becomes ready to pair for 3 minutes and the light blinks orange.",
            "**Hold until it moves once: pairing mode.** Hold PROG until the blind moves up and down **once** and the light blinks orange, then **let go**. It stays in pairing mode for 3 minutes. Somfy describes this for its own remotes and app; it is **not tested** with Home Assistant.",
        ],
    ),
    (
        "quote",
        [
            "**Keep holding until it moves three times and everything is erased.** Limits, paired remotes and settings are all gone, and you have to set the limits again. Let go after the first movement.",
        ],
        "CAUTION",
    ),
    (
        "quote",
        [
            "**Where this comes from.** The presses, lights and movements are from Somfy's manual for the Sonesse2 28 Zigbee Li-ion (5178497A); other models may differ. The manual describes pairing with Somfy's own remotes and app, not Home Assistant, and it does not say which press turns on Bluetooth. To join Home Assistant, use **Leave network** in the app (Chapter 3).",
        ],
        "NOTE",
    ),
    ("h2", "Chapter 3: Zigbee, so Home Assistant finds it"),
    ("p", "A new motor runs **its own Zigbee network** and will not join yours until told to leave it."),
    (
        "step",
        "c3-1-pairing.svg",
        "In Home Assistant, open pairing: Add device for ZHA, or Permit join for zigbee2mqtt",
        "Open pairing first",
        "ZHA: Settings > Devices & Services > Zigbee Home Automation > *Add device*. zigbee2mqtt: *Permit join*. Leave it open.",
        None,
    ),
    (
        "step",
        "c3-2-ab.svg",
        "Press Leave network in the app. The PROG button is an untested alternative",
        "Make the motor leave its own network",
        f"**A. From the app (tested).** Open **Zigbee**, tick the box, press **Leave network...**, type `yes-leave`, press **Leave Zigbee network**.<br><br>**B. With the PROG button (not tested with Home Assistant).** With pairing open, hold PROG until the blind moves up and down **once**, then let go. Details: [the button on the motor]({PROG}).",
        "app-zigbee.png",
    ),
    (
        "step",
        "c3-3-found.svg",
        "The motor appears in Home Assistant as a new device",
        "It appears",
        "The motor shows up as a new device. Try Open and Close from Home Assistant.",
        None,
    ),
    (
        "bullets",
        [
            "**Joined but will not move:** its limits are missing (do Chapter 2), or switch the motor's power off and on.",
            "**It left the network after calibration:** that can happen. Open pairing again and repeat the steps above.",
        ],
    ),
    ("h2", "Troubleshooting"),
    (
        "table",
        ["Problem", "Try this"],
        [
            [
                "Scan finds no devices at all",
                "On a Mac, allow Bluetooth for the app (or your terminal app) in System Settings > Privacy & Security > Bluetooth.",
            ],
            [
                "Motor not in the list",
                "Press PROG **briefly** (never hold), or power-cycle; move closer; free its Bluetooth link; untick *Only Somfy motors*.",
            ],
            ["Identify: wrong blind jogs", "Disconnect, pick the other motor."],
            ["Identify: nothing jogs", "Check the Pin Code and press Send PIN again. See *Do I need the PIN?*"],
            ["The blind did not move after Save top", "The stops were not saved. Press Start again."],
            ["Up moves the blind down", "Pick the other Direction on the Calibrate page."],
            ["Open / Close do nothing", "Both limits must be saved first."],
            ["Not found in Home Assistant", "Open pairing first, then press Leave network in the app."],
            ["Joined but does not move", "Set the limits (Chapter 2), or power-cycle the motor."],
            [
                "Limits and remotes vanished",
                "The PROG button was held too long and erased everything. Set the limits again.",
            ],
        ],
    ),
    ("h2", "All the documents"),
    (
        "table",
        ["Document", "Read it for"],
        [
            ["README.md", "This guide: from a new motor to a blind that moves."],
            ["[docs/guide.pdf](docs/guide.pdf)", "The same guide, to print."],
            [
                "[docs/TECHNICAL.md](docs/TECHNICAL.md)",
                "Features, macOS and Linux notes, where the PIN is stored, working on the code and releasing a version.",
            ],
            [
                "[docs/PROTOCOL.md](docs/PROTOCOL.md)",
                "The Bluetooth commands the motor understands, and how sure we are about each one.",
            ],
            ["[docs/DESIGN.md](docs/DESIGN.md)", "Why the app looks and works the way it does."],
            ["[docs/PYPI.md](docs/PYPI.md)", "The short description shown on the PyPI package page."],
        ],
    ),
    ("p", "The app also has walkthroughs in its **Help** menu, including one for the PROG button."),
    ("h2", "Credits"),
    (
        "p",
        "The Bluetooth protocol was worked out by [mrmelair](https://mrmelair.com/2024/07/10/hacking-the-somfy-sonesse2-zigbee-motors/) by decompiling the TaHoma Pro Android app. This app is a port of the [ESP32 tool](https://github.com/magik6k/somfy-sonesse2-ble-calib-tool-esp) by magik6k (also MIT licensed), which put it to work. Nothing about the protocol here was invented.",
    ),
    (
        "p",
        "This is a hobby project, **not affiliated with or endorsed by Somfy**. Somfy, Sonesse and TaHoma are trademarks of their owner. You use it at your own risk.",
    ),
    ("h2", "Licence"),
    ("p", "MIT, see [LICENSE](LICENSE)."),
]


# ───────────────────────── rendering ─────────────────────────
def inline_html(s):
    parts = re.split(r"(<br>)", s)  # allow literal <br>
    out = []
    for part in parts:
        if part == "<br>":
            out.append(part)
            continue
        part = html.escape(part, quote=False)
        part = re.sub(r"`([^`]+)`", r"<code>\1</code>", part)
        part = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", part)
        part = re.sub(r"(?<!\*)\*([^*]+)\*(?!\*)", r"<i>\1</i>", part)
        # A link to a file in the repo would end up in the PDF as this machine's absolute path.
        part = re.sub(
            r"\[([^\]]+)\]\(([^)]+)\)",
            lambda m: (
                f'<a href="{m.group(2)}">{m.group(1)}</a>' if m.group(2).startswith(("http", "#")) else m.group(1)
            ),
            part,
        )
        out.append(part)
    return "".join(out)


def slug(text):
    return re.sub(r"[^\w\- ]", "", text.lower()).replace(" ", "-")


def md_escape_pipes(s):
    return s.replace("|", "\\|")


def shots_of(b):
    return [b[5]] if isinstance(b[5], str) else (b[5] or [])


def to_markdown():
    out, n = [], 0
    for b in CONTENT:
        k = b[0]
        if k == "img":
            out.append(f'<img src="docs/images/{b[1]}" width="{b[3]}" alt="{b[2]}">\n')
        elif k == "step":
            n += 1
            # Stacked, not side by side: GitHub cuts wide tables off on a phone.
            out.append(f'### {n}. {b[3]}\n\n<img src="docs/images/{b[1]}" width="720" alt="{b[2]}">\n\n{b[4]}\n')
            sh = shots_of(b)
            if sh:
                imgs = "\n".join(f'<img src="docs/images/{x}" width="{SCREEN_W}" alt="Screenshot: {b[3]}">' for x in sh)
                out.append(f"<details>\n<summary>See it in the app</summary>\n<br>\n\n{imgs}\n\n</details>\n")
        elif k == "h1":
            out.append(f"# {b[1]}\n")
        elif k == "h2":
            if b[1].startswith("Chapter"):
                n = 0
            out.append(f"## {b[1]}\n")
        elif k == "h3":
            out.append(f"### {b[1]}\n")
        elif k == "p":
            out.append(b[1] + "\n")
        elif k == "bullets":
            out.append("\n".join(f"- {x}" for x in b[1]) + "\n")
        elif k == "md":
            out.append(b[1] + "\n")
        elif k == "quote":
            out.append(f"> [!{b[2]}]\n> " + "\n>\n> ".join(b[1]) + "\n")
        elif k == "code":
            out.append("```bash\n" + b[1] + "\n```\n")
        elif k == "table":
            out.append("| " + " | ".join(b[1]) + " |\n|" + "---|" * len(b[1]))
            out.append("\n".join("| " + " | ".join(md_escape_pipes(c) for c in r) + " |" for r in b[2]) + "\n")
    text = "\n".join(out)
    text = re.sub(r"(\|---\|(?:---\|)*)\n\n", r"\1\n", text)
    return text.replace("\n\n\n", "\n\n")


CSS = """
@page { size: A4; margin: 14mm 14mm 16mm 14mm; }
* { box-sizing: border-box; }
body { font-family: Helvetica, Arial, sans-serif; font-size: 10.5pt; line-height: 1.45; color: #1B1B1B; margin: 0; }
h1 { font-size: 26pt; margin: 4mm 0 2mm; } h2 { font-size: 18pt; margin: 7mm 0 3mm; border-bottom: 3px solid #F26B1D; padding-bottom: 1mm; break-after: avoid; }
h3 { font-size: 13pt; margin: 5mm 0 2mm; break-after: avoid; }
p { margin: 2mm 0; } img { max-width: 100%; display: block; margin: 0 auto; }
.step { break-inside: avoid; margin: 0 0 6mm; display: grid; grid-template-columns: 100mm 1fr; column-gap: 6mm; row-gap: 3mm; align-items: start; }
.step .ill img { width: 100mm; margin: 0; }
.step .txt { min-height: 45mm; } .step .txt p { margin: 0; font-size: 10.5pt; }
.num { display: inline-block; font-size: 28pt; font-weight: 700; line-height: 1; border-bottom: 5px solid #F26B1D; margin-right: 3mm; vertical-align: middle; }
.ttl { font-size: 13pt; font-weight: 700; vertical-align: middle; } .head { margin-bottom: 3mm; }
.shots { grid-column: 1 / -1; display: flex; gap: 4mm; justify-content: center; }
.shot { width: 100%; max-width: 110mm; margin: 0; border: 1px solid #ccc; border-radius: 4px; }
.shots.two .shot { max-width: 86mm; }
.hero { width: 100%; } .wide img { width: 150mm; }
code, pre { font-family: Menlo, Consolas, monospace; font-size: 9.5pt; background: #F1ECDF; padding: 0 2px; border-radius: 3px; }
pre { padding: 3mm; } table { border-collapse: collapse; width: 100%; margin: 3mm 0; break-inside: avoid; }
th, td { border: 1px solid #1B1B1B; padding: 1.5mm 2.5mm; text-align: left; vertical-align: top; } th { background: #FAF6EC; }
blockquote { border-left: 4px solid #F26B1D; background: #FAF6EC; margin: 4mm 0; padding: 1mm 4mm; break-inside: avoid; }
li { margin: 1mm 0; } a { color: #B8480A; }
"""


def to_html():
    out, n = [], 0
    for b in CONTENT:
        k = b[0]
        if k == "img":
            cls = ' class="hero"' if b[1] == "hero.svg" else ""
            wrap = "" if b[1] == "hero.svg" else ' class="wide"'
            out.append(f'<p{wrap}><img{cls} src="../images/{b[1]}" alt="{html.escape(b[2])}"></p>')
        elif k == "step":
            n += 1
            sh = shots_of(b)
            shots = (
                (
                    f'<div class="shots{" two" if len(sh) > 1 else ""}">'
                    + "".join(f'<img class="shot" src="../images/{x}" alt="">' for x in sh)
                    + "</div>"
                )
                if sh
                else ""
            )
            out.append(
                f'<div class="step"><div class="ill"><img src="../images/{b[1]}" alt="{html.escape(b[2])}"></div>'
                f'<div class="txt"><div class="head"><span class="num">{n}</span><span class="ttl">{html.escape(b[3])}</span></div><p>{inline_html(b[4])}</p></div>{shots}</div>'
            )
        elif k in ("h1", "h3"):
            out.append(f"<{k}>{html.escape(b[1])}</{k}>")
        elif k == "h2":
            if b[1].startswith("Chapter"):
                n = 0
            out.append(f'<h2 id="{slug(b[1])}">{html.escape(b[1])}</h2>')
        elif k == "p":
            out.append(f"<p>{inline_html(b[1])}</p>")
        elif k == "bullets":
            out.append("<ul>" + "".join(f"<li>{inline_html(x)}</li>" for x in b[1]) + "</ul>")
        elif k == "quote":
            out.append("<blockquote>" + "".join(f"<p>{inline_html(x)}</p>" for x in b[1]) + "</blockquote>")
        elif k == "code":
            out.append(f"<pre>{html.escape(b[1])}</pre>")
        elif k == "table":
            head = "".join(f"<th>{html.escape(h)}</th>" for h in b[1])
            rows = "".join("<tr>" + "".join(f"<td>{inline_html(c)}</td>" for c in r) + "</tr>" for r in b[2])
            out.append(f"<table><tr>{head}</tr>{rows}</table>")
    return f'<!doctype html><html><head><meta charset="utf-8"><title>Somfy Sonesse2 guide</title><style>{CSS}</style></head><body>{"".join(out)}</body></html>'


def render_pdf(html_path, pdf_path):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    os.environ.setdefault("QTWEBENGINE_CHROMIUM_FLAGS", "--no-sandbox --disable-gpu")
    from PySide6.QtCore import QMarginsF, QUrl
    from PySide6.QtGui import QPageLayout, QPageSize
    from PySide6.QtWebEngineCore import QWebEnginePage
    from PySide6.QtWidgets import QApplication

    app = QApplication([])
    page = QWebEnginePage()
    layout = QPageLayout(
        QPageSize(QPageSize.PageSizeId.A4),
        QPageLayout.Orientation.Portrait,
        QMarginsF(14, 14, 14, 16),
        QPageLayout.Unit.Millimeter,
    )
    page.loadFinished.connect(lambda ok: page.printToPdf(str(pdf_path), layout) if ok else app.exit(1))
    page.pdfPrintingFinished.connect(lambda path, ok: app.exit(0 if ok else 1))
    page.load(QUrl.fromLocalFile(str(html_path)))
    return app.exec()


def stitch_png(pdf_path, png_path):
    import tempfile

    from PySide6.QtGui import QColor, QGuiApplication, QImage, QPainter

    QGuiApplication.instance() or QGuiApplication([])
    tmp = tempfile.mkdtemp()
    subprocess.run(["pdftoppm", "-r", "90", "-png", str(pdf_path), f"{tmp}/p"], check=True)
    imgs = [QImage(str(p)) for p in sorted(Path(tmp).glob("p-*.png"))]
    gap = 24
    sheet = QImage(imgs[0].width() + 2 * gap, sum(i.height() + gap for i in imgs) + gap, QImage.Format.Format_RGB32)
    sheet.fill(QColor("#D9D4C7"))
    p = QPainter(sheet)
    y = gap
    for i in imgs:
        p.drawImage(gap, y, i)
        y += i.height() + gap
    p.end()
    sheet.save(str(png_path))
    return len(imgs)


if __name__ == "__main__":
    (ROOT / "README.md").write_text(to_markdown())
    html_path = DOCS / "scripts" / "guide.html"
    html_path.write_text(to_html())
    if "--no-pdf" in sys.argv:
        sys.exit(0)
    rc = render_pdf(html_path, DOCS / "guide.pdf")
    if rc:
        sys.exit(rc)
    print("pdf ok;", stitch_png(DOCS / "guide.pdf", DOCS / "guide.png"), "pages")
