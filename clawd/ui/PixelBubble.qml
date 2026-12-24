import QtQuick
import QtQuick.Shapes

// Clawd's speech bubble, in pixel steps like his own. The tail points at him, `tail` is its height.
Shape {
  id: root
  property real tail: 25
  property bool toRight: true          // the side he is on
  property bool pointed: true
  property int c: height < 60 ? 4 : 5
  readonly property int deep: height < 60 ? 1 : 2     // steps in a corner
  transform: Scale { origin.x: root.width / 2; xScale: root.toRight ? 1 : -1 }
  ShapePath {
    fillColor: Clawd.paper; strokeColor: "transparent"; strokeWidth: 0
    PathPolyline {
      path: {
        const w = root.width, h = root.height, c = root.c, t = Math.round(root.tail), p = []
        const stairs = (x, y, dx, dy, first) => {      // a corner: from one side to the next
          for (let i = root.deep; i > 0; i--) {
            const a = i * c, b = (root.deep - i) * c, e = (root.deep - i + 1) * c
            if (first) p.push(Qt.point(x + dx * a, y + dy * b), Qt.point(x + dx * a, y + dy * e))
            else p.push(Qt.point(x + dx * b, y + dy * a), Qt.point(x + dx * e, y + dy * a))
          }
        }
        stairs(w, 0, -1, 1, true)
        p.push(Qt.point(w, root.deep * c))
        if (root.pointed) p.push(Qt.point(w, t - c), Qt.point(w + 3 * c, t - c), Qt.point(w + 3 * c, t), Qt.point(w + 2 * c, t), Qt.point(w + 2 * c, t + c),
                                 Qt.point(w + c, t + c), Qt.point(w + c, t + 2 * c), Qt.point(w, t + 2 * c))
        stairs(w, h, -1, -1, false)
        p.push(Qt.point(w - root.deep * c, h))
        stairs(0, h, 1, -1, true)
        p.push(Qt.point(0, h - root.deep * c))
        stairs(0, 0, 1, 1, false)
        p.push(Qt.point(root.deep * c, 0), p[0])
        return p
      }
    }
  }
}
