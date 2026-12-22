"""Writes the guide's SVG illustrations to docs/images/.  Run: python docs/scripts/make_illustrations.py

One style everywhere: ink #1B1B1B, stroke 3, round caps, one accent colour, cream paper background.
"""

import re
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "images"
INK, ACC, PAPER, WHITE, GREY, MID = "#1B1B1B", "#F26B1D", "#FAF6EC", "#FFFFFF", "#E6E1D3", "#8A857A"
SW = 3
FONT = "Helvetica, Arial, sans-serif"
W = 720


def T(x, y, s, size=16, anchor="middle", weight=700, fill=INK, mono=False):
    fam = "Menlo, Consolas, monospace" if mono else FONT
    return f'<text x="{x}" y="{y}" font-family="{fam}" font-size="{size}" font-weight="{weight}" text-anchor="{anchor}" fill="{fill}">{s}</text>'


def R(x, y, w, h, r=8, fill=WHITE, stroke=INK, sw=SW, extra=""):
    return f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{r}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}" {extra}/>'


def L(x1, y1, x2, y2, sw=SW, stroke=INK, extra=""):
    return f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{stroke}" stroke-width="{sw}" stroke-linecap="round" {extra}/>'


def C(x, y, r, fill=WHITE, stroke=INK, sw=SW):
    return f'<circle cx="{x}" cy="{y}" r="{r}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"/>'


def P(d, fill="none", stroke=INK, sw=SW, extra=""):
    return f'<path d="{d}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}" stroke-linecap="round" stroke-linejoin="round" {extra}/>'


def arrow(x1, y1, x2, y2, stroke=INK):
    import math

    a = math.atan2(y2 - y1, x2 - x1)
    hx, hy = x2 - 12 * math.cos(a), y2 - 12 * math.sin(a)
    p1 = (hx + 8 * math.sin(a), hy - 8 * math.cos(a))
    p2 = (hx - 8 * math.sin(a), hy + 8 * math.cos(a))
    return L(x1, y1, hx, hy, stroke=stroke) + P(
        f"M{p1[0]:.1f} {p1[1]:.1f} L{x2} {y2} L{p2[0]:.1f} {p2[1]:.1f} Z", fill=stroke, stroke=stroke, sw=2
    )


def btn(cx, cy, label, accent=False, w=None, width_hint=9):
    w = w or max(96, int(len(label) * width_hint + 34))
    fill, tc = (ACC, WHITE) if accent else (WHITE, INK)
    return R(cx - w / 2, cy - 19, w, 38, 9, fill=fill) + T(cx, cy + 5.5, label, 15, fill=tc)


def ok(x, y):
    return C(x, y, 15, ACC) + P(f"M{x-7} {y} L{x-2} {y+6} L{x+8} {y-6}", stroke=WHITE, sw=4)


def no(x, y):
    return C(x, y, 15, INK) + P(f"M{x-6} {y-6} L{x+6} {y+6} M{x+6} {y-6} L{x-6} {y+6}", stroke=WHITE, sw=4)


def char(x, y, arms=((-30, 10), (30, 10)), mood="smile", s=1.0):
    """Bo: round head, accent cap, accent shirt. (x, y) = feet."""
    (lx, ly), (rx, ry) = arms
    g = f'<g transform="translate({x} {y}) scale({s})">'
    g += L(-8, -40, -10, 0) + L(8, -40, 10, 0) + L(-10, 0, -20, 0) + L(10, 0, 20, 0)
    g += L(-16, -76, -16 + lx, -76 + ly) + L(16, -76, 16 + rx, -76 + ry)
    g += R(-18, -86, 36, 48, 12, fill=ACC)
    g += C(0, -108, 19)
    g += P("M-19 -111 A19 19 0 0 1 19 -111 Z", fill=ACC)
    g += C(-7, -104, 2.2, INK, INK, 1) + C(7, -104, 2.2, INK, INK, 1)
    g += P("M-6 -97 Q0 -92 6 -97" if mood == "smile" else "M-6 -94 Q0 -99 6 -94", sw=2.5)
    return g + "</g>"


def number(n):
    """Step numbers live in the text next to the picture, not in the picture."""
    return ""


