import QtQuick
import QtQuick.Window

// A see-through window over the whole screen. Presses go through it except in `touch`, a list of rectangles.
// clawd/app.py does the part each system does its own way.
Window {
  id: win
  title: "Clawd overlay"                 // desk.py knows his windows by it
  property var touch: []
  property string keyboard: "none"        // none, wanted (a press on it gives it the keyboard), now
  x: Host.area.x; y: Host.area.y; width: Host.area.width; height: Host.area.height
  color: "transparent"
  flags: Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool | Qt.NoDropShadowWindowHint | Qt.WindowDoesNotAcceptFocus
  onTouchChanged: Host.touch(win, touch)
  onKeyboardChanged: Host.keyboard(win, keyboard)
  onVisibleChanged: if (visible) { Host.shown(win); Host.touch(win, touch); Host.keyboard(win, keyboard) }
}
