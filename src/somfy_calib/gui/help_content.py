"""Help walkthroughs.

Written from the reference repo's own documented workflows (README "Typical Workflows",
the ``wizard`` command at ``.ino`` line 1768) plus the domain context. Where the reference
is uncertain, this text says so rather than overstating.
"""

from __future__ import annotations

from .. import __version__

_STYLE = """
<style>
  body { font-family: -apple-system, 'SF Pro Text', sans-serif; font-size: 14px; line-height: 1.5; }
  h2 { font-size: 18px; margin-top: 4px; margin-bottom: 4px; }
  h3 { font-size: 15px; margin-top: 20px; margin-bottom: 4px; }
  p  { margin: 8px 0; }
  li { margin: 6px 0; }
  code { font-family: 'SF Mono', Menlo, monospace; font-size: 13px; }
  .lead { color: @LEAD@; }
  .warn { border-left: 3px solid @WARN@; padding: 2px 0 2px 12px; margin: 12px 0; }
  .note { border-left: 3px solid @NOTE@; padding: 2px 0 2px 12px; margin: 12px 0; }
</style>
"""

# The three @…@ colours are filled in by HelpDialog from the active palette, so the help text follows
# the theme instead of carrying colours that suit only one of them.
STYLE_KEYS = ("@LEAD@", "@WARN@", "@NOTE@")

LIMITS_TITLE = "Bluetooth: configure upper/lower limits"

LIMITS_HTML = _STYLE + """
<h2>Set the upper and lower limits over Bluetooth</h2>
<p class="lead">A Sonesse2 motor with no end limits stays on the Zigbee network and blinks when you
send it commands, but <b>silently ignores every movement command</b>. Setting both limits fixes that.</p>

<h3>Before you start</h3>
<ul>
  <li>Find the <b>PIN</b> on the motor's label. It is not the Zigbee install code.</li>
  <li>Nothing else may be connected to the motor over Bluetooth: a phone or an ESPHome proxy
      holding the link blocks this app.</li>
  <li>Stand within a few metres of the motor.</li>
  <li><b>The motor does not advertise all the time.</b> If a scan finds nothing, press the PROG
      button on the motor head <b>briefly</b> (holding it can erase the limits, see the PROG topic),
      or power-cycle the motor and scan at once.</li>
</ul>

<h3>First time with this motor</h3>
<p>Do the read-only steps first: scan with the filter unticked, connect, then press
<b>Read device info</b> on the Device page. None of these change anything on the motor.</p>

<h3>1. Connect</h3>
<ul>
  <li>On <b>Connect</b>, press <b>Scan</b>, select the motor and press <b>Connect</b>.</li>
  <li>Two motors can share a name. Match the code under the name to the <b>EUI48</b> on the label.</li>
</ul>
<div class="note"><b>Pick the motor from a scan.</b> macOS cannot connect by MAC address.</div>

<h3>2. Send the PIN and check</h3>
<ul>
  <li>Type the PIN, press <b>Send PIN</b>, then press <b>Identify</b>. <b>The motor should jog
      briefly.</b></li>
  <li>If it jogged, press <b>Yes, the motor jogged</b>. The rest of the app stays locked until you do.</li>
</ul>
<div class="warn"><b>Identify is the only real confirmation.</b> The motor sends nothing back when
you send the PIN, so a wrong PIN looks exactly like a right one. If the motor does not jog, the PIN is
probably wrong and nothing after this will work.</div>

<h3>3. Start</h3>
<p>On <b>Calibrate</b>, press <b>Start</b>. Without it the motor accepts a stop but does not keep it,
and gives no error. Do the bottom first, then the top: saving the top first was tried on a real
motor and did not work.</p>

<h3>4. Save the bottom</h3>
<p>Hold <b>Down</b> in the bar at the bottom of the window until the blind is where it should stop.
Use a step of 100 to cover ground, then about 10 and tap. Press <b>Save bottom</b>.</p>

<h3>5. Save the top</h3>
<p>Hold <b>Up</b> until the blind is where it should stop, then press <b>Save top</b>.</p>
<div class="note"><b>The blind should now move a little by itself.</b> That is how the motor says both
stops are saved. There is no separate command to stop or finish. If it does not move, press
<b>Start again</b>. To double-check, read the <code>motor</code> file under Config Files:
<code>LiftRange</code> should be a number, not <code>null</code> or <code>0</code>.
Ticks on the Calibrate page appear only when the motor <i>accepts</i> a command, not when you press the button.</div>

<h3>Only changing one end?</h3>
<p>Save both, but move only one. Saving a single end on its own has not been shown to work. For a new top,
press <b>Close</b>, then <b>Start</b> and <b>Save bottom</b> straight away. For a new bottom, set it, go
back up to the old top and save that.</p>

<h3>6. Direction</h3>
<p>If Up moves the blind down, pick the other <b>Direction</b> on the Calibrate page <b>before</b> you
save the stops.</p>

<h3>7. Check</h3>
<ul>
  <li>Press <b>Open</b> and <b>Close</b> in the bar at the bottom of the window. If the motor follows
      them, the limits took.</li>
  <li>Then try a movement from Home Assistant / ZHA.</li>
</ul>

<h3>If Zigbee still does not move the motor</h3>
<ul>
  <li>Power-cycle the motor.</li>
  <li>The motor may have left the Zigbee network. Enable permit-join on your coordinator and let it rejoin.</li>
  <li>Check <code>configStatus</code> (attribute 7, cluster 258). <b>Bit 0 must be set</b>: an odd value
      means operational.</li>
</ul>

<h3>Venetian blinds and tilt</h3>
<p>If tilt does not work, look at the <code>Application</code> field of the <code>motor</code> file under
Config Files. A Venetian motor shipped as <code>Roller</code> has tilt disabled. Changing it resets
<code>LiftRange</code> and <code>TiltRange</code>, so power-cycle the motor and set the limits again.</p>
<div class="warn">The tilt flow is <b>EXPERIMENTAL</b>: start range capture, jog the tilt through its full
travel both ways, then press <b>Save full</b>. The tilt jog command was recovered from the TaHoma Pro app
but never confirmed to move a motor. If nothing happens, try <b>Slats do not move? Try the other mode</b>.</div>
"""