def blind(x, y, w, h, drop, bar=True):
    """Window with a roller blind pulled down by `drop` (0..1)."""
    g = R(x, y, w, h, 4, fill=GREY)
    top, span = y + 10, h - 22
    cur = span * drop
    g += R(x + 6, y + 4, w - 12, 8, 2, fill=INK)  # head rail
    if cur > 4:
        g += R(x + 8, top + 4, w - 16, cur, 0, fill=WHITE, sw=2)
        n = int(cur // 12)
        for i in range(1, n + 1):
            g += L(x + 12, top + 4 + i * 12, x + w - 12, top + 4 + i * 12, sw=1.5, stroke=MID)
    g += R(x + 6, top + 4 + cur, w - 12, 9, 3, fill=ACC)  # bottom bar
    return g


def mac(x, y, w, h, title="Sonesse2 Calib"):
    g = R(x, y, w, h, 12, fill=WHITE)
    g += P(f"M{x} {y+30} L{x+w} {y+30}", sw=2)
    for i in range(3):
        g += C(x + 18 + i * 16, y + 15, 4.5, WHITE, INK, 2)
    g += T(x + w / 2, y + 20, title, 12, weight=600, fill=MID)
    return g


CROP = 60  # step pictures have no number column, so the left 60px are cut off


def svg(h, body, title, crop=0):
    w = W - crop
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{crop} 0 {w} {h}" width="{w}" height="{h}" role="img">'
        f'<title>{title}</title><rect x="{crop+1.5}" y="1.5" width="{w-3}" height="{h-3}" rx="18" fill="{PAPER}" stroke="{INK}" stroke-width="{SW}"/>'
        f"{body}</svg>"
    )


def save(name, h, body, title):
    crop = CROP if re.match(r"c\d-\d", name) else 0
    (OUT / f"{name}.svg").write_text(svg(h, body, title, crop))


def sticker(x, y, rot=0, hl=True, big=True):
    g = f'<g transform="translate({x} {y}) rotate({rot})">'
    g += R(0, 0, 340, 232, 14)
    g += T(20, 34, "MOTOR LABEL", 14, "start", fill=MID)
    for i in range(18):
        g += L(222 + i * 5, 18, 222 + i * 5, 40, sw=1 + (i % 3))
    rows = [
        ("EUI48", "4C:C2:06:AA:BB:CC"),
        ("EUI64", "4CC206FFFEAABBCC"),
        ("Install Code", "1A2B 3C4D 5E6F 7081"),
        ("Pin Code", "123456"),
    ]
    for i, (k, v) in enumerate(rows):
        yy = 76 + i * 44
        mark = i in (0, 3) and hl
        if mark:
            g += R(10, yy - 24, 320, 36, 8, fill="#FFE3D0", stroke=ACC)
        g += T(22, yy, k, 15, "start", 700) + T(130, yy, v, 15, "start", 600, mono=True)
    return g + "</g>"


def prog_head(x, y, led=None):
    """Motor head seen from the side: body, end cap, PROG button, light. (x, y) = top-left, 140 x 46."""
    g = R(x, y, 110, 46, 12, fill=GREY) + R(x + 110, y + 8, 22, 30, 5, fill=WHITE)
    g += C(x + 36, y + 23, 13, ACC) + T(x + 36, y + 62, "PROG", 11, weight=700, fill=MID)
    g += C(x + 80, y + 23, 6, ACC if led == "orange" else WHITE, INK, 2.5)
    if led == "orange":
        for dx, dy in ((0, -14), (-11, -9), (11, -9)):
            g += L(x + 80 + dx, y + 23 + dy * 1.0, x + 80 + dx * 1.3, y + 23 + dy * 1.4, sw=2.5, stroke=ACC)
    return g


# ───────────────────────── Hero & sticker chapter ─────────────────────────
b = T(360, 46, "Make your blind move from Home Assistant", 24)
b += T(360, 72, "Set the limits once, over Bluetooth. Then it just works.", 15, weight=600, fill=MID)
b += mac(40, 100, 190, 130, "") + btn(135, 160, "Set limits", True, 120) + T(135, 252, "This app", 14)
b += arrow(240, 165, 280, 165)
b += (
    blind(290, 100, 100, 130, 0.45)
    + P("M410 140 l0 -26 m-8 8 l8 -8 l8 8 M410 190 l0 26 m-8 -8 l8 8 l8 -8", sw=3)
    + T(340, 252, "Your blind", 14)
)
b += arrow(440, 165, 480, 165)
b += (
    R(490, 100, 130, 130, 16)
    + P("M525 150 L555 124 L585 150 V186 H525 Z")
    + R(545, 164, 20, 22, 2, fill=ACC, sw=2)
    + T(555, 252, "Home Assistant", 14)
)
b += char(672, 270, ((-22, -26), (22, 8)), s=0.75)
save("hero", 300, b, "The app sets the blind's limits over Bluetooth, then the blind moves from Home Assistant")

