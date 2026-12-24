pragma Singleton
import QtQuick

QtObject {
  readonly property int dContent: 280
  readonly property int dContentDelay: 120
  readonly property int dShape: 480
  readonly property int easeShape: Easing.OutBack
  readonly property real overshoot: 0.85
  readonly property real pressScale: 0.94
  readonly property color text: "#f2f2f2"
}
