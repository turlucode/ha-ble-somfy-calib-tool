# Design notes

Two directions were explored in a dedicated design pass before any UI code was written.
This records both, why one won, and the technical decisions that follow from it.

## The constraints that shaped everything

1. **The user is standing at a blind, holding a laptop.** Their eyes are on the fabric,
   not the screen. Jog controls must be in a fixed position, large, and findable by
   muscle memory — they must not move when you navigate elsewhere.
2. **The app is really one linear procedure**: scan → select → PIN → connect →
   authenticate → range start → jog → set lower → jog → set upper → direction. Config
   files, Zigbee and raw BLE are side quests and should not be presented as peers of the
   main flow.
3. **About half the command surface is unverified.** Of ~30 characteristics the reference
   documents, only nine are marked as tested on hardware. Confidence cannot be a footnote,
   but it also cannot be a badge on every single button or the UI becomes a rash.
4. **Every operation is slow and can silently do nothing.** The motor needs ~1.8 s between
   config-file steps, and a mis-sent command produces no error — just no movement. The log
   is therefore not a debug panel, it is the *primary feedback channel*, and it gets
   permanent space.
5. **The failure mode is expensive.** A stray factory reset on a motor buried in a blind
   tube head is a very bad afternoon.

## Direction A — "Console" (chosen)

A dense, dark-first instrument console. Fixed header with a connection stepper, a left
nav rail, a centred single content column, and a permanent right-hand log column. A jog
bar pinned to the bottom of the content column that never moves or disappears.

Visual identity comes from three background tones (`base` / `raised` / `inset`), 1 px
hairline borders, small radii (6 px controls, 10 px panels) and typography. **No drop
shadows anywhere except modals.**

## Direction B — "Workbench" (rejected)

A macOS-native-forward, light-first document app: unified toolbar, grouped source list,
persistent right-hand inspector, bottom log drawer, and a detachable floating movement
HUD. Softer — 12 px card radii, real elevation, indigo accent. Limits set through a modal
sheet wizard. Confidence handled by a global "Verified only" filter that *hides*
experimental controls.

## Why A won

**It is buildable properly.** B's entire identity rests on soft elevation and a
frameless floating HUD, which are precisely Qt Widgets' two weakest areas.
`QGraphicsDropShadowEffect` forces widgets onto a raster path, visibly degrades subpixel
text rendering on macOS, and produces square shadow corners against QSS `border-radius`.
A frameless always-on-top panel with a hand-rolled drag implementation is a multi-day
tarpit that still ends up feeling slightly wrong. Direction A needs none of it — hairlines,
flat fills and small radii are things QSS does natively and reliably. The failure mode of A
is "austere"; the failure mode of B is "almost-macOS, slightly off", which is worse.

**It is right for the physical use context.** A jog bar in a fixed screen position beats
a floating HUD you have to locate, and beats a modal wizard that owns the screen.

**It is right for the confidence problem.** B hides experimental controls by default. For
a reverse-engineering tool whose entire audience wants exactly those controls, that is
backwards, and a mode that changes which buttons exist makes the app harder to explain.
A treats confidence as always-visible metadata.

**It is right for the log.** A permanent tall right-hand column shows ~30 lines; a bottom
drawer shows ~8, and gets collapsed and then forgotten.

### Borrowed from B

- The **Inspector** idea: the motor's vital signs live in a compact always-visible block
  at the top of the log column, not buried in a section you have to navigate to. It carries
  state, device, firmware, EUI64 and battery.

  The original sketch also listed *position* and *direction*. Neither is there, and neither
  should be: **the motor does not report either over BLE.** Position is only ever the last
  value this app commanded, and rotation direction is write-only — the reference never
  reads it back. Putting either in a panel of otherwise-real readings would present a guess
  as a measurement, which is the exact failure this app's confidence system exists to
  prevent. Commanded position is shown in the Calibrate section instead, explicitly
  labelled as "last commanded, not a live reading".
- The **interstitial** before destructive controls: better than a plain collapsed section,
  so the Danger Zone disclosure control reads as a warning rather than a disclosure
  triangle.

## Confidence signposting

Badging every control was rejected. The rule is **badge the minority**:

- Each panel carries one badge in its header reflecting its dominant tier.
- Individual controls are badged only when they differ from their panel.
- Experimental panels additionally get a 3 px amber left border and a tinted header, so
  the distinction reads at a glance without reading the word.