ZHA_TITLE = "Move to ZHA / Zigbee config"

ZHA_HTML = _STYLE + """
<h2>Getting the motor onto your Zigbee network</h2>
<p class="lead">Two things must be true before a Sonesse2 works in Home Assistant: it is <b>joined to your
Zigbee network</b>, and it has <b>valid end limits</b>. A motor that is joined but not calibrated shows up
in ZHA, blinks, and refuses to move.</p>

<h3>1. New motors run their own network</h3>
<p>A new Somfy motor will not join yours while it runs its own. Connect over Bluetooth, then use
<b>Leave network</b> on the Zigbee page so it can look for another one.</p>

<h3>2. Open permit-join on your coordinator</h3>
<ul>
  <li><b>ZHA:</b> Settings, Devices &amp; Services, Zigbee Home Automation, <i>Add device</i>.</li>
  <li><b>zigbee2mqtt:</b> enable "Permit join" in the frontend.</li>
</ul>
<p>Open it first, or straight after Leave network, so the motor finds an open network.</p>

<h3>3. After a factory reset</h3>
<p>A factory reset also drops the motor off its network. It tries to join a network for about three
minutes (LED blinking amber), so enable permit-join within those three minutes.</p>

<h3>4. Make sure the limits are set</h3>
<p>Once the motor appears in ZHA it still will not move without both limits. Use the limits walkthrough in
this menu. To check from the Zigbee side, read <code>configStatus</code> (attribute 7, cluster 258):
an odd value means the motor considers itself calibrated.</p>

<h3>5. If it still misbehaves</h3>
<ul>
  <li>Power-cycle the motor after calibration.</li>
  <li>Re-interview or re-pair the device in ZHA, especially after changing <code>Application</code>
      from Roller to Venetian.</li>
  <li><code>windowCoveringType</code> (attribute 0): <code>0</code> Roller, <code>8</code> Venetian.
      A Venetian reporting 0 still has <code>Application</code> set to Roller.</li>
  <li><code>windowCoveringMode</code> (attribute 23): write <code>2</code> to enable calibration mode,
      <code>0</code> to disable. You should not normally need this; setting the limits over Bluetooth
      is the supported path. Via zigbee2mqtt:
      <code>mosquitto_pub -t 'zigbee2mqtt/DEVICE/set' -m
      '{"write":{"cluster":258,"options":{},"payload":{"23":{"value":2,"type":24}}}}'</code></li>
</ul>

<div class="note"><b>Uncertain.</b> Changing <code>Application</code> or finishing a range calibration can
make the motor leave the Zigbee network on its own. If it disappears from ZHA, enable permit-join and let
it rejoin.</div>
<div class="note">These steps happen on your coordinator. This app can only tell the motor to leave its
current network.</div>
"""

