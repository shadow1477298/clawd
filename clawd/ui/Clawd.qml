pragma Singleton
import QtQuick

// Clawd, the assistant. The engine (clawd/clawdd.py) decides everything; this holds what it
// says and sends presses back. Host (clawd/app.py) carries both. ClawdPet and ClawdBubble draw him.
Item {
  id: root

  property var link: null            // the engine, once connected
  readonly property bool connected: link !== null
  property bool starting: false
  property bool opening: false       // the engine is up but has not said yet that he is open; what is typed stays
  property bool failed: false
  property bool settingsShown: false
  property string waiting: ""        // typed before the engine was up
  property var view: ({})
  property var review: null          // a question waiting for yes or no
  property var marks: []             // what it drew on the screen
  property var spot: null            // where he works: { x, y }, y is the edge he stands on
  property var levels: [0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0]

  property bool settingsSoon: false
  // his bubble: paper and ink
  readonly property color paper: "#f6ece4"
  readonly property color ink: "#241510"
  readonly property color inkDim: "#77604f"
  readonly property color soft: "#e8d8cb"
  readonly property color softer: "#dcc7b8"
  readonly property color shell: "#d97757"

  readonly property var settings: view.settings || ({})
  readonly property bool hearing: !!view.hearing
  readonly property bool speaking: !!view.speaking
  // "" = he is away
  readonly property string state: review ? "ask"
      : failed ? "done"
      : starting || opening ? "input"
      : !connected || !view.open ? ""
      : settingsShown ? "settings"
      : view.mode === "working" ? "work"
      : view.mode || "input"          // input, reply, done, paused
  readonly property string line: failed ? "Clawd didn’t start"
      : view.mode === "working" ? view.partial || view.step || "Thinking"
      : (view.reply || "").replace(/<[^>]*>/g, " ").replace(/&quot;/g, "\"").replace(/&#x27;/g, "’").replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/&amp;/g, "&")

  function send(type, data) {
    if (!link) return
    link.send(JSON.stringify(Object.assign({ type: type }, data || {})))
  }
  function toggle() {
    if (settingsShown) settingsShown = false
    if (connected) send("toggle")
    else if (starting) starting = false
    else launch()
  }
  function launch() {
    if (starting) return
    failed = false; starting = true; waiting = ""
    startLimit.restart()
    Host.startEngine()
  }
  function openSettings() {
    if (connected && view.open) { settingsShown = true; return }
    settingsSoon = true
    if (connected) { send("open"); send("typing") } else launch()
  }
  function submit(text) {
    if (!text.trim()) return
    if (connected) send("submit", { value: text })
    else { launch(); waiting = text }
  }
  function talk() { if (connected) send("talk"); else launch() }
  function stop() { send("stop") }
  function close() { settingsShown = settingsSoon = failed = starting = opening = false; send("close") }
  function set(key, value) { send("set", { key: key, value: value }) }
  function answer(value) { if (review) send("answer", { id: review.id, value: value }) }

  function receive(text) {
    let m
    try { m = JSON.parse(text) } catch (e) { return }
    if (m.type === "level") levels = levels.slice(1).concat([m.value])
    else if (m.type === "view") {
      if (!m.hearing && view.hearing) levels = levels.map(() => 0)
      if (!m.open) settingsShown = false
      else if (settingsSoon) { settingsSoon = false; settingsShown = true }
      if (m.mode !== "working") spot = null
      view = m
      if (m.open) opening = false
    } else if (m.type === "review") review = m.id ? m : null
    else if (m.type === "at") spot = { x: m.x, y: m.y }
    else if (m.type === "draw") {
      marks = m.marks
      if (m.marks.length) { fade.interval = m.seconds * 1000; fade.restart() } else fade.stop()
    }
  }
  function met(client) {
    link = client
    if (!starting) return
    opening = true
    starting = false
    if (waiting) { submit(waiting); waiting = "" } else { send("open"); if (settingsSoon) send("typing") }
  }
  function lost() { link = null; opening = false; review = null; marks = []; spot = null; view = ({}); settingsShown = false }

  Timer { id: fade; onTriggered: root.marks = [] }
  Timer { id: startLimit; interval: 30000; onTriggered: if (root.starting) { root.starting = false; root.failed = true; failNote.restart() } }
  Timer { id: failNote; interval: 4000; onTriggered: root.failed = false }

  Connections {
    target: Host
    function onMet() { root.met(Host) }
    function onLost() { root.lost() }
    function onReceived(text) { root.receive(text) }
    function onCalled(what) {                  // the shortcut, the tray, or `clawd` in a terminal
      if (what === "stop") root.stop()
      else if (what === "settings") root.openSettings()
      else root.toggle()
    }
  }
}