Three user-facing tiers, mapped from the reference's four-star scale (see PROTOCOL.md):
**TESTED** (run on hardware; shown without a badge), **UNTESTED** (recovered from the TaHoma
Pro APK) and **EXPERIMENTAL** (guessed from context, or purpose unknown). The
tooltip on every badge states which of the four underlying grades applies and why.

## Destructive actions

The user asked for a checkbox plus a confirmation dialog. Implemented as both, in series,
and strengthened with a third gate borrowed from the reference CLI:

1. The Danger Zone panel is **collapsed on every launch** (deliberately not remembered),
   showing only a warning-styled disclosure button.
2. An **"I understand this is destructive" checkbox** arms the buttons. Unchecked, they
   are disabled.
3. A **modal dialog** lists the consequences in plain language and requires typing the
   exact token (`yes-reset`, `yes-leave`, `yes-delivery`) before its confirm button
   enables.

Typed tokens beat hold-to-confirm because they force you to assert *which* destructive
thing you meant, and they preserve continuity with the ESP32 CLI these users already know.
Buttons are outline-only, never filled red — a filled red button reads as "the primary
action here".

Delivery mode is grouped with the destructive actions even though the reference treats it
as merely a danger-zone command: if the motor's physical button is inside the blind tube,
it is effectively unrecoverable.

## The connect flow

Three numbered steps: pick the motor, send the PIN, see it jog. Only the steps you can act on
are open; finished ones collapse to a line. Laid out all at once, Connect, the PIN and Identify
were below the fold at the minimum window size. Step 2 is ticked only once the jog is
confirmed, because a wrong PIN is indistinguishable from a right one until then.

Locked items in the nav rail are grey but still clickable: a dead click explains nothing,
whereas the section says what is missing.

## The limits flow

An **inline vertical stepper in a dedicated Calibrate section**, not a modal wizard.

A modal would cover the log, and the technician needs to watch the log and the blind at
once and be able to duck into Raw BLE mid-procedure when something doesn't move. But
unguided buttons lose people, because the ordering matters — `range start` before
`set limit` is not obvious.

So: one card with one picture of the blind, one sentence and one main button for the current
step (Start, Bottom, Top, Check). Earlier versions showed four text-heavy cards at once, and
people could not tell what to press or whether they were finished.

The order is enforced, and the reasoning is worth recording:

- Both of the reference's worked examples run `range start` → `limit down` → `limit up`, and
  it never does it in any other order.
- Setting the upper limit first was confirmed on a real motor not to take.
- Crucially, an out-of-order limit **fails silently**. The motor accepts the write and
  discards it; there is no error. So leaving the button enabled does not preserve an escape
  hatch — it only lets someone spend a full calibration run believing it worked.

An escape hatch is only worth keeping when the user can tell whether they succeeded. Here
they cannot, so the sequence is enforced: range capture enables the lower limit, and the
lower limit enables the upper. Direction stays free, since it can legitimately be corrected
at any point. Raw BLE remains available for anyone who genuinely wants to override this.

**The motor jogs by itself when the upper limit lands** — observed on hardware, not
documented in the reference. That jog is the completion signal, and the app now says so
before it happens, so its absence is meaningful rather than ambiguous.
The Check step asks the user whether they saw it, because the app cannot see it.

The picture shows the step, not the blind's position: the motor does not report that.

A separate Venetian tilt-range stepper sits below it, collapsed and badged EXPERIMENTAL,
because the reference is explicit that tilt uses a *different* flow (`range start` → jog
both ends → `range full`) and does **not** use set-limit at all.

## asyncio ↔ Qt bridge: dedicated BLE thread (not qasync)

**Chosen: a dedicated worker thread running its own asyncio event loop**, with Qt signals
as the only channel between it and the GUI.

`qasync` was the alternative — it replaces Qt's event loop with an asyncio-driven one so
`async def` slots work directly. It is less code. It was rejected because:

- **It puts BLE work on the GUI thread.** Bleak on macOS dispatches CoreBluetooth
  callbacks that can block for hundreds of milliseconds. On a shared loop that is a frozen
  window. The config-file flow deliberately sleeps 1.8 s between steps; on a shared loop
  every one of those is a stall unless every single call site is perfectly non-blocking.