BUTTON_TITLE = "The button on the motor (PROG)"

BUTTON_HTML = _STYLE + """
<h2>The button on the motor</h2>
<p class="lead">The motor head has one button, PROG, next to a small light. How long you hold it
decides what it does, so watch the blind, not the clock. Somfy gives no times in seconds.</p>

<h3>Press briefly: wake up, for Bluetooth</h3>
<p>The blind moves up and down once and the light is green for 2 seconds. Now press <b>Scan</b> in
this app. If the motor has no limits or is not paired, it also becomes ready to pair for 3 minutes
and the light blinks orange.</p>

<h3>Hold until it moves once: pairing mode</h3>
<p>Hold PROG until the blind moves up and down
<b>once</b> and the light blinks orange, and <b>let go</b>. The motor is in pairing mode for
3 minutes. Somfy describes this for its own remotes and app; it is <b>not tested</b> with Home
Assistant. <b>Leave network</b> on the Zigbee page is the tested way.</p>

<div class="warn"><b>Keep holding until it moves three times: everything is erased.</b> Limits,
paired remotes and settings are all gone, and you have to set the limits again.</div>

<div class="note"><b>Where this comes from.</b> The presses, lights and movements are from Somfy's
manual for the Sonesse2 28 Zigbee Li-ion (5178497A); other models may differ. The manual describes
pairing with Somfy's own remotes and app, not Home Assistant, and does not say which press turns on
Bluetooth.</div>
"""

ABOUT_TITLE = "About this port"

ABOUT_HTML = _STYLE + f"<h2>About</h2><p>Version {__version__}</p>" + """
<p>A desktop port of the <a href="https://github.com/magik6k/somfy-sonesse2-ble-calib-tool-esp">ESP32 serial-CLI
tool</a> for Somfy Sonesse2 Zigbee motors,
using the computer's own Bluetooth radio instead of an ESP32. Tested on macOS. It should also run on Linux, but
nobody has tried it there with a real motor yet. Not affiliated with or endorsed by Somfy.</p>

<h3>Where the protocol came from</h3>
<p>Every UUID, byte sequence and command in this app was extracted from the reference
implementation's source, not invented. That reference in turn credits
<a href="https://mrmelair.com/2024/07/10/hacking-the-somfy-sonesse2-zigbee-motors/">mrmelair</a>,
who recovered the protocol by decompiling the TaHoma Pro Android app.</p>
<p>See <code>docs/PROTOCOL.md</code> in the project for the line-by-line provenance of each
operation and a per-operation confidence table.</p>

<h3>What the labels mean</h3>
<p>Most functions have no label: someone ran them on a real motor and saw them work.</p>
<p><b>UNTESTED</b>: copied from Somfy's own app and should work, but there is no report of anyone
seeing it work on a real motor. Check that the blind did what you expected.</p>
<p><b>EXPERIMENTAL</b>: an educated guess. It may do nothing, or something you did not expect.</p>
<p>Point at a label to see what it means.</p>

<h3>macOS and MAC addresses</h3>
<p>CoreBluetooth hides real MAC addresses behind an identifier unique to each Mac, so unlike
the ESP32 tool this app cannot, on a Mac, target a motor by MAC — you must pick it from a scan. The BLE
MAC shown in Device Info is derived from the Zigbee EUI64 and is for cross-referencing with
zigbee2mqtt or ZHA only.</p>
"""


__all__ = [
    "ABOUT_HTML",
    "ABOUT_TITLE",
    "BUTTON_HTML",
    "BUTTON_TITLE",
    "LIMITS_HTML",
    "LIMITS_TITLE",
    "ZHA_HTML",
    "ZHA_TITLE",
]
