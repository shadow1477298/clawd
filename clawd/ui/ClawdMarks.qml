import QtQuick
import QtQuick.Shapes

// What Clawd draws over the screen: boxes, circles, arrows and labels. Presses go through it.
Overlay {
  id: win
  visible: Clawd.marks.length > 0

  Repeater {
    model: Clawd.marks
    Item {
      id: mark
      required property var modelData
      readonly property color tint: modelData.color || "#ff9f0a"
      readonly property bool round: modelData.kind === "circle"
      readonly property real w: Math.max(modelData.w, 34) + 14
      readonly property real h: Math.max(modelData.h, 26) + 12
      x: modelData.x; y: modelData.y
      opacity: 0
      NumberAnimation on opacity { to: 1; duration: 220 }

      Rectangle {
        id: ring
        visible: mark.modelData.kind === "box" || mark.round
        readonly property real side: Math.max(mark.w, mark.h)
        width: mark.round && mark.w < 160 ? side : mark.w
        height: mark.round && mark.w < 160 ? side : mark.h
        anchors.centerIn: parent
        radius: mark.round ? Math.min(width, height) / 2 : 10
        color: Qt.alpha(mark.tint, 0.10)
        border { width: 3; color: mark.tint }
        SequentialAnimation on scale {
          running: ring.visible && win.visible; loops: 3
          NumberAnimation { from: 1.12; to: 1; duration: 420; easing.type: Easing.OutCubic }
          PauseAnimation { duration: 500 }
        }
      }
      // the arrow comes from the side with more room
      Shape {
        id: arrow
        width: 1; height: 1
        visible: mark.modelData.kind === "arrow"
        readonly property int sx: mark.x > win.width / 2 ? -1 : 1
        readonly property int sy: mark.y > win.height / 2 ? -1 : 1
        preferredRendererType: Shape.CurveRenderer
        ShapePath {
          strokeColor: mark.tint; strokeWidth: 5; fillColor: "transparent"; capStyle: ShapePath.RoundCap; joinStyle: ShapePath.RoundJoin
          startX: 92 * arrow.sx; startY: 92 * arrow.sy
          PathLine { x: 8 * arrow.sx; y: 8 * arrow.sy }
          PathMove { x: 30 * arrow.sx; y: 8 * arrow.sy }
          PathLine { x: 8 * arrow.sx; y: 8 * arrow.sy }
          PathLine { x: 8 * arrow.sx; y: 30 * arrow.sy }
        }
      }
      Rectangle {
        id: tag
        readonly property bool pointed: mark.modelData.kind === "arrow"
        readonly property bool below: mark.y < win.height - 120
        visible: label.text !== ""
        width: label.width + 24; height: label.height + 14; radius: 12
        color: mark.modelData.background || Qt.rgba(0.11, 0.12, 0.14, 0.92)
        border { width: 1; color: Qt.rgba(1, 1, 1, 0.16) }
        x: Math.max(8 - mark.x, Math.min(win.width - 8 - width - mark.x,
             pointed ? (mark.x > win.width / 2 ? -96 - width : 96) : -width / 2))
        y: pointed ? (mark.y > win.height / 2 ? -96 - height / 2 : 96 - height / 2)
          : mark.modelData.kind === "text" ? -height / 2
          : below ? ring.height / 2 + 10 : -ring.height / 2 - 10 - height
        Text {
          id: label
          anchors.centerIn: parent
          width: Math.min(implicitWidth, 320)
          text: mark.modelData.label
          textFormat: Text.PlainText; wrapMode: Text.Wrap
          color: mark.modelData.background && mark.modelData.color ? mark.tint : "#ffffff"
          font { family: Theme.fontFamily; pixelSize: 14; weight: 600 }
        }
      }
    }
  }
}