- **It couples the app's liveness to a third-party loop integration.** If qasync's
  integration misbehaves on a given PySide6/macOS combination, the whole UI is affected,
  not just Bluetooth.
- **The interface we actually want is narrow.** The GUI needs to submit a coroutine and
  receive a result or an error. That is one method and a handful of signals — not enough
  surface to justify restructuring the event loop.

The implementation is `somfy_calib.ble.worker.BleWorker`: a `QThread` that owns an
`asyncio` loop, exposes `submit(coro_factory) -> None` (thread-safe, via
`run_coroutine_threadsafe`) and emits Qt signals for completion, failure, log lines, scan
results and disconnects. Qt signals are queued across threads automatically, so every GUI
update lands on the GUI thread with no manual marshalling. The protocol layer stays pure
async and knows nothing about Qt.

The cost is that GUI code cannot `await`; it submits work and handles a signal. For an
app whose operations are all fire-and-observe, that is the natural shape anyway.

## Tokens, QSS and theming

- `app.setStyle("Fusion")`. The macOS native style ignores large parts of QSS —
  particularly button backgrounds — and Fusion is the correct base for a fully custom look.
- **One global stylesheet** applied at `QApplication` level, generated from a `Palette`
  dataclass. No per-widget stylesheets.
- Variants are dynamic properties (`variant`, `confidence`, `state`) rather than separate
  classes, so one `QPushButton` serves primary/ghost/danger/jog/chip. Because Qt does not
  restyle on a property change after polish, every change goes through one
  `set_prop()` helper that unpolishes and repolishes.
- `QPalette` is set alongside the stylesheet — QSS does not reach the text cursor colour,
  selection colour, or tooltip base.
- Light and dark are both built from day one. A dark theme retrofitted later always has
  two panels with the wrong background.
- Theme follows the system by default via `QStyleHints.colorSchemeChanged`, with a
  System/Light/Dark/Paper override persisted in QSettings. Paper is the printed guide's look
  (warm paper, ink outlines, orange). It differs only in palette values, including the outline
  width; the stylesheet template and all control sizes are shared.

### Icons: drawn, not shipped

