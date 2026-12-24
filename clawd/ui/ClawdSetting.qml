import QtQuick

// One row in Clawd's settings: a name and a few choices.
Item {
  id: row
  property string label: ""
  property string hint: ""
  property var options: []            // [value, name]
  property string key: ""
  property var value: Clawd.settings[key]
  signal picked(var value)
  onPicked: value => { if (key !== "") Clawd.set(key, value) }
  width: parent.width; height: 34
  Column {
    anchors { left: parent.left; leftMargin: 2; right: seg.left; rightMargin: 8; verticalCenter: parent.verticalCenter }
    Text { text: row.label; color: Clawd.ink; font { family: Theme.fontFamily; pixelSize: 12; weight: 600 } }
    Text { visible: text !== ""; text: row.hint; width: parent.width; elide: Text.ElideRight; color: Clawd.inkDim; font { family: Theme.fontFamily; pixelSize: 10 } }
  }
  PixelBox {
    id: seg
    anchors { right: parent.right; verticalCenter: parent.verticalCenter }
    width: choices.width + 4; height: 28; color: Clawd.soft
    Row {
      id: choices
      x: 2; y: 2
      Repeater {
        model: row.options
        PixelBox {
          id: choice
          required property var modelData
          readonly property bool active: row.value === modelData[0]
          width: name.implicitWidth + 20; height: 24
          color: active ? Clawd.ink : pick.containsMouse ? Clawd.softer : "transparent"
          Accessible.role: Accessible.Button
          Accessible.name: row.label + ": " + modelData[1]
          Text { id: name; anchors.centerIn: parent; text: choice.modelData[1]; color: choice.active ? Clawd.paper : Clawd.ink; font { family: Theme.fontFamily; pixelSize: 11; weight: 600 } }
          MouseArea { id: pick; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: row.picked(choice.modelData[0]) }
        }
      }
    }
  }
}
