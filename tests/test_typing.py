"""What is typed while Clawd is still starting must stay. Runs his bubble without a screen and without the engine."""
import json, os, sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
UI = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "clawd", "ui")
from PySide6.QtCore import QObject, QUrl, Signal, Slot
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlComponent, QQmlEngine


class Host(QObject):
    met, lost, received, called = Signal(), Signal(), Signal(str), Signal(str)
    sent = []

    @Slot()
    def startEngine(self): pass

    @Slot(str)
    def send(self, text): self.sent.append(json.loads(text)["type"])


app, engine, host = QGuiApplication(sys.argv), QQmlEngine(), Host()
engine.rootContext().setContextProperty("Host", host)
part = QQmlComponent(engine)
part.setData(b'import QtQuick\nItem { property string now: Clawd.state; property var seen: []; onNowChanged: seen = seen.concat([now]) }',
             QUrl.fromLocalFile(os.path.join(UI, "Test.qml")))
item = part.create()
assert item, part.errorString()
view = lambda **k: host.received.emit(json.dumps({"type": "view", "mode": "input", **k}))
seen = lambda: [s for s in item.property("seen").toVariant()]

host.called.emit("toggle")                  # called for the first time: the field opens before the engine is up
host.met.emit()
view(open=False)
view(open=True, hearing=True)
assert seen()[-1:] == ["input"] and "" not in seen()[1:], f"the field was emptied on the way: {seen()}"
view(open=False)
assert item.property("now") == "", "he does not close"
host.called.emit("toggle")
host.lost.emit()
assert item.property("now") == "", "he stays open without his engine"
print("typing ok", seen())