No asset files. Around a dozen primitives (chevron, lock, warning triangle, check, jog
arrows, stop, dot, battery, copy, trash, refresh) are painted with `QPainter` into cached
`QIcon`s, colour-parameterised so theme switching is free. Uniform 1.6 px strokes with
round caps and joins on a 16 px optical grid — that consistency is most of why SF Symbols
look coherent, and it is reproducible without them. (SF Symbols itself is not licensed for
use as a font outside Apple's frameworks, so it is not an option.)

Unicode glyphs are used only for decorative marks, and only ones that render as text on
macOS. Where `⚠` or `✓` appear, they carry the `︎` text-presentation selector,
without which macOS substitutes colour emoji.

Two rendering traps in this approach, both hit during development and both now covered by
`tests/test_icons.py`:

- `QPixmap.setDevicePixelRatio()` **already** makes QPainter work in logical coordinates.
  Adding a `painter.scale()` on top draws every glyph at double size, so only its top-left
  quadrant lands inside the pixmap. Nothing failed — the icons simply came out as clipped
  fragments.
- A glyph that reads fine at 32 px can vanish at 14 px. The refresh arrowhead, drawn as a
  stroked chevron, degraded into a plain "C" at nav-rail size; it had to become a filled
  triangle sized against the 16 px case.

The tests therefore assert rendered *pixels*, not call counts: every icon must paint
something, stay inset from the canvas edges, stay centred, and survive every size the app
actually requests (14/15/16/18/20/26). Reintroducing the double-scale bug fails 60 of
them.

## Two more QSS traps, found in review

Both were invisible to every API-level test and only showed up under a pixel probe. They
are now covered by `tests/test_gui.py`.

**A plain `QWidget` *does* honour a stylesheet `background-color`.** The global sheet sets
`QWidget { background-color: bg_base }`, so `Panel`'s untagged body host painted the page
colour over the card — flattening every panel in the app and squaring off its rounded
bottom corners. The body now carries `objectName="PanelBody"` and an explicit transparent
rule. The universal `QWidget` background rule is the root cause and will bite again; any
new container inside a styled frame has to opt out.

**Qt does not clamp `border-radius` to half the box.** The CSS idiom of a very large radius
for a pill shape does not work — an oversized radius degrades to *square* corners. `R_PILL
= 999` therefore rendered every confidence badge, the device chip and the log filter chips
as plain rectangles, silently flattening the app's primary confidence signal. Replaced with
real half-heights (`R_BADGE = 9`, `R_CHIP = 11`).

A related one-value-property collision: `role` holds a single value, so setting
`role="danger"` on a label that already had `role="title"` dropped the 20px/600 sizing —
on the heading of the factory-reset confirmation. Colour variants now use a separate `tone`
property.

## Why the BLE thread is a plain `threading.Thread`, not a `QThread`

`QThread` exists to run a *Qt* event loop. This thread runs an asyncio loop instead, so
`QThread.run` had to be replaced wholesale and `quit()` was a documented no-op — it was
contributing nothing but a hazard.

The hazard is that destroying a `QThread` whose thread is still running aborts the process
("QThread: Destroyed while thread is still running"). Two rounds of review were spent
patching around that, and every escape turned out to be worse than the thing it prevented:

- `QThread.terminate()` is `pthread_cancel`. On macOS a Python loop blocked in `kevent()`
  sits on a cancellation point, so it can genuinely fire — cancelling a CPython thread at an
  arbitrary instruction. If it held the GIL at that moment, the GIL is never released and
  the **whole interpreter deadlocks**, GUI included. That converts a crash on quit into an
  app that hangs forever and must be Force Quit.
- Keeping a reference to the thread avoids the abort, but `setParent(None)` hands ownership
  to Python, whose module globals are cleared during finalization — so the abort simply
  moved from shutdown to process exit.
- An `atexit` hook calling `os._exit()` did work, but "skip interpreter finalization" is a
  large hammer to keep in a codebase for a problem that need not exist.

A daemon `threading.Thread` removes the failure class structurally: there is no C++ object
to destroy, and the interpreter reaps daemon threads at exit without warning or ceremony.
If the thread ever fails to join, `shutdown()` simply logs and moves on.

**Qt signals still queue correctly.** Queuing depends on the *receiver's* thread affinity,
not on the emitter being a `QThread`. Verified directly: work runs on `somfy-ble`, slots are
delivered on `MainThread`, and nothing arrives inline before the event loop turns.

## Shutdown

`shutdown()` originally ignored `QThread.wait()`'s return value. That is not survivable: Qt
aborts the process ("QThread: Destroyed while thread is still running") if the object
outlives a running thread, so quitting during a stalled BLE teardown crashed rather than
closed. Three changes:

- The loop thread's own drain is **time-bounded** (`asyncio.wait(..., timeout=1s)`). An
  unbounded `gather()` there is what turned a task that swallows `CancelledError` into a
  thread that never exits.
- `start()` blocks until the loop exists, so a shutdown arriving first cannot see
  `_loop is None`, return early, and leave the thread running.
- If a thread still refuses to stop, it is **abandoned rather than destroyed** — detached
  from its parent and kept in a module-level list. Leaking a thread until process exit is
  strictly better than aborting the user's session.

In-flight tasks are also cancelled before the disconnect is submitted; otherwise quitting
mid-config-write interleaved a disconnect into the WriteData sequence, through the one door
that bypassed `submit()`'s single-in-flight rule.

## The GUI never reads the client's state directly

`SomfyClient.state` reaches `BleakClient.is_connected`, which on macOS sends a message to a
`CBPeripheral` owned by the BLE thread — a framework with no thread-safety guarantee. The
GUI originally called it on every state refresh. `BleWorker` now keeps a snapshot
(`worker.state`, `worker.auth_confirmed`) refreshed on the BLE thread, and the GUI reads
only that. This restores the intended contract that Qt signals are the *only* channel
between the two threads.

## Settings

`QSettings` under org `tasoglou` / app `somfy-calib`. Persisted: last device identifier
and name, PIN, last jog step, filter checkbox, theme preference, window geometry and
splitter sizes.

The **PIN is stored but never defaulted in source and the field starts empty on a fresh
install**. It is stored in plain text in the app's settings file — this is stated in
TECHNICAL.md rather than dressed up, since a motor label PIN is a low-value secret and
Keychain integration would be disproportionate. A "Forget PIN" action clears it.

Because CoreBluetooth hides MAC addresses behind per-host UUIDs, the persisted device
identifier is, on macOS, only meaningful on that Mac. The app says so when a remembered device fails
to reappear in a scan.
