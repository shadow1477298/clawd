import QtQuick

// What is in Clawd's speech bubble: talk or type, work, approve, answer, settings. Data in Clawd.qml,
// the bubble itself in ClawdPet.qml.
Item {
  id: root
  property bool shown: false
  property real room: 380            // the widest one line may be
  // what is drawn. Kept while the bubble folds away, so nothing blinks.
  property string face: ""
  readonly property string state_: Clawd.state
  onState_Changed: if (state_ !== "") face = state_
  Component.onCompleted: if (state_ !== "") face = state_

  readonly property bool short: ["work", "paused", "done"].includes(face)
  readonly property real cardWidth: face === "ask" || face === "settings" ? 336 : face === "reply" || face === "input" ? 360
      : Math.max(60, Math.min(room, Math.ceil(lineMeasure.advanceWidth) + 30 + (face === "done" ? 0 : lineTools.implicitWidth + 4)))
  readonly property real cardHeight: face === "ask" ? askCol.implicitHeight + 28
      : face === "settings" ? settingsCol.implicitHeight + 28
      : face === "reply" ? Math.min(replyText.implicitHeight, 210) + 74
      : 38

  // presses on empty parts of the bubble do nothing
  MouseArea { anchors.fill: parent; hoverEnabled: true }

  TextMetrics { id: lineMeasure; font { family: Theme.fontFamily; pixelSize: 12; weight: 600 } text: Clawd.line }

  component Key: PixelBox {
    id: key
    property string icon: ""
    property string tip: ""
    property bool solid: false
    signal clicked()
    width: 28; height: 28
    color: solid ? (m.containsMouse ? Qt.lighter(Clawd.ink, 1.5) : Clawd.ink) : m.pressed ? Clawd.softer : m.containsMouse ? Clawd.soft : "transparent"
    scale: m.pressed ? Style.pressScale : 1
    Accessible.role: Accessible.Button
    Accessible.name: tip
    Icon { anchors.centerIn: parent; name: key.icon; size: 13; color: key.solid ? Clawd.paper : Clawd.ink }
    MouseArea { id: m; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: key.clicked() }
  }
  component Choice: PixelBox {
    id: choice
    property string label: ""
    property bool primary: false
    signal clicked()
    height: 32
    color: primary ? (c.containsMouse ? Qt.lighter(Clawd.ink, 1.5) : Clawd.ink) : c.containsMouse ? Clawd.softer : Clawd.soft
    opacity: enabled ? 1 : 0.45
    scale: c.pressed ? Style.pressScale : 1
    Accessible.role: Accessible.Button
    Accessible.name: label
    Text { anchors { fill: parent; leftMargin: 6; rightMargin: 6 } horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter; elide: Text.ElideRight; text: choice.label; color: choice.primary ? Clawd.paper : Clawd.ink; font { family: Theme.fontFamily; pixelSize: 12; weight: 650 } }
    MouseArea { id: c; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: choice.clicked() }
  }
  component Body: Text { color: Clawd.inkDim; wrapMode: Text.Wrap; textFormat: Text.PlainText; font { family: Theme.fontFamily; pixelSize: 11 } }
  component Title: Text { color: Clawd.ink; wrapMode: Text.Wrap; textFormat: Text.PlainText; font { family: Theme.fontFamily; pixelSize: 13; weight: 650 } }
  component Field: TextInput {
    id: f
    property string hintText: ""
    verticalAlignment: TextInput.AlignVCenter
    color: Clawd.ink; clip: true
    selectionColor: "#eab59f"; selectedTextColor: Clawd.ink
    font { family: Theme.fontFamily; pixelSize: 13; weight: 500 }
    // an empty Enter starts listening; the first letter turns the microphone off
    function go() { if (text.trim()) { const t = text; text = ""; Clawd.submit(t) } else Clawd.talk() }
    onTextEdited: if (Clawd.hearing) Clawd.send("typing")
    Keys.onReturnPressed: e => { if (!e.isAutoRepeat) go() }
    Keys.onEnterPressed: e => { if (!e.isAutoRepeat) go() }
    Keys.onEscapePressed: Clawd.close()
    Text { visible: !f.text.length; anchors.fill: parent; verticalAlignment: Text.AlignVCenter; elide: Text.ElideRight; text: f.hintText; color: Clawd.inkDim; font: f.font }
  }
  component Wave: Row {
    id: waveRow
    property int bars: 18
    spacing: 2.5
    height: 20
    Repeater {
      model: waveRow.bars
      Rectangle {
        required property int index
        anchors.verticalCenter: parent.verticalCenter
        width: 2.5; color: Clawd.ink
        height: 3 + 17 * Math.min(1, Clawd.levels[Clawd.levels.length - waveRow.bars + index] || 0)
        Behavior on height { NumberAnimation { duration: 90 } }
      }
    }
  }

  // ---- talk or type
  Item {
    anchors.fill: parent
    visible: root.face === "input"
    Field {
      id: field
      anchors { left: parent.left; leftMargin: 14; right: tools.left; rightMargin: 8; top: parent.top; bottom: parent.bottom }
      hintText: Clawd.waiting !== "" ? Clawd.waiting : Clawd.view.partial ? "" : Clawd.hearing ? "Listening, or type…" : "Ask Clawd…"
      Text {
        visible: !field.text.length && !!Clawd.view.partial
        anchors.fill: parent; verticalAlignment: Text.AlignVCenter; elide: Text.ElideLeft; textFormat: Text.PlainText
        text: Clawd.view.partial || ""; color: Clawd.ink; font: field.font
      }
    }
    Row {
      id: tools
      anchors { right: parent.right; rightMargin: 5; verticalCenter: parent.verticalCenter }
      spacing: 5
      Wave { visible: Clawd.hearing && !field.text.length; bars: 9; anchors.verticalCenter: parent.verticalCenter }
      Key { icon: "tune"; tip: "Settings"; visible: !field.text.length && Clawd.connected; onClicked: Clawd.settingsShown = true }
      Key {
        icon: field.text.length ? "send" : "mic"; tip: field.text.length ? "Send" : "Start listening"
        solid: true
        visible: field.text.length > 0 || !Clawd.hearing
        onClicked: field.go()
      }
    }
  }
  Connections {
    target: Clawd
    function onStateChanged() { if (Clawd.state === "input") { field.text = ""; field.forceActiveFocus() } }
  }

  // ---- one line: working, paused, done, a remark
  Item {
    anchors.fill: parent
    visible: root.short
    Text {
      anchors { left: parent.left; leftMargin: 15; right: root.face === "done" ? parent.right : lineTools.left; rightMargin: root.face === "done" ? 10 : 8; verticalCenter: parent.verticalCenter }
      text: Clawd.line
      textFormat: Text.PlainText
      elide: Clawd.view.partial ? Text.ElideLeft : Text.ElideRight
      color: Clawd.ink
      font { family: Theme.fontFamily; pixelSize: 12; weight: 600 }
    }
    Row {
      id: lineTools
      anchors { right: parent.right; rightMargin: 5; verticalCenter: parent.verticalCenter }
      spacing: 5
      Choice { visible: root.face === "paused"; label: "Carry on"; width: 76; height: 28; primary: true; onClicked: Clawd.send("carry") }
      Wave { visible: root.face === "work" && Clawd.hearing; bars: 6; anchors.verticalCenter: parent.verticalCenter }
      Key { visible: root.face === "work"; icon: "stop"; tip: "Stop"; onClicked: Clawd.stop() }
      Key { visible: root.face === "paused"; icon: "close"; tip: "Close"; onClicked: Clawd.close() }
    }
  }

  // ---- may it do this?
  Column {
    id: askCol
    visible: root.face === "ask"
    anchors { left: parent.left; right: parent.right; top: parent.top; margins: 14 }
    spacing: 9
    property var q: null
    property bool loaded: false
    readonly property var live: Clawd.review
    onLiveChanged: if (live) { q = live; loaded = false; details.contentY = 0; ready.restart() }
    // Allow works only once the question is really on screen
    Timer {
      id: ready
      interval: Style.dContentDelay + Style.dContent; repeat: true
      onTriggered: {
        if (!Clawd.review) return stop()
        if (askCol.q.picture && shot.status === Image.Error) { stop(); Clawd.answer(false); return }
        if (!root.shown || (askCol.q.picture && shot.status !== Image.Ready)) return
        stop()
        askCol.loaded = true
        askCol.check()
      }
    }
    property bool read: false
    function check() {
      read = loaded && details.contentY + details.height >= details.contentHeight - 2
    }
    onLoadedChanged: if (!loaded) read = false

    Item {
      width: parent.width; height: Math.max(28, askTitle.implicitHeight)
      Title { id: askTitle; anchors { left: parent.left; leftMargin: 0; right: askStop.left; rightMargin: 8; verticalCenter: parent.verticalCenter } text: askCol.q ? askCol.q.title : "" }
      Key { id: askStop; anchors.right: parent.right; icon: "stop"; tip: "Stop"; onClicked: Clawd.answer("stop") }
    }
    Flickable {
      id: details
      visible: detailText.text !== ""
      width: parent.width; height: Math.min(detailText.implicitHeight, 92)
      contentHeight: detailText.implicitHeight; clip: true
      boundsBehavior: Flickable.StopAtBounds
      onContentYChanged: if (askCol.loaded && !askCol.read) askCol.check()
      Body { id: detailText; width: parent.width; text: askCol.q ? askCol.q.details : "" }
    }
    Rectangle {
      id: frame; clip: true
      readonly property var marker: askCol.q ? askCol.q.marker : null
      readonly property real k: shot.sourceSize.width > 0 ? width / shot.sourceSize.width : 1
      visible: !!askCol.q && !!askCol.q.picture
      width: parent.width
      height: marker ? 104 : Math.min(170, Math.max(40, shot.sourceSize.height * k))
      radius: 10; color: Qt.rgba(0, 0, 0, 0.25)
      Image {
        id: shot
        source: askCol.q && askCol.q.picture ? askCol.q.picture : ""
        width: parent.width
        height: frame.marker ? sourceSize.height * frame.k : parent.height
        fillMode: frame.marker ? Image.Stretch : Image.PreserveAspectFit
        y: frame.marker ? Math.min(0, Math.max(frame.height - height, frame.height / 2 - frame.marker.y * frame.k)) : 0
      }
      // where the click lands
      Rectangle {
        visible: !!frame.marker
        width: frame.marker ? Math.min(300, Math.max(38, (frame.marker.w || 0) * frame.k + 14)) : 0
        height: frame.marker ? Math.min(100, Math.max(38, (frame.marker.h || 0) * frame.k + 14)) : 0
        x: frame.marker ? frame.marker.x * frame.k - width / 2 : 0
        y: frame.marker ? frame.marker.y * frame.k + shot.y - height / 2 : 0
        radius: Math.min(19, height / 2); color: "transparent"
        border { width: 2.5; color: "#ffffff" }
        Rectangle { anchors.fill: parent; anchors.margins: -1.5; radius: parent.radius + 1.5; color: "transparent"; border { width: 1.5; color: Qt.rgba(0, 0, 0, 0.55) } }
      }
    }
    Row {
      width: parent.width; spacing: 8
      Choice { width: (parent.width - 8) / 2; label: askCol.q ? askCol.q.no : ""; onClicked: Clawd.answer(false) }
      Choice { width: (parent.width - 8) / 2; label: askCol.q ? askCol.q.yes : ""; primary: true; enabled: askCol.read; onClicked: Clawd.answer(true) }
    }
    Body {
      width: parent.width; horizontalAlignment: Text.AlignHCenter
      color: Clawd.inkDim; font.pixelSize: 10
      visible: text !== ""
      text: !askCol.q ? "" : askCol.loaded && !askCol.read ? "Scroll to the end first" : Clawd.hearing ? "Or say yes or no" : ""
    }
  }

  // ---- settings
  Column {
    id: settingsCol
    visible: root.face === "settings"
    anchors { left: parent.left; right: parent.right; top: parent.top; margins: 14 }
    spacing: 6
    Item {
      width: parent.width; height: 28
      Title { anchors { left: parent.left; leftMargin: 2; verticalCenter: parent.verticalCenter } text: "Clawd" }
      Key { anchors.right: parent.right; icon: "check"; tip: "Done"; onClicked: Clawd.settingsShown = false }
    }
    ClawdSetting {
      label: "Brain"; key: "brain"; options: [["fast", "Fast"], ["smart", "Smart"], ["local", "Local"]]
      hint: ({ fast: "Claude Sonnet", smart: "Claude Opus", local: "Private, offline" })[Clawd.settings.brain] || ""
    }
    ClawdSetting { label: "Stay on screen"; hint: "Walks around when idle"; options: [[true, "On"], [false, "Off"]]; value: UiState.clawdStays; onPicked: value => UiState.clawdStays = value }
    ClawdSetting { label: "Voice"; hint: "Reads answers aloud"; key: "voice"; options: [[true, "On"], [false, "Off"]] }
    ClawdSetting { label: "Speaker"; hint: "Or start with “Hey Noah”"; key: "speaker"; options: [["clara", "Clara"], ["noah", "Noah"]] }
    ClawdSetting { label: "Keep listening"; hint: "Interrupt or follow up"; key: "follow"; options: [[true, "On"], [false, "Off"]] }
    ClawdSetting { label: "Ask first"; hint: "Sending, deleting, buying"; key: "asks"; options: [["matters", "On"], ["never", "Off"]] }
    ClawdSetting { label: "Pointer"; hint: "Slow is easier to follow"; key: "pointer"; options: [["fast", "Fast"], ["watch", "Slow"]] }
  }

  // ---- an answer, with room for a follow-up
  Item {
    visible: root.face === "reply"
    anchors.fill: parent
    readonly property bool hearing: Clawd.hearing   // the answer stays while it listens for more
    id: replyBox
    Flickable {
      id: replyFlick
      anchors { left: parent.left; right: parent.right; top: parent.top; leftMargin: 18; rightMargin: 18; topMargin: 14 }
      height: Math.min(replyText.implicitHeight, 210)
      contentHeight: replyText.implicitHeight; clip: true
      boundsBehavior: Flickable.StopAtBounds
      Text {
        id: replyText
        width: parent.width
        property string kept: ""
        readonly property string now: Clawd.view.error || Clawd.view.reply || ""
        onNowChanged: if (now !== "") { if (!now.startsWith(kept.slice(0, 20))) replyFlick.contentY = 0; kept = now }
        text: kept
        textFormat: Text.RichText   // escaped by the engine; only bold, lists and links are markup
        wrapMode: Text.Wrap; lineHeight: 1.12
        color: Clawd.ink; linkColor: "#a8492a"
        font { family: Theme.fontFamily; pixelSize: 12; weight: 500 }
        onLinkActivated: url => Clawd.send("link", { value: url })
        HoverHandler { cursorShape: replyText.hoveredLink ? Qt.PointingHandCursor : Qt.ArrowCursor }
      }
    }
    Row {                                // a cut line, then the follow-up
      x: 18; y: parent.height - 49; spacing: 5
      Repeater { model: Math.max(0, Math.floor((replyBox.width - 31) / 10)); Rectangle { width: 5; height: 2; color: Clawd.softer } }
    }
    Item {
      anchors { left: parent.left; right: replyTools.left; bottom: parent.bottom; leftMargin: 5; rightMargin: 6; bottomMargin: 9 }
      height: 30
      Icon { id: hearIcon; visible: replyBox.hearing; anchors { left: parent.left; leftMargin: 12; verticalCenter: parent.verticalCenter } name: "mic"; size: 13; color: "#a8492a" }
      Wave { id: hearWave; visible: replyBox.hearing; bars: 14; anchors { left: hearIcon.right; leftMargin: 9; verticalCenter: parent.verticalCenter } }
      Text {
        visible: replyBox.hearing; anchors { left: hearWave.right; leftMargin: 9; right: parent.right; rightMargin: 10; verticalCenter: parent.verticalCenter }
        text: Clawd.view.partial || (Clawd.speaking ? "Talk over me any time" : "Listening"); textFormat: Text.PlainText; elide: Text.ElideLeft; color: Clawd.inkDim; font { family: Theme.fontFamily; pixelSize: 11; weight: 500 }
      }
      Field { id: followUp; visible: !replyBox.hearing; anchors { fill: parent; leftMargin: 13; rightMargin: 10 } font.pixelSize: 12; hintText: "Ask something else…" }
    }
    Row {
      id: replyTools
      anchors { right: parent.right; rightMargin: 10; bottom: parent.bottom; bottomMargin: 10 }
      spacing: 6
      Key { visible: !replyBox.hearing; icon: followUp.text.length ? "send" : "mic"; tip: "Ask"; solid: true; onClicked: followUp.go() }
      Key { visible: replyBox.hearing; icon: "keyboard"; tip: "Type instead"; onClicked: { Clawd.send("typing"); followUp.forceActiveFocus() } }
      Key { icon: Clawd.speaking ? "volume_off" : "close"; tip: Clawd.speaking ? "Stop talking" : "Close"; onClicked: Clawd.speaking ? Clawd.send("quiet") : Clawd.close() }
    }
  }
}
