import "ClawdBeat.js" as Beat
import QtQuick
import "ClawdLines.js" as Lines

// Clawd on the screen: a small pixel crab with a speech bubble. He lives in the top right corner while
// there is something to say, walks to the window he works in, and leaves when done. With "stay on screen"
// (UiState.clawdStays) he lives here: he strolls along the bottom, and the tops of
// the windows, naps when the pointer rests, can be clicked (talk), right-clicked (menu), stroked, carried and thrown.
// When the window under him goes he leaps to another edge; with none left he falls, lands on his back and gets up.
// Presses go through everything here except him, his bubble and his ball.
Overlay {
  id: win
  readonly property bool quiet: Host.quiet   // test screenshots
  readonly property bool wanted: Clawd.state !== ""     // he has something to say
  readonly property bool stays: UiState.clawdStays && !fullscreen
  readonly property bool present: wanted || stays
  readonly property bool idle: stays && !wanted
  property bool away: true
  readonly property bool fullscreen: Host.fullscreen
  visible: present || !away
  keyboard: quiet ? "none"
    : Clawd.state === "input" || menuOpen ? "now"
    : Clawd.state === "reply" ? "wanted" : "none"
  // the sizes he is going to, not the moving ones: a click never waits for an animation
  touch: [quiet || !present ? null : Qt.rect(Math.round(pet.x), pet.ground, 60, 30),
    menuOpen || hand.pressed ? Qt.rect(0, 0, width, height) : null,
    toy === "ball" ? Qt.rect(Math.round(toyX) - 6, Math.round(ball.y) - 6, 27, 27) : null,
    quiet || !wanted ? null : Qt.rect(Math.round(bubble.x), Math.round(bubble.y), Math.round(bubble.width), Math.round(card.cardHeight))].filter(r => r)

  // ---- where he is. `px` is his left side, `feet` the edge he stands on.
  readonly property real screenWidth: Host.area.width
  readonly property real homeX: screenWidth - 60 - 14
  readonly property int homeFeet: 45
  readonly property var goal: {
    if (!present) return { x: screenWidth + 8, y: base.y > 100 ? base.y : homeFeet }
    if (Clawd.state !== "work" || !Clawd.spot || fullscreen) return stays ? { x: base.x, y: base.y } : { x: homeX, y: homeFeet }
    return { x: Math.max(8, Math.min(homeX, Clawd.spot.x - 30)), y: Clawd.spot.y }
  }
  property real px: screenWidth + 8
  property real feet: homeFeet
  // How he moves, one step a frame: walk, crouch then air (a leap to a known place, or a free fall), or ride (on a moving window)
  readonly property real gravity: 2200
  property string mode: ""
  property real vx: 0
  property real vy: 0
  property real clock: 0               // in this crouch or flight
  property var leap: null              // { x0, y0, x1, y1, time, g }, null in a free fall
  property bool riding: false
  property bool startled: false
  property int heading: 0
  readonly property bool walking: mode === "walk"
  readonly property bool leaping: mode === "air" || mode === "crouch"
  onGoalChanged: {
    if (stays && Clawd.state === "work" && Clawd.spot) {     // where he worked is where he stays
      const w = windows.find(o => Math.abs(o.top - goal.y) < 4 && goal.x + 30 > o.x && goal.x + 30 < o.x + o.w)
      base = { x: goal.x, y: goal.y, on: w ? w.id : "" }
    }
    if (!held) go()
  }
  onPresentChanged: if (present) arrive()
  Component.onCompleted: if (present) arrive()
  onWantedChanged: {
    since = Date.now(); plan = []; act = ""; told = false; menuOpen = false; toy = ""; remark.text = ""
    if (wanted && floored) getUp()
    if (wanted && stays && walking) rest()    // called on the way: he stops and answers there
  }
  onStaysChanged: if (!stays) { base = { x: homeX, y: homeFeet, on: "" }; plan = []; act = ""; told = false; toy = ""; menuOpen = false }
  property bool flying: false
  function arrive() {
    since = Date.now()
    if (!away) return go()
    away = false; px = screenWidth + 8; feet = homeFeet; base = { x: homeX, y: homeFeet, on: "" }; go()
  }
  function go() {
    if (held || mode === "air" || away && !present) return
    const dx = goal.x - px, dy = goal.y - feet
    if (Math.abs(dx) < 1 && Math.abs(dy) < 1) { mode = ""; vx = 0; heading = 0; return }
    if (riding) { mode = "ride"; return }
    heading = Math.abs(dx) < 4 ? 0 : Math.sign(dx)
    if (Math.abs(dy) <= 5) mode = "walk"
    else if (mode !== "crouch") { mode = "crouch"; clock = startled ? 0.3 : idle ? 0.16 : 0.09; vx = 0; draw() }
  }
  function arrived() {
    mode = ""; vx = 0; heading = 0; since = Date.now(); draw()
    if (!present) { away = true; return }
    if (Math.abs(goal.x - px) > 1 || Math.abs(goal.y - feet) > 1) return go()
    flying = false
    if (idle) { next(); Qt.callLater(settle) }
  }
  // off to the goal in one arc: up over the higher end, then down, as gravity has it
  function launch() {
    const dx = goal.x - px, y0 = feet - hop, y1 = goal.y
    const top = Math.max(32, Math.min(y0, y1) - Math.max(36, Math.min(130, 30 + Math.abs(dx) * 0.1)))
    const up = Math.sqrt(2 * Math.max(0, y0 - top) / gravity), down = Math.sqrt(2 * Math.max(0, y1 - top) / gravity)
    const slow = Math.max(1, (0.3 + Math.abs(dx) / 2600) / (up + down)), g = gravity / slow / slow      // far and flat: hang longer
    leap = { x0: px, y0: y0, x1: goal.x, y1: y1, time: (up + down) * slow, g: g, up: up * slow }
    hop = hopV = hopWind = 0; clock = 0; startled = false; mode = "air"
    if (idle && leap.time > 0.42 && Math.random() < 0.4) turn(dx < 0 ? -360 : 360, leap.time)
    draw()
  }
  // a free fall, with the speed he was thrown at. Seen through to its end first, so he knows how he will land.
  function drop(x, y) {
    plan = []; act = ""; startled = false; hop = hopV = hopWind = 0
    const s = { x: px, y: feet, vx: x, vy: y }
    let time = 0
    while (time < 5 && step(s, 1 / 120) === null) time += 1 / 120
    leap = null; vx = x; vy = y; mode = "air"; heading = 0; swing = 0
    const side = x < 0 ? -1 : 1
    hard = idle && s.vy > 1050
    if (hard) turn(side * 180, time)
    else if (Math.abs(x) > 500 && time > 0.4) turn(side * 360, time)
    draw()
  }
  // one step of a free fall; the edge he meets ("" is the bottom), else null
  function step(s, dt) {
    const y = s.y
    s.vy = Math.min(2600, s.vy + gravity * dt); s.x += s.vx * dt; s.y += s.vy * dt
    if (s.x < 0 || s.x > screenWidth - 60) { s.x = Math.max(0, Math.min(screenWidth - 60, s.x)); s.vx *= -0.5 }
    if (s.y < 32) { s.y = 32; s.vy = Math.max(0, s.vy) }
    if (s.vy <= 0) return null
    let hit = null
    for (const w of windows) if (w.top >= y - 1 && w.top <= s.y && (!hit || w.top < hit.top) && s.x + 30 > w.x && s.x + 30 < w.x + w.w && open_(w, s.x)) hit = w
    if (hit) { s.y = hit.top; return hit.id }
    if (s.y >= floor) { s.y = floor; return "" }
    return null
  }
  function landed(speed) { squashV += Math.max(3, Math.min(15, speed / 75)); if (turning) { turning = false; spin = spinTo % 360 } }
  function frame(dt) {
    let want = 0                                         // how flat he wants to be
    if (mode === "walk") {
      const d = goal.x - px, left = Math.abs(d), pace = toy !== "" ? 260 : idle ? 95 : Math.max(260, Math.min(760, left * 1.8)), push = pace < 130 ? 500 : 2600
      const to = Math.sign(d) * Math.min(pace, Math.sqrt(2 * push * left))
      vx += Math.max(-push * 1.6 * dt, Math.min(push * 1.6 * dt, to - vx))
      px += Math.sign(d) === Math.sign(vx) ? Math.sign(vx) * Math.min(left, Math.abs(vx) * dt) : vx * dt
      feet += (goal.y - feet) * Math.min(1, dt * 15)
      // his feet keep up with the ground
      stride += Math.abs(vx) * dt / (9 + Math.abs(vx) * 0.05)
      if (stride >= 1) { stride %= 1; odd = !odd; draw() }
      if (Math.abs(goal.x - px) < 0.8) { px = goal.x; feet = goal.y; arrived() }
    } else if (mode === "ride") {
      const k = 1 - Math.exp(-dt * 24)
      px += (goal.x - px) * k; feet += (goal.y - feet) * k
      if (Math.abs(goal.x - px) < 0.6 && Math.abs(goal.y - feet) < 0.6) { px = goal.x; feet = goal.y; riding = false; mode = "" }
    } else if (mode === "crouch") {
      want = startled ? 0 : 0.3
      clock -= dt
      if (clock <= 0) launch()
    } else if (mode === "air") {
      if (leap) {
        clock = Math.min(leap.time, clock + dt)
        vy = leap.g * (clock - leap.up)
        px = leap.x0 + (leap.x1 - leap.x0) * clock / leap.time
        feet = leap.y0 - leap.g * leap.up * clock + leap.g * clock * clock / 2
        if (clock >= leap.time) { px = leap.x1; feet = leap.y1; landed(vy); arrived() }
      } else {
        const s = { x: px, y: feet, vx: vx, vy: vy }, on = step(s, dt)
        px = s.x; feet = s.y; vx = s.vx; vy = s.vy
        if (on !== null) {
          landed(vy); mode = ""
          if (hard) { hard = false; floored = true; since = Date.now(); hopV = 210; base = { x: px, y: feet, on: on }; vx = 0; dazed.restart() }
          else base = { x: clamp(px + vx * 0.08, reach(on)), y: feet, on: on }     // runs it out
          stroll.restart(); draw()
        }
      }
      if (mode === "air" && !turning) want = -Math.min(0.15, Math.abs(vy) / 8000)
    }
    // little hops on the spot
    if (hopWind > 0) { want = 0.26; hopWind -= dt; if (hopWind <= 0) { hopV = Math.sqrt(2 * gravity * hopTop); if (hopSpin) turn(spin + hopSpin, 2 * hopV / gravity) } }
    if (hop > 0 || hopV > 0) {
      hopV -= gravity * dt; hop += hopV * dt
      if (hop <= 0) { const v = -hopV; hop = hopV = 0; landed(v) }
    }
    if (turning) { spinClock = Math.min(1, spinClock + dt / spinTime); const k = spinClock; spin = spinFrom + (spinTo - spinFrom) * (k + k * k * (3 - 2 * k)) / 2 }
    // soft body: a spring back to his own height
    squashV += ((want - squash) * 900 - squashV * 25) * dt
    squash = Math.max(-0.2, Math.min(0.42, squash + squashV * dt))
    if (held) {
      const k = Math.min(1, dt * 14)
      vx += ((px - lastX) / dt - vx) * k; vy += ((feet - lastY) / dt - vy) * k
      lastX = px; lastY = feet
    }
    swingV += (((held ? Math.max(-32, Math.min(32, vx * 0.035)) : 0) - swing) * 170 - swingV * 11) * dt
    swing += swingV * dt
    if (toy !== "") play(dt)
    if (mode === "" && !held && Math.abs(squash) < 0.004 && Math.abs(squashV) < 0.06) squash = squashV = 0
    if (!held && Math.abs(swing) < 0.2 && Math.abs(swingV) < 2) swing = swingV = 0
  }
  FrameAnimation {
    running: win.visible && (win.mode !== "" || win.held || win.toy !== "" || win.hop > 0 || win.hopV > 0 || win.hopWind > 0 || win.squash !== 0 || win.squashV !== 0 || win.swing !== 0)
    onTriggered: win.frame(Math.max(0.001, Math.min(0.034, frameTime)))
  }
  property real stride: 0              // part of this step
  property bool odd: false             // which feet
  property real squash: 0
  property real squashV: 0
  property real swing: 0               // hanging from the hand
  property real swingV: 0
  property real lastX: 0
  property real lastY: 0

  // ---- hops, flips, and falling on his back
  property real hop: 0                 // how high he is above his feet
  property real hopV: 0
  property real hopTop: 0
  property real hopWind: 0
  property real hopSpin: 0
  property real spin: 0
  property real spinFrom: 0
  property real spinTo: 0
  property real spinTime: 1
  property real spinClock: 0
  property bool turning: false
  property bool hard: false            // this fall ends on his back
  property bool floored: false
  function bounce(height, by) { if (mode === "air" || held || hop > 0) return; hopTop = height; hopSpin = by || 0; hopWind = height > 10 ? 0.1 : 0.03 }
  function turn(to, time) { spinFrom = spin; spinTo = to; spinTime = Math.max(0.1, time); spinClock = 0; turning = true }
  function flip() { bounce(48, Math.random() < 0.5 ? -360 : 360) }
  function getUp() { dazed.stop(); floored = false; since = Date.now(); bounce(34, spin < 0 ? -180 : 180); soonUp.restart() }
  Timer { id: dazed; interval: 1300; onTriggered: win.getUp() }
  Timer { id: soonUp; interval: 1100; onTriggered: if (win.idle && !win.held && win.mode === "" && !win.busy && win.feet > 100) win.hopTo(Math.random()) }   // and back up

  // ---- his own life, while he stays and nobody needs him
  property var base: ({ x: homeX, y: homeFeet, on: "" })   // where he settled; `on` is the window under him, "" the bottom or the top corner
  property var plan: []                                    // places still to go to
  property string act: ""                                  // "", wave, nap, dance, eat
  property bool held: false
  property var apps: []                                    // the open windows, front first: { id, x, y, w, h, top }
  readonly property var windows: apps
  property real pointerMoved: Date.now()
  readonly property int floor: Host.area.floor
  function rest(on) { base = { x: px, y: feet, on: on || base.on } }
  function next() {
    if (plan.length) { const to = plan[0]; plan = plan.slice(1); base = to }
    else stroll.restart()
  }
  // is this point of a window's upper edge in sight?
  function open_(w, x) {
    if (w.top < homeFeet) return false
    for (const o of windows) {
      if (o.id === w.id) return true
      if (x + 30 > o.x && x + 30 < o.x + o.w && w.top + 3 > o.top && w.top + 3 < o.y + o.h) return false
    }
    return true
  }
  function fall() { drop(0, 0) }
  // let go by hand: just under an edge he pulls himself up, else he falls
  function dropped() {
    const x = px + 30, w = windows.find(o => x > o.x && x < o.x + o.w && feet > o.top && feet < o.y + o.h)
    if (w && Math.hypot(vx, vy) < 260 && feet - w.top < 120 && open_(w, px)) { vx = vy = 0; base = { x: clamp(px, reach(w.id)), y: w.top, on: w.id }; go(); stroll.restart() }
    else drop(Math.max(-1500, Math.min(1500, vx)), Math.max(-1500, Math.min(900, vy)))
  }
  // the edge under him went away or was covered: onto the window that covers him, else the nearest edge in sight
  function lost() {
    const spots = [], was = base.on
    for (const w of windows) {
      const e = reach(w.id)
      if (e[1] > e[0]) for (const x of [clamp(px, e), e[0], (e[0] + e[1]) / 2, e[1]]) if (open_(w, x)) spots.push({ x: x, y: w.top, on: w.id })
    }
    if (!spots.length) return fall()
    const far = p => Math.hypot(p.x - px, p.y - feet)
    plan = []; act = ""; toy = ""; startled = true; base = spots.reduce((a, b) => far(b) < far(a) ? b : a); go(); stroll.restart()
  }
  function reach(on) {                                     // how far he can walk where he stands
    const w = windows.find(o => o.id === on)
    if (w) return [Math.max(4, w.x + 2), Math.min(screenWidth - 64, w.x + w.w - 62)]
    if (feet < 100) return [screenWidth / 2, screenWidth - 66]
    return [6, screenWidth - 66]
  }
  function clamp(x, r) { return Math.max(r[0], Math.min(r[1], x)) }
  function wander() {
    if (!idle || held || floored || busy || told || mode !== "") return
    if (!groove && Date.now() - pointerMoved > 120000) { act = "nap"; return }
    act = ""
    if (grooving && Math.random() < 0.7) { stroll.restart(); return }     // he'd rather dance
    const dice = Math.random(), here = reach(base.on)
    if (base.on === "" && feet < 100) {                    // the top corner is only where he comes in
      if (windows.length || dice < 0.5) return hopTo(dice)
    }
    if (dice < (base.on === "" ? 0.5 : 0.28)) return hopTo(Math.random())
    if (dice < 0.6 && !grooving) {
      const what = Math.random()
      if (what < 0.5) flip()
      else if (what < 0.8) act = "wave"
      else bounce(14)
      stroll.restart(); return
    }
    let x = dice < 0.7 && mouse.x >= 0 ? clamp(mouse.x - 30 + (mouse.x > px ? -70 : 70), here)     // to the pointer
      : clamp(px + (Math.random() < 0.5 ? -1 : 1) * (80 + Math.random() * 420), here)
    const w = windows.find(o => o.id === base.on)
    if (w) for (let i = 1; i <= 10; i++) if (!open_(w, px + (x - px) * i / 10)) { x = px + (x - px) * (i - 1) / 10; break }
    if (Math.abs(x - px) < 12) { stroll.restart(); return }
    base = { x: x, y: feet, on: base.on }
  }
  // to another window, or the bottom: walk until he is under or over it, then leap
  function hopTo(dice) {
    const low = 40 + dice * (screenWidth - 140)
    const spots = [{ x: low, y: floor, on: "" }]
    for (const w of windows) for (let i = 0; i < 3; i++) {
      const r = reach(w.id), x = r[0] + Math.random() * (r[1] - r[0])
      if (r[1] > r[0] && open_(w, x)) spots.push({ x: x, y: w.top, on: w.id })
    }
    let others = spots.filter(p => Math.abs(p.y - feet) > 5)
    if (others.length > 1 && Math.random() < 0.9) others = others.filter(p => p.on !== "")     // he likes it up there
    else if (others.length === 1 && others[0].on === "" && Math.random() < 0.7) others = []
    if (!others.length) { stroll.restart(); return }
    const to = others[Math.floor(Math.random() * others.length)], edge = clamp(to.x + (to.x > px ? -110 : 110), reach(base.on))
    if (feet > 100 && Math.abs(edge - px) > 40) { plan = [to]; base = { x: edge, y: feet, on: base.on } }
    else base = to
  }
  Timer { id: stroll; interval: 2000 + Math.random() * 6000; onTriggered: { interval = 2000 + Math.random() * 6000; win.look(); win.wander() } }
  onMouseChanged: { pointerMoved = Date.now(); if (act === "nap" && !told) { act = ""; stroll.restart() } }

  // the windows: asked for now and then, and at once when one opens, closes or moves away
  function look() { if (stays) seen(Host.windows()) }
  onIdleChanged: if (idle) { look(); stroll.restart() }
  Connections {
    target: Host
    enabled: win.stays
    function onWindowsMoved() { soon.restart() }
  }
  Timer { id: soon; interval: 120; onTriggered: win.look() }
  Timer { id: footing; interval: 1000; repeat: true; running: win.idle && !win.quiet && win.base.on !== ""; onTriggered: win.look() }
  function seen(list) {                    // in the screen's own positions, front first
    apps = list
    if (stays) settle()
  }
  function settle() {
    if (held || leaping || floored) return
    if (base.on === "") {
      if (!idle || feet < 100) return
      if (mode === "" && feet < floor - 3) fall()
      return
    }
    const w = windows.find(o => o.id === base.on), before = under
    under = w ? { id: w.id, x: w.x, top: w.top } : null
    footing.interval = 1000
    if (!w || !open_(w, px)) { if (!wanted) lost(); return }
    if (before && before.id === w.id && (before.x !== w.x || before.top !== w.top)) {     // it is being moved: he rides along
      footing.interval = 90; plan = []; riding = true
      base = { x: clamp(px + w.x - before.x, reach(w.id)), y: w.top, on: w.id }; go()
    }
  }
  property var under: null

  // ---- dancing. cava listens to what the speakers play (never the microphone), ClawdBeat.js finds the beat in it.
  readonly property string song: Host.song   // "" when no music plays or its beat can't be heard
  readonly property bool groove: song !== "" && idle && !quiet && !told && !held && !floored && toy === "" && act !== "eat"
  readonly property bool grooving: groove && due > 0
  property real due: 0                     // when his next step starts (ms), 0 while the beat isn't found
  property real stepped: 0
  property int steps: 0
  property string dance: "hop"             // hop, wave, pump, leap
  property string sung: ""
  property var beats: null
  // he sets off a hop's length early, to land on the beat; Bluetooth is heard later than it is played
  readonly property int offset: (Host.wireless ? 180 : 0) - 190
  onSongChanged: { beats = null; due = 0 }
  onGrooveChanged: { Host.listen(groove); beats = null; due = 0; if (groove && act === "nap") act = ""; if (idle) stroll.restart() }
  Connections { target: Host; function onBars(line) { win.hear(line.split(";").slice(0, 10).map(Number)) } }
  function hear(bars) {
    if (!groove || bars.length < 10) return
    if (!beats) beats = Beat.start()
    const now = Date.now(), next = Beat.feed(beats, bars, now)
    if (!next) { due = 0; return }
    if (due && now >= due) { stepped = now; step1() }
    let at = next + offset
    while (at <= now) at += beats.period
    while (at - beats.period > now) at -= beats.period
    if (at - stepped < beats.period * 0.5) at += beats.period
    due = at
  }
  function step1() {
    steps++
    if (song !== sung) { sung = song; say(one(["♪ ♫ ♪", "ooh, this one!", "♫ my jam", "♪ la la la"]), 3) }
    if (steps % 16 === 0) dance = one(["hop", "wave", "pump", "leap"].filter(d => d !== dance))
    draw()
    if (mode !== "" || menuOpen) return
    if (steps % 32 === 31 && Math.random() < 0.6) flip()
    else if (dance === "pump") squashV += 6
    else if (dance === "leap") { if (steps % 2) bounce(10); else squashV += 5 }
    else bounce(dance === "hop" ? 8 : 5)
  }

  // ---- how he looks. Drawn from cells, 12 across and 6 down, only when a cell changes.
  property real since: 0               // when this mood began, or when he arrived
  property bool stroked: false
  property real gladUntil: 0
  property point mouse: Qt.point(-1, -1)
  readonly property string mood: held ? "held" : idle ? "idle" : Clawd.failed ? "sorry" : Clawd.state === "input" || Clawd.hearing && Clawd.state !== "work" && Clawd.state !== "ask" && !Clawd.speaking ? "listen"
    : Clawd.state === "reply" && !Clawd.speaking ? "stand" : Clawd.state
  onMoodChanged: { since = Date.now(); if (mood === "done") cheer.restart() }
  property string picture: ""          // 72 letters, one for each cell
  function draw() {
    const now = Date.now(), t = now / 1000, lt = (now - since) / 1000, beat = Math.floor(t * 4) % 2
    let face = "open", arms = "side", legs = "stand", look = 0
    if (mood === "work") { if (!walking) { arms = beat ? "up" : "down"; face = Clawd.spot ? "happy" : "open" } }
    else if (mood === "listen") {
      const v = Clawd.hearing ? Math.max(...Clawd.levels.slice(-3)) : 0
      arms = v > 0.22 ? "up" : "side"; if (v > 0.6) face = "wide"
    }
    else if (mood === "ask") arms = beat ? "waveA" : "waveB"
    else if (mood === "reply") arms = ["side", "down", "side", "up"][Math.floor(t * 2.5) % 4]
    else if (mood === "done") { face = "happy"; if (lt < 1.8) { arms = beat ? "up" : "down"; legs = beat ? "stepA" : "stepB" } }
    else if (mood === "sorry") arms = "down"
    else if (mood === "held") { arms = beat ? "up" : "side"; legs = beat ? "stepA" : "stepB"; face = "wide" }
    else if (floored) { arms = beat ? "up" : "side"; legs = Math.floor(t * 7) % 2 ? "stepA" : "stepB"; face = lt < 0.5 ? "blink" : "wide" }
    else if (grooving) {
      const up = steps % 2 === 1
      face = "happy"; legs = up ? "stepA" : "stepB"
      arms = dance === "wave" ? (up ? "waveA" : "waveB") : dance === "pump" ? (up ? "up" : "side") : up ? "up" : "down"
    }
    else if (act === "wave") { if (lt < 60) arms = beat ? "waveA" : "waveB" }
    else if (act === "dance") { face = "happy"; arms = beat ? "up" : "down"; legs = beat ? "stepA" : "stepB" }
    else if (act === "eat") { face = "happy"; arms = Math.floor(t * 6) % 2 ? "side" : "down" }
    else if (act === "nap") { arms = "down"; legs = "tuck"; face = "blink" }
    if ((stroked && act !== "nap" || now < gladUntil) && !held) face = "happy"
    if (walking) { legs = odd ? "stepA" : "stepB"; arms = odd ? "down" : "side" }
    if (mode === "crouch") {
      if (startled) { face = "wide"; arms = "up"; legs = Math.floor(t * 14) % 2 ? "stepA" : "stepB" }     // still running, over nothing
      else arms = "down"
    }
    else if (hopWind > 0) arms = "down"
    else if (mode === "air" || hop > 1) {
      const rising = (mode === "air" ? vy : -hopV) < -250 && !turning
      legs = rising ? "stand" : "tuck"; if (!arms.startsWith("wave")) arms = rising ? "side" : "up"
      if (mode === "air" && !leap && !turning) face = "wide"
    }
    if (floored) legs = Math.floor(t * 7) % 2 ? "stepA" : "stepB"
    if (face === "open" && t % 4.3 < 0.16) face = "blink"
    look = heading || (mouse.x < 0 ? 0 : mouse.x < px - 15 ? -1 : mouse.x > px + 75 ? 1 : 0)

    const g = ["..hhhhhhhh..", "..oooooooo..", "..oooooooo..", "..dddddddd.."].map(r => r.split(""))
    for (const e of [4 + look, 7 + look]) {
      if (face !== "blink") g[1][e] = "k"
      if (face !== "happy") g[2][e] = "k"
      if (face === "wide") g[0][e] = "k"
    }
    if (face === "happy") g[2][3] = g[2][8] = "p"
    if (arms.startsWith("wave")) { g[2][0] = g[2][1] = g[1][10] = "o"; if (arms === "waveA") g[0][11] = "o"; else g[1][11] = "o" }
    else {
      const a = arms === "up" ? 0 : arms === "down" ? 3 : 2
      for (const e of arms === "up" ? [0, 11] : [0, 1, 10, 11]) g[a][e] = "o"
      if (arms === "up") g[1][1] = g[1][10] = "o"
    }
    picture = g.map(r => r.join("")).join("") + ({ stand: "..l.l..l.l....l.l..l.l..", stepA: "..l.l..l.l....l....l....",
      stepB: "..l.l..l.l......l....l..", tuck: "...l.ll.l..............." })[legs]
  }
  Timer { interval: win.act === "nap" ? 500 : win.idle && win.mode === "" && !win.stroked && !win.act && !win.floored && win.toy === "" && !win.grooving ? 140 : 60; repeat: true; running: win.visible; triggeredOnStart: true; onTriggered: win.draw() }
  Timer { id: cheer; property int left: 0; interval: 480; repeat: true; triggeredOnStart: true; onRunningChanged: if (running) left = 3; onTriggered: { if (--left <= 0) stop(); else win.bounce(16) } }
  // a question: he hops now and then until it is answered
  Timer { interval: 2200; repeat: true; triggeredOnStart: true; running: win.visible && win.mood === "ask" && win.mode === ""; onTriggered: win.bounce(14) }

  // ---- what his menu offers
  property bool menuOpen: false
  property bool told: false                // sent to sleep: only a touch wakes him
  property string toy: ""                  // "", ball, cookie
  property real toyX: 0
  property real toyUp: 0                   // above the edge he stands on
  property real toyVX: 0
  property real toyVY: 0
  property real toyWait: 0
  property int kicks: 0
  property int bites: 0
  readonly property bool busy: menuOpen || toy !== "" || act === "dance" || act === "eat"
  readonly property var menu: [{ id: "talk", text: "Talk to me" }, { id: "see", text: "What's on my screen?" }, { id: "settings", text: "Settings" }]
    .concat(stays ? [{ id: "home", text: "Go home" }] : [{ id: "stay", text: "Stay on my screen" }])
    .concat(idle ? [{ id: "" }, { id: "ball", text: "Play ball" }, { id: "cookie", text: "Give a cookie" }, { id: "dance", text: "Dance" }, { id: "flip", text: "Backflip" },
      { id: "wise", text: "Say something wise" }, told || act === "nap" ? { id: "wake", text: "Wake up" } : { id: "nap", text: "Nap time" }] : [])
  function one(list) { return list[Math.floor(Math.random() * list.length)] }
  function say(text, seconds) { if (!idle) return; remark.text = text; hush.interval = (seconds || 1.6) * 1000; hush.restart() }
  Timer { id: hush; onTriggered: remark.text = "" }
  function wake() { told = false; if (act === "nap") { act = ""; say("!? oh, hi"); bounce(12) } pointerMoved = Date.now(); stroll.restart() }
  function pick(id) {
    menuOpen = false
    if (id === "talk") return Clawd.toggle()
    if (id === "see") return Clawd.submit("What's on my screen?")
    if (id === "settings") return Clawd.openSettings()
    if (id === "home") { UiState.clawdStays = false; return }
    if (id === "stay") { UiState.clawdStays = true; return }
    if (!idle || held) return
    if (id === "wake") return wake()
    if (floored) getUp()
    told = false; act = ""; plan = []; toy = ""; if (walking) rest()
    pointerMoved = Date.now(); stroll.restart()
    if (id === "nap") { told = true; act = "nap"; say("zzz…") }
    else if (id === "wise") wise()
    else if (id === "flip") { flip(); gladUntil = Date.now() + 1600; say(one(["ta-da!", "parkour!", "10/10", "woo!"])) }
    else if (id === "dance") { act = "dance"; dancing.left = 14; dancing.restart(); say(one(["♪ ♫ ♪", "♫ untz untz", "♪ la la la"]), 5) }
    else if (id === "ball") {
      const r = reach(base.on), way = r[1] - px > px - r[0] ? 1 : -1
      toyX = px + 22; toyUp = 36; toyVX = way * 360; toyVY = 430; toyWait = 0.4; kicks = 0; toy = "ball"; say(one(["ball!!", "mine!", "let's go"]))
    } else if (id === "cookie") {
      const r = reach(base.on), way = r[1] - px > px - r[0] ? 1 : -1
      toyX = clamp(px + way * (90 + Math.random() * 90), [r[0], r[1] + 45]); toyUp = Math.min(feet - 40, 230); toyVX = toyVY = 0; toyWait = 0; bites = 0; toy = "cookie"; say("!")
    }
  }
  Timer { id: dancing; property int left: 0; interval: 440; repeat: true; triggeredOnStart: true
    onTriggered: { if (win.act !== "dance" || --left < 0) { stop(); if (win.act === "dance") win.act = ""; stroll.restart(); return } if (!win.grooving) win.bounce(8) } }
  function kick(way) {
    toyVX = way * (230 + Math.random() * 260); toyVY = 300 + Math.random() * 280; toyUp = Math.max(1, toyUp); toyWait = 0.55
  }
  function play(dt) {
    if (held || !idle) { toy = ""; if (act === "eat") act = ""; return }
    const r = reach(base.on), end = r[1] + 45, size = 15
    toyWait -= dt
    toyX += toyVX * dt
    if (toyX < r[0] || toyX > end) { toyX = clamp(toyX, [r[0], end]); toyVX *= -0.8 }
    if (toyUp > 0 || toyVY > 0) toyVY -= 1500 * dt
    toyUp += toyVY * dt
    if (toyUp <= 0) { toyUp = 0; toyVY = toyVY < -120 ? -toyVY * (toy === "ball" ? 0.62 : 0.3) : 0 }
    if (toyUp === 0) toyVX *= Math.exp(-dt * (toy === "ball" ? 1.1 : 8))
    if (leaping || floored) return
    const gap = toyX + size / 2 - px - 30
    if (toy === "ball") {
      if (kicks >= 7) { if (toyWait < -0.9) { toy = ""; act = ""; gladUntil = Date.now() + 1500; say(one(["good game!", "gg", "I win ♥"])); stroll.restart() } return }
      if (Math.abs(gap) < 38 && toyUp < 34 && toyWait <= 0) {
        kick(toyX < r[0] + 30 ? 1 : toyX > end - 30 ? -1 : gap < 0 ? -1 : 1)
        kicks++; bounce(9); gladUntil = Date.now() + 500
        if (kicks < 7) say(one(["boop", "goal!", "hah!", "kick!"]), 0.8)
      }
      const x = clamp(toyX + toyVX * 0.12 - 22, r)
      if (Math.abs(x - base.x) > 5) base = { x: x, y: base.y, on: base.on }
    } else if (toyUp === 0 && toyVY === 0) {
      const x = clamp(toyX + (gap > 0 ? -50 : 5), r)
      if (act !== "eat") {
        if (Math.abs(px - x) > 3) { if (Math.abs(x - base.x) > 1) base = { x: x, y: base.y, on: base.on }; return }
        act = "eat"; toyWait = 0.35
      } else if (toyWait <= 0) {
        toyWait = 0.42; bites++; squashV += 4; say(one(["nom nom", "crunch", "nom"]), 0.7)
        if (bites >= 4) { toy = ""; act = ""; gladUntil = Date.now() + 2500; bounce(16); say(one(["yum!", "more?"])); stroll.restart() }
      }
    }
  }
  property var bag: []
  function wise() { if (!bag.length) bag = Lines.quotes.slice().sort(() => Math.random() - 0.5); const q = bag[0]; bag = bag.slice(1); say(q, 7) }
  Timer { interval: 240000 + Math.random() * 240000; repeat: true; running: win.idle && !win.quiet
    onTriggered: { interval = 240000 + Math.random() * 240000; if (!win.busy && win.act !== "nap" && !win.held) win.wise() } }

  // his eyes follow the pointer
  Binding { target: win; property: "mouse"; value: Host.mouse; when: win.visible && !win.quiet && !win.held }

  // ---- the speech bubble: beside him, its tail pointing at him
  Item {
    id: bubble
    readonly property real leftRoom: pet.x - 24
    readonly property real rightRoom: win.screenWidth - 84 - pet.x
    readonly property bool onLeft: leftRoom >= card.cardWidth || leftRoom >= rightRoom
    readonly property bool shown: win.wanted
    width: card.cardWidth
    height: card.cardHeight
    x: Math.round(onLeft ? pet.x - 14 - width : pet.x + 74)
    y: Math.max(4, Math.min(Math.round(win.feet) - 41, win.floor - 5 - height))
    readonly property real tail: Math.max(15, Math.min(height - (height < 60 ? 15 : 20), Math.round(win.feet) - 18 - y))
    readonly property bool out: shown && !(win.flying && win.mode !== "")
    opacity: out ? 1 : 0
    scale: out ? 1 : 0.7
    HoverHandler { id: reading }
    // it stays while the pointer is on it, and while the settings or his menu are open
    readonly property bool kept: shown && (reading.hovered || win.menuOpen || Clawd.state === "settings")
    onKeptChanged: Clawd.send("reading", { value: kept })
    transformOrigin: onLeft ? Item.TopRight : Item.TopLeft
    Behavior on opacity { NumberAnimation { duration: 160 } }
    Behavior on scale { NumberAnimation { duration: 320; easing.type: Easing.OutBack } }
    Behavior on width { NumberAnimation { duration: Style.dShape; easing.type: Style.easeShape; easing.overshoot: Style.overshoot } }
    Behavior on height { NumberAnimation { duration: Style.dShape; easing.type: Style.easeShape; easing.overshoot: Style.overshoot } }

    PixelBubble { anchors.fill: parent; tail: bubble.tail; toRight: bubble.onLeft }
    Item {
      anchors.fill: parent; clip: true
      ClawdBubble {
        id: card
        width: cardWidth; height: cardHeight
        shown: bubble.shown
        room: Math.max(180, Math.min(380, Math.max(bubble.leftRoom, bubble.rightRoom)))
      }
    }
  }

  // a word of his own
  Item {
    id: remark
    property string text: ""
    property string kept: ""
    onTextChanged: if (text !== "") kept = text
    readonly property bool shown: text !== "" && win.idle && !win.menuOpen
    readonly property bool onLeft: pet.x > win.screenWidth - 330
    width: Math.ceil(Math.min(230, words.implicitWidth)) + 24; height: words.height + 14
    x: onLeft ? pet.x - 10 - width : pet.x + 70
    y: Math.max(4, Math.min(pet.ground - 12, win.floor - height))
    visible: opacity > 0; opacity: shown ? 1 : 0; scale: shown ? 1 : 0.7
    transformOrigin: onLeft ? Item.Right : Item.Left
    Behavior on opacity { NumberAnimation { duration: 120 } }
    Behavior on scale { NumberAnimation { duration: 260; easing.type: Easing.OutBack } }
    PixelBubble { anchors.fill: parent; c: 3; tail: Math.max(9, Math.min(parent.height - 9, pet.ground + 12 - parent.y)); toRight: remark.onLeft }
    Text { id: words; x: 12; y: 7; width: Math.min(230, all.advanceWidth + 2); text: remark.kept; wrapMode: Text.Wrap; textFormat: Text.PlainText; color: Clawd.ink; font { family: Theme.fontFamily; pixelSize: 12; weight: 600 } }
    TextMetrics { id: all; font: words.font; text: remark.kept }
  }

  // ---- his menu. A press anywhere else, or Escape, closes it.
  MouseArea { anchors.fill: parent; visible: win.menuOpen; acceptedButtons: Qt.AllButtons; onPressed: win.menuOpen = false }
  Item {
    id: sheet
    readonly property bool onLeft: pet.x > win.screenWidth - 300
    width: 186; height: rows.height + 20
    x: onLeft ? pet.x - 14 - width : pet.x + 74
    y: Math.max(40, Math.min(pet.ground - 20, win.floor - 5 - height))
    visible: opacity > 0; opacity: win.menuOpen ? 1 : 0; scale: win.menuOpen ? 1 : 0.85
    transformOrigin: onLeft ? Item.Right : Item.Left
    focus: win.menuOpen
    Keys.onEscapePressed: win.menuOpen = false
    Behavior on opacity { NumberAnimation { duration: 110 } }
    Behavior on scale { NumberAnimation { duration: 200; easing.type: Easing.OutBack } }
    PixelBubble { anchors.fill: parent; tail: Math.max(15, Math.min(parent.height - 20, pet.ground + 12 - parent.y)); toRight: sheet.onLeft }
    MouseArea { anchors.fill: parent; acceptedButtons: Qt.AllButtons }
    Column {
      id: rows
      x: 8; y: 10; width: parent.width - 16
      Repeater {
        model: win.menu
        Item {
          id: entry
          required property var modelData
          width: parent.width; height: modelData.id === "" ? 12 : 27
          Row { visible: entry.modelData.id === ""; x: 10; y: 5; spacing: 5; Repeater { model: 15; Rectangle { width: 5; height: 2; color: Clawd.softer } } }
          PixelBox { anchors.fill: parent; visible: entry.modelData.id !== ""; color: over.containsMouse ? Clawd.soft : "transparent" }
          Text { x: 10; anchors.verticalCenter: parent.verticalCenter; text: entry.modelData.text || ""; color: Clawd.ink; font { family: Theme.fontFamily; pixelSize: 12; weight: 600 } }
          MouseArea { id: over; anchors.fill: parent; enabled: entry.modelData.id !== ""; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: win.pick(entry.modelData.id)
            Accessible.role: Accessible.MenuItem; Accessible.name: entry.modelData.text || "" }
        }
      }
    }
  }

  // ---- his ball, or a cookie
  Item {
    id: ball
    readonly property var look: win.toy === "cookie" || win.toy === "" && was === "cookie"
      ? [".bbb.", "babab", "bbbbb", "babbb", ".bab."] : [".rrr.", "rwrrr", "rrrrr", "rrrrd", ".rdd."]
    property string was: ""
    x: Math.round(win.toyX); y: Math.round(win.feet - win.toyUp) - 15
    width: 15; height: 15; visible: win.toy !== ""
    rotation: win.toy === "ball" ? Math.round(win.toyX / 14) * 30 : 0
    Repeater {
      model: 25
      Rectangle {
        required property int index
        readonly property string cell: ball.look[Math.floor(index / 5)][index % 5]
        x: index % 5 * 3; y: Math.floor(index / 5) * 3; width: 3; height: 3
        visible: cell !== "." && (win.toy !== "cookie" || index % 5 < 5 - win.bites)
        color: ({ r: "#e0485f", w: "#ffd9dd", d: "#b8324a", b: "#c98d4b", a: "#6b3f1a" })[cell] || "transparent"
      }
    }
    MouseArea { anchors.fill: parent; anchors.margins: -6; enabled: win.toy === "ball"; cursorShape: Qt.PointingHandCursor; onPressed: e => win.kick(e.x < 13 ? 1 : -1) }
  }

  // ---- him
  Item {
    id: pet
    readonly property int ground: Math.round(win.feet) - 30
    x: Math.round(win.px); y: ground - Math.round(win.hop + (win.walking ? Math.sin(win.stride * Math.PI) * 2 : 0)) + (win.act === "nap" ? 5 : 0)
    width: 60; height: 30
    Accessible.role: Accessible.Animation
    Accessible.name: "Clawd"
    Item {
      width: 60; height: 30
      transform: [
        Rotation { origin.x: 30; origin.y: 15; angle: win.spin },
        Scale { origin.x: 30; origin.y: 30; xScale: 1 + win.squash * 0.55; yScale: 1 - win.squash },
        Rotation { origin.x: 30; origin.y: 4; angle: win.swing }
      ]
      layer.enabled: win.spin % 180 !== 0 || win.swing !== 0; layer.smooth: true
      Repeater {
        model: 72
        Rectangle {
          required property int index
          readonly property string cell: win.picture[index] || "."
          x: index % 12 * 5; y: Math.floor(index / 12) * 5
          width: 5; height: 5
          visible: cell !== "."
          color: ({ h: "#ec9a7c", o: "#d97757", d: "#b35a3e", l: "#a04e35", k: "#241510", p: "#f2a7a0" })[cell] || "transparent"
        }
      }
    }
    MouseArea {
      id: hand
      property point from
      property bool moved: false
      anchors.fill: parent; hoverEnabled: true; acceptedButtons: Qt.LeftButton | Qt.RightButton; cursorShape: win.held ? Qt.ClosedHandCursor : Qt.PointingHandCursor
      onEntered: {
        win.stroked = true
        if (win.idle && !win.held && !win.floored && !win.busy && !win.told) {      // he waits for you
          win.act = ""; win.plan = []; if (win.walking) win.rest(); stroll.restart()
          if (Math.random() < 0.3) win.say(win.one(["hi!", "o/", "?", "right-click me!"]))
        }
        rubs = 0
      }
      onExited: { win.stroked = false; win.gladUntil = Date.now() + 700 }
      // rubbed to and fro: it tickles
      property int rubs: 0
      property int way: 0
      property real turnedAt: 0
      property real lastX: 0
      onPressed: e => {
        if (e.button === Qt.RightButton) { if (win.walking) win.rest(); win.menuOpen = !win.menuOpen; moved = true; return }
        win.menuOpen = false; from = Qt.point(e.x, e.y); moved = false
      }
      onPositionChanged: e => {
        if (!pressed) {
          const to = Math.sign(e.x - lastX)
          if (to && to !== way) { rubs = Date.now() - turnedAt < 450 ? rubs + 1 : 0; turnedAt = Date.now(); way = to }
          lastX = e.x
          if (rubs >= 5 && win.idle && !win.busy) { rubs = 0; if (win.told) win.wake(); win.gladUntil = Date.now() + 1500; win.bounce(7); win.say(win.one(["hehehe", "that tickles!", "hahaha stop", "eep!"])) }
          return
        }
        if (!(pressedButtons & Qt.LeftButton) || !win.stays) return
        const p = mapToItem(null, e.x, e.y)
        if (!moved && Math.hypot(e.x - from.x, e.y - from.y) < 6) return
        if (!moved) { moved = true; win.held = true; win.plan = []; win.act = ""; win.told = false; win.toy = ""; win.mode = ""; win.riding = win.hard = false; dazed.stop(); soonUp.stop(); win.floored = false; win.turning = false; win.spin = win.hop = win.hopV = win.hopWind = 0
          win.vx = win.vy = 0; win.lastX = win.px; win.lastY = win.feet; win.heading = 0; if (Math.random() < 0.4) win.say("wheee"); win.look() }
        win.px = win.clamp(p.x - 30, [0, win.screenWidth - 60]); win.feet = Math.max(32, Math.min(win.floor, p.y + 18))
      }
      onReleased: if (win.held) { win.held = false; win.dropped() }
      onCanceled: if (win.held) { moved = false; win.held = false; win.dropped() }
      onClicked: {
        if (moved) return
        if (win.told) return win.wake()
        if (win.idle || win.stays && Clawd.state === "input") return Clawd.toggle()
        win.gladUntil = Date.now() + 1500; win.bounce(win.feet < 60 ? 13 : 28)
      }
    }
    // asleep: z z
    Text {
      visible: win.act === "nap"
      x: 56; y: -14; text: "z"; color: "#f2e9e4"; style: Text.Outline; styleColor: "#66000000"
      font { family: Config.nerdFontFamily; pixelSize: 13; weight: 700 }
      SequentialAnimation on opacity { running: win.act === "nap"; loops: Animation.Infinite
        NumberAnimation { to: 1; duration: 0 } PauseAnimation { duration: 1400 } NumberAnimation { to: 0; duration: 0 } PauseAnimation { duration: 900 } }
    }
    // stroked: a heart
    Item {
      x: 62; y: 0; width: 10; height: 10
      opacity: win.stroked ? 1 : 0; scale: win.stroked ? 1 : 0.4
      Behavior on opacity { NumberAnimation { duration: 180 } }
      Behavior on scale { NumberAnimation { duration: 260; easing.type: Easing.OutBack } }
      Repeater {
        model: [[0, 0, 2], [3, 0, 2], [0, 1, 5], [1, 2, 3], [2, 3, 1]]
        Rectangle { required property var modelData; x: modelData[0] * 2; y: modelData[1] * 2; width: modelData[2] * 2; height: 2; color: "#f2a7a0" }
      }
    }
  }
}