b = sticker(40, 100)
b += T(210, 52, "Find this sticker first", 22)
b += (
    arrow(470, 140, 380, 160)
    + T(480, 146, "Match it to the", 15, "start")
    + T(480, 166, "list in the app", 15, "start")
)
b += arrow(470, 250, 380, 270) + T(480, 256, "Type it into", 15, "start") + T(480, 276, "the app", 15, "start")
b += no(468, 205) + T(490, 210, "Install Code is not the PIN", 14, "start", 600)
save("sticker", 380, b, "A motor label with four lines: EUI48 and Pin Code highlighted, EUI64 and Install Code not")

# where to look
b = ""
tiles = ["Blind's bottom bar", "Motor, tube removed", "Packaging", "Supplier email"]
for i, name in enumerate(tiles):
    x = 22 + i * 175
    b += R(x, 20, 160, 190, 12, fill=WHITE)
    cx = x + 80
    if i == 0:
        b += R(x + 14, 60, 132, 70, 4, fill=GREY) + R(x + 14, 130, 132, 24, 8, fill=ACC)
        b += R(x + 52, 136, 56, 12, 2, fill=WHITE, sw=2) + L(x + 58, 142, x + 102, 142, sw=1.5)
    elif i == 1:
        b += P(f"M{x+14} 70 H{x+146} M{x+14} 150 H{x+146}", sw=2, extra='stroke-dasharray="6 6"')
        b += R(x + 30, 88, 90, 44, 10, fill=GREY) + R(x + 120, 94, 20, 32, 4, fill=WHITE)
        b += R(x + 50, 98, 44, 24, 3, fill=WHITE, sw=2) + C(x + 106, 110, 3, INK, INK, 1)
    elif i == 2:
        b += (
            R(x + 30, 70, 100, 80, 4, fill=GREY)
            + L(x + 30, 94, x + 130, 94)
            + R(x + 62, 108, 40, 28, 3, fill=WHITE, sw=2)
        )
    else:
        b += (
            R(x + 20, 76, 120, 74, 6, fill=WHITE)
            + P(f"M{x+20} 80 L{x+80} 120 L{x+140} 80")
            + L(x + 36, 136, x + 100, 136, sw=2)
        )
        b += T(x + 80, 66, "@", 20, fill=ACC)
    b += T(cx, 238, name, 14, weight=600)
b += (
    R(210, 268, 300, 44, 22, fill=WHITE)
    + R(226, 276, 18, 28, 4, fill=WHITE)
    + C(235, 290, 4, ACC, INK, 2)
    + T(262, 296, "Take a photo of the sticker", 15, "start")
)
save(
    "where",
    330,
    b,
    "Four places the label can be: the blind's bottom bar, the motor with the tube removed, the packaging, a supplier email",
)

# ───────────────────────── Chapter 1: connect ─────────────────────────
b = number(1) + mac(130, 50, 330, 200) + btn(295, 150, "Open the app", True)
b += char(580, 270, ((-30, -20), (30, 10)))
save("c1-1-open", 300, b, "Open the Sonesse2 Calib app")

b = number(2) + R(160, 40, 260, 200, 14, fill=WHITE) + T(290, 90, "Allow Bluetooth?", 18)
b += btn(230, 190, "Don't Allow", False, 110) + btn(350, 190, "Allow", True, 110)
b += arrow(480, 150, 440, 185) + ok(520, 140) + T(520, 190, "Click Allow", 15)
b += T(530, 250, "No Allow = scan finds nothing", 13, weight=600, fill=MID)
save("c1-2-permission", 300, b, "macOS asks to use Bluetooth. Click Allow.")

