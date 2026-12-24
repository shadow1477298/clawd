import QtQuick

// A flat box with Clawd's stepped corners.
Item {
  id: box
  property color color: Clawd.soft
  property int step: 3
  Rectangle { x: box.step; width: box.width - 2 * box.step; height: box.height; color: box.color; visible: box.color.a > 0 }
  Rectangle { y: box.step; width: box.step; height: box.height - 2 * box.step; color: box.color; visible: box.color.a > 0 }
  Rectangle { x: box.width - box.step; y: box.step; width: box.step; height: box.height - 2 * box.step; color: box.color; visible: box.color.a > 0 }
}