b = number(3) + btn(220, 90, "Scan", True)
b += R(330, 40, 340, 120, 10, fill=WHITE)
for i, (n, m) in enumerate((("Sonesse2 40 Zigbee", "4C:C2:06:AA:BB:CC"), ("Sonesse2 40 Zigbee", "4C:C2:06:AA:BB:02"))):
    yy = 72 + i * 48
    b += T(350, yy, n, 14, "start", 700) + T(350, yy + 19, m, 13, "start", 600, mono=True)
b += L(340, 100, 660, 100, sw=1.5, stroke=MID)
b += (
    T(180, 245, "Stand near the blind", 14, "start", 600)
    + T(500, 195, "The code under each name", 14, weight=600)
    + T(500, 214, "is its EUI48", 14, weight=600)
)
b += char(120, 270, ((-26, 8), (30, -6)))
save("c1-3-scan", 300, b, "Press Scan. Each motor in the list shows its EUI48 code under its name.")

b = number(4) + sticker(110, 50)
b += R(500, 100, 190, 76, 10, fill=WHITE, extra="")
b += T(515, 128, "Sonesse2 40 Zigbee", 13, "start") + T(515, 154, "4C:C2:06:AA:BB:CC", 14, "start", 700, mono=True)
b += P("M462 127 H492", sw=5) + P("M462 145 H492", sw=5)
b += ok(595, 70) + T(595, 215, "Same code = your motor", 14, weight=700)
save("c1-4-match", 300, b, "Compare the EUI48 on the sticker with the code in the app's list. Pick the identical one.")

b = number(5) + btn(250, 80, "Connect", True) + arrow(250, 104, 250, 146)
b += (
    R(150, 152, 200, 40, 9, fill=WHITE)
    + T(250, 180, "\u2022 \u2022 \u2022 \u2022 \u2022 \u2022", 20)
    + btn(480, 172, "Send PIN", True)
    + arrow(366, 172, 424, 172)
)
b += T(400, 238, "PIN = the Pin Code from the sticker", 16) + T(
    400, 264, "Nothing visible happens after Send PIN. That is normal.", 14, weight=600, fill=MID
)
save("c1-5-pin", 300, b, "Press Connect, type the PIN from the sticker, then press Send PIN.")

b = number(6) + btn(250, 70, "Identify: make it jog", True, 230)
b += blind(440, 40, 130, 180, 0.5)
b += P("M590 110 q14 10 0 20 M600 100 q22 20 0 40", sw=3) + P("M425 110 q-14 10 0 20 M415 100 q-22 20 0 40", sw=3)
b += T(505, 250, "Watch: it moves a little", 15, weight=700)
b += char(130, 270, ((-26, -16), (26, -16)), s=0.95)
save("c1-6-identify", 300, b, "Press Identify. The blind should jog briefly.")

b = number(7) + btn(300, 120, "Yes, the motor jogged", True, 250) + ok(480, 120)
b += T(300, 190, "The app asks what to do next", 16, weight=700)
b += char(610, 270, ((-26, -16), (26, -16)), s=0.95)
save("c1-7-confirm", 300, b, "Press Yes, the motor jogged. The rest of the app unlocks.")

# troubleshooting trio
b = ""
cols = [
    ("Wrong blind moved", "Disconnect,", "pick the other one"),
    ("Nothing moved", "Check the PIN,", "press Send PIN again"),
    ("Motor not listed", "Press PROG briefly,", "move closer"),
]
for i, (h, l1, l2) in enumerate(cols):
    x = 20 + i * 232
    b += R(x, 20, 216, 260, 12, fill=WHITE) + T(x + 108, 52, h, 16)
    if i == 0:
        b += blind(x + 30, 78, 70, 100, 0.3) + blind(x + 116, 78, 70, 100, 0.6) + no(x + 65, 80) + ok(x + 151, 80)
    elif i == 1:
        b += blind(x + 78, 78, 70, 100, 0.0) + T(x + 36, 125, "?", 40, fill=ACC) + T(x + 180, 125, "?", 40, fill=ACC)
    else:
        b += mac(x + 28, 82, 160, 90, "") + T(x + 108, 138, "(empty)", 14, fill=MID, weight=600)
    b += T(x + 108, 212, l1, 14, weight=600) + T(x + 108, 232, l2, 14, weight=600)
save("c1-help", 300, b, "Three problems: the wrong blind moved, nothing moved, the motor is not in the list")

# ───────────────────────── Chapter 2: calibrate ─────────────────────────
b = number(1) + btn(330, 90, "Start", True, 150)
b += T(330, 150, "Always first", 18) + T(330, 176, "Without it nothing you save is kept", 14, weight=600, fill=MID)
b += blind(540, 50, 110, 170, 0.5)
save("c2-1-start", 300, b, "Press Start first.")

b = number(2) + blind(150, 36, 150, 230, 0.8)
b += (
    arrow(375, 90, 375, 200)
    + btn(520, 90, "Down", False, 120)
    + T(520, 150, "Hold it", 18)
    + T(520, 175, "Step 100, then about 10 and tap", 14, weight=600)
)
b += T(375, 232, "Stop here", 15, weight=700)
save("c2-2-down", 300, b, "Hold Down until the blind is where it should stop when closing.")

b = number(3) + blind(150, 36, 150, 230, 0.8) + btn(480, 110, "Save bottom", True, 190) + ok(610, 110)
b += T(480, 170, "Bottom saved", 16)
save("c2-3-lower", 300, b, "Press Save bottom.")

b = number(4) + blind(150, 36, 150, 230, 0.05)
b += (
    arrow(375, 200, 375, 90)
    + btn(520, 90, "Up", False, 120)
    + T(520, 150, "Hold it", 18)
    + T(520, 175, "Step 100, then about 10 and tap", 14, weight=600)
)
b += T(375, 232, "Stop here", 15, weight=700)
save("c2-4-up", 300, b, "Hold Up until the blind is where it should stop when opening.")

b = number(5) + blind(150, 36, 150, 230, 0.05) + btn(480, 90, "Save top", True, 190) + ok(610, 90)
b += (
    P("M345 120 q-14 10 0 20 M335 110 q-22 20 0 40", sw=3)
    + T(480, 150, "The blind moves by itself", 16)
    + T(480, 172, "= both stops saved", 16)
)
save("c2-5-upper", 300, b, "Press Save top. The blind moves on its own to confirm.")

b = ""
b += R(20, 20, 330, 260, 12, fill=WHITE) + R(370, 20, 330, 260, 12, fill=WHITE)
b += ok(50, 50) + T(185, 56, "Order", 17)
for i, t in enumerate(("1 Start", "2 Save bottom", "3 Save top")):
    b += btn(185, 100 + i * 50, t, False, 250)
b += no(400, 50) + T(535, 56, "Top first", 17)
for i, t in enumerate(("Save top", "Save bottom")):
    b += btn(535, 100 + i * 50, t, False, 250)
b += T(535, 235, "Looks fine, but nothing is stored", 13, weight=600, fill=MID) + T(
    535, 256, "No error is shown", 13, weight=600, fill=MID
)
save("c2-order", 300, b, "Right order: start capture, lower, upper. Wrong order silently fails.")

b = number(6) + R(130, 140, 560, 120, 12, fill=WHITE)
b += (
    T(160, 170, "Position", 13, "start", 600, fill=MID)
    + L(230, 166, 560, 166, sw=4, stroke=GREY)
    + C(340, 166, 10, WHITE)
)
for i, t in enumerate(("Open", "Up", "Stop", "Down", "Close")):
    b += R(150 + i * 107, 194, 97, 50, 9, fill=ACC if t in ("Open", "Close") else WHITE) + T(
        198 + i * 107, 225, t, 15, fill=WHITE if t in ("Open", "Close") else INK
    )
b += T(410, 90, "Now try Open, Close and the slider", 18) + T(
    410, 114, "They work only after both limits are saved", 13, weight=600, fill=MID
)
save("c2-7-test", 300, b, "Test with Open, Close and the position slider in the bottom bar.")

# ───────────────────────── Chapter 3: Zigbee ─────────────────────────
b = number(1) + R(140, 50, 300, 190, 12, fill=WHITE) + T(290, 88, "Home Assistant (ZHA)", 16)
b += T(290, 124, "Settings &gt; Devices &amp; Services", 13, weight=600) + T(
    290, 146, "&gt; Zigbee Home Automation", 13, weight=600
)
b += btn(290, 196, "Add device", True, 150)
b += (
    T(560, 110, "zigbee2mqtt:", 14)
    + btn(560, 160, "Permit join", False, 140)
    + T(560, 210, "Leave it open", 15, weight=700)
)
save("c3-1-pairing", 300, b, "Open pairing in Home Assistant: ZHA Add device, or zigbee2mqtt Permit join.")

b = R(110, 24, 280, 252, 14, fill=WHITE) + R(410, 24, 280, 252, 14, fill=WHITE)
b += C(138, 52, 15, ACC) + T(138, 58, "A", 17, fill=WHITE) + T(250, 58, "From the app (tested)", 16)
b += (
    R(130, 90, 240, 30, 7, fill=WHITE, sw=2)
    + R(140, 98, 14, 14, 3, fill=ACC, sw=2)
    + T(164, 110, "I understand\u2026", 13, "start", 600)
)
b += (
    btn(250, 160, "Leave network\u2026", False, 190)
    + T(250, 214, "Type yes-leave,", 14, weight=600)
    + T(250, 234, "press Leave Zigbee network", 14, weight=600)
)
b += C(438, 52, 15, ACC) + T(438, 58, "B", 17, fill=WHITE) + T(550, 58, "With the PROG button", 17)
b += prog_head(480, 96) + arrow(517, 78, 517, 106)
b += T(550, 182, "Hold until the blind", 14, weight=600) + T(550, 202, "moves up and down ONCE", 14, weight=600)
b += T(550, 226, "then let go", 14, weight=600) + T(550, 252, "Not tested", 14, weight=700, fill=ACC)
save("c3-2-ab", 300, b, "Two ways to make the motor leave its own network: A from the app, B with the PROG button")

b = number(3) + R(140, 50, 300, 190, 12, fill=WHITE) + T(290, 88, "New device found", 16)
b += blind(236, 108, 50, 80, 0.4) + T(290, 215, "Sonesse2 40 Zigbee", 13, weight=600) + ok(410, 80)
b += T(570, 130, "Give it a name,", 15) + T(570, 152, "then try Open", 15) + T(570, 174, "in Home Assistant", 15)
save("c3-3-found", 300, b, "The motor shows up in Home Assistant as a new device.")

# the PROG button: three equal panels
b = ""
panels = [
    ("Press briefly", "wake up, for Bluetooth", None, "1", "light: green", "Then press Scan", "", False),
    (
        "Hold until it moves ONCE",
        "then let go: pairing mode",
        "orange",
        "1",
        "light blinks orange",
        "Ready for 3 minutes",
        "For Somfy remotes",
        False,
    ),
    (
        "Keep holding",
        "until it moves THREE times",
        None,
        "3",
        "",
        "EVERYTHING IS ERASED",
        "Limits, remotes, settings",
        True,
    ),
]
for i, (t1, t2, led, n, ledtxt, r1, r2, bad) in enumerate(panels):
    x = 20 + i * 232
    b += R(x, 16, 216, 290, 14, fill="#FFE3D0" if bad else WHITE, sw=5 if bad else SW)
    b += T(x + 108, 46, t1, 14 if len(t1) > 20 else 16) + T(x + 108, 68, t2, 13, weight=600, fill=INK if bad else MID)
    b += prog_head(x + 36, 96, led) + arrow(x + 72, 84, x + 72, 108)
    b += blind(x + 36, 168, 56, 64, 0.5)
    b += P(f"M{x+112} 196 l0 -20 m-7 7 l7 -7 l7 7 M{x+112} 206 l0 20 m-7 -7 l7 7 l7 -7", sw=3)
    b += T(x + 160, 210, "x" + n, 30, "start", 700, fill=ACC if not bad else INK)
    if ledtxt:
        b += T(x + 108, 252, ledtxt, 13, weight=600)
    b += T(x + 108, 274 if ledtxt else 262, r1, 14) + T(x + 108, 293 if ledtxt else 282, r2, 13, weight=600)
    if bad:
        b += no(x + 190, 40)
b += T(360, 326, "Watch the blind, not the clock: Somfy gives no times in seconds.", 14, weight=700)
save(
    "prog",
    345,
    b,
    "Three presses of the PROG button: brief press wakes Bluetooth, hold until one move pairs for Zigbee, keep holding until three moves erases everything",
)

if __name__ == "__main__":
    print("wrote", len(list(OUT.glob("*.svg"))), "svgs")
