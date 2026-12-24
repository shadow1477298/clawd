#!/usr/bin/env python3
"""What you start. Draws Clawd (ui/*.qml) over the screen, starts his engine (clawdd.py) when he is called, and sits in the tray.

`clawd` calls him, `clawd --settings`, `clawd --stop` and `clawd --quit` do what they say; if he already runs, they only tell him.
`clawd --setup` changes brain or voice, `clawd --remove` takes him off the computer.
"""
import ctypes, hmac, json, os, re, secrets, shutil, socket, subprocess, sys, threading, time

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
from paths import HERE, LINK, LINUX, LOG, MAC, QUIET, SETTINGS, STATE, WINDOWS, private

ACTIONS = ("settings", "stop", "quit", "start")


def read(path):
    try:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
            return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def tell(what):
    """Reach the Clawd that already runs. False when none does."""
    link = read(LINK)
    try:
        with socket.create_connection(("127.0.0.1", link["port"]), 2) as s:
            s.sendall(json.dumps({"token": link["token"], "role": "call", "what": what}).encode() + b"\n")
            return s.recv(3) == b"ok\n"
    except (OSError, KeyError, TypeError, OverflowError):
        return False


if __name__ == "__main__" and {"--setup", "--remove"} & set(sys.argv):
    sys.exit(subprocess.run([sys.executable, os.path.join(HERE, "setup.py"), *(a for a in sys.argv[1:] if a != "--setup")]).returncode)
wanted = next((a[2:] for a in sys.argv[1:] if a[2:] in ACTIONS), "toggle")
if __name__ == "__main__" and "--selftest" not in sys.argv and tell(wanted) or wanted in ("stop", "quit"):
    sys.exit()

if LINUX and "QT_QPA_PLATFORM" not in os.environ and os.environ.get("DISPLAY"):
    os.environ["QT_QPA_PLATFORM"] = "xcb"          # Wayland lets no window place itself; its X11 side does
os.environ.setdefault("QT_QUICK_CONTROLS_STYLE", "Basic")

from PySide6.QtCore import QAbstractNativeEventFilter, QEvent, QObject, QPointF, QRectF, Qt, QTimer, QUrl, Property, Signal, Slot
from PySide6.QtGui import QColor, QCursor, QIcon, QPainter, QPixmap, QWindow
from PySide6.QtNetwork import QHostAddress, QTcpServer
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

import desk as desks


class Glass:
    """Lets presses through the window except on him, gives it the keyboard and keeps it on top. One class for each system."""
    def __init__(self, desk):
        self.desk = desk

    def dress(self, win): pass
    def touch(self, win, rects): pass
    def focus(self, win): win.requestActivate()
    def give_back(self): pass
    def escape(self): return False                 # is Escape down
    def shortcut(self, call): pass                 # Ctrl+Alt+C


class Hover(Glass):
    """Windows and macOS: a window takes all presses or none, so it changes as the pointer comes and goes."""
    def __init__(self, desk):
        super().__init__(desk)
        self.areas, self.through = {}, {}
        self.timer = QTimer(interval=30, timeout=self.look)
        self.timer.start()

    def touch(self, win, rects):
        self.areas[win] = rects
        self.look()

    def look(self):
        p = QPointF(QCursor.pos())
        for win, rects in self.areas.items():
            if not win.isVisible() or QApplication.mouseButtons() != Qt.NoButton:      # not in the middle of a drag
                continue
            at = p - QPointF(win.position())
            through = not any(r.contains(at) for r in rects)
            if self.through.get(win) != through:
                self.through[win] = through
                self.pass_through(win, through)


class WindowsGlass(Hover):
    before = None

    def __init__(self, desk):
        super().__init__(desk)
        t = ctypes.wintypes
        self.u = ctypes.WinDLL("user32")
        self.u.GetWindowLongPtrW.argtypes, self.u.GetWindowLongPtrW.restype = [t.HWND, ctypes.c_int], ctypes.c_ssize_t
        self.u.SetWindowLongPtrW.argtypes = [t.HWND, ctypes.c_int, ctypes.c_ssize_t]
        self.u.GetForegroundWindow.restype = t.HWND
        self.u.SetForegroundWindow.argtypes = [t.HWND]

    def pass_through(self, win, on):
        id = int(win.winId())
        style = self.u.GetWindowLongPtrW(id, -20)
        self.u.SetWindowLongPtrW(id, -20, (style | 0x20 | 0x80000) if on else (style & ~0x20 | 0x80000))

    def focus(self, win):
        self.before = self.u.GetForegroundWindow()
        win.requestActivate()
        self.desk.front(int(win.winId()))              # Windows gives the keyboard only to who had the last key press

    def give_back(self):
        if self.before:
            self.u.SetForegroundWindow(self.before)
        self.before = None

    def escape(self): return bool(self.u.GetAsyncKeyState(0x1B) & 0x8000)

    def shortcut(self, call):
        class Keys(QAbstractNativeEventFilter):
            def nativeEventFilter(self, kind, message):
                if ctypes.wintypes.MSG.from_address(int(message)).message == 0x312:
                    call()
                return False, 0
        self.keys = Keys()
        QApplication.instance().installNativeEventFilter(self.keys)
        self.u.RegisterHotKey(None, 1, 0x4003, ord("C"))


class MacGlass(Hover):
    before = None

    def window(self, win):
        import objc
        return objc.objc_object(c_void_p=int(win.winId())).window()

    def dress(self, win):
        w = self.window(win)
        w.setLevel_(25)                              # above the menu bar's level, so also above the Dock
        w.setCollectionBehavior_(1 | 16 | 64 | 256)  # on every space, not moved by Mission Control, not in the Cmd+` cycle
        w.setHidesOnDeactivate_(False)
        w.setHasShadow_(False)

    def pass_through(self, win, on): self.window(win).setIgnoresMouseEvents_(on)

    def focus(self, win):
        from AppKit import NSApplication, NSWorkspace
        self.before = NSWorkspace.sharedWorkspace().frontmostApplication()
        NSApplication.sharedApplication().activateIgnoringOtherApps_(True)
        win.requestActivate()
        self.window(win).makeKeyWindow()

    def give_back(self):
        if self.before:
            self.before.activateWithOptions_(2)
        self.before = None

    def escape(self):
        import Quartz
        return bool(Quartz.CGEventSourceKeyState(0, 53))

    def shortcut(self, call):
        from AppKit import NSEvent
        def pressed(e):
            if e.keyCode() == 8 and e.modifierFlags() & 0xFFFF0000 & ~0x10000 == 0xC0000:      # Control and Option, nothing else
                call()
        self.keys = NSEvent.addGlobalMonitorForEventsMatchingMask_handler_(1 << 10, pressed)


class X11Glass(Glass):
    before = None

    def __init__(self, desk):
        super().__init__(desk)
        from Xlib import X, display
        from Xlib.ext import shape
        self.X, self.shape, self.d = X, shape, display.Display()
        self.d.set_error_handler(lambda *_: None)    # a window that is just gone
        self.managed = bool(os.environ.get("WAYLAND_DISPLAY"))

    def own(self, win): return self.d.create_resource_object("window", int(win.winId()))

    def dress(self, win):
        if not self.managed:
            win.setFlag(Qt.BypassWindowManagerHint, True)     # so that no window manager moves, frames or lists it

    def touch(self, win, rects):
        k = win.devicePixelRatio()
        areas = [tuple(round(v * k) for v in (r.x(), r.y(), r.width(), r.height())) for r in rects]
        self.own(win).shape_rectangles(self.shape.SO.Set, self.shape.SK.Input, 0, 0, 0, areas)
        self.d.sync()

    def focus(self, win):
        if self.managed:
            return win.requestActivate()
        self.before = self.d.get_input_focus().focus
        self.own(win).set_input_focus(self.X.RevertToPointerRoot, self.X.CurrentTime)
        self.d.sync()

    def give_back(self):
        if self.before and not isinstance(self.before, int):
            self.before.set_input_focus(self.X.RevertToPointerRoot, self.X.CurrentTime)
            self.d.sync()
        self.before = None

    def escape(self):
        code = self.d.keysym_to_keycode(0xFF1B)
        return bool(self.d.query_keymap()[code // 8] >> code % 8 & 1)

    def shortcut(self, call):
        if self.managed:
            return                                   # on Wayland the desktop's own settings bind `clawd` to a key
        from Xlib import X, display

        def wait():
            d = display.Display()
            d.set_error_handler(lambda *_: None)     # another app has this shortcut
            root, code = d.screen().root, d.keysym_to_keycode(ord("c"))
            for locks in (0, X.LockMask, X.Mod2Mask, X.LockMask | X.Mod2Mask):
                root.grab_key(code, X.ControlMask | X.Mod1Mask | locks, False, X.GrabModeAsync, X.GrabModeAsync)
            while True:
                if d.next_event().type == X.KeyPress:
                    call()
        threading.Thread(target=wait, daemon=True).start()


class Host(QObject):
    """What the QML asks for."""
    met, lost, received, called = Signal(), Signal(), Signal(str), Signal(str)
    windowsMoved, areaChanged, staysChanged, fullscreenChanged, mouseChanged = Signal(), Signal(), Signal(), Signal(), Signal()
    looked, pressed, songChanged, bars, beat, heard = Signal(list, bool), Signal(), Signal(), Signal(str), Signal(str), Signal(str, bool)

    def __init__(self, app, test):
        super().__init__()
        self.app, self.test, self.desk = app, test, desks.this()
        self.glass = Glass(self.desk)
        if app.platformName() in ("windows", "cocoa", "xcb"):
            self.glass = {"windows": WindowsGlass, "cocoa": MacGlass, "xcb": X11Glass}[app.platformName()](self.desk)
        self.token, self.engine, self.helper, self.log = secrets.token_hex(16), None, None, None
        self.server = QTcpServer(self)
        self.server.listen(QHostAddress.LocalHost, 0)
        self.server.newConnection.connect(self.arrived)
        with private(LINK) as f:
            json.dump({"port": self.server.serverPort(), "token": self.token}, f)
        self._stays, self._full, self._mouse = bool(read(STATE).get("stays", True)), False, QPointF(-1, -1)
        self.apps, self.wins, self.modes, self.busy, self.timers = [], [], {}, False, set()
        self.last_escape, self.was_down, self.closing = 0, False, False
        self._font = app.font().family()
        self.looked.connect(self.saw)
        self.pressed.connect(lambda: self.called.emit("toggle"))
        self.measure()
        for s in app.screens():
            s.geometryChanged.connect(self.measure)
            s.availableGeometryChanged.connect(self.measure)
        app.primaryScreenChanged.connect(self.measure)
        self.pointer = QTimer(self, interval=40, timeout=self.point)
        self.pointer.start()
        self.sight = QTimer(self, interval=500, timeout=self.look)
        self.sight.start()
        self.looking = False
        self._song, self._wireless, self.cava, self.dancing = "", False, None, False
        self.heard.connect(self.playing)
        self.beat.connect(self.bars)
        self.music = QTimer(self, interval=3000, timeout=lambda: threading.Thread(target=self.ask_song, daemon=True).start())
        if LINUX and shutil.which("cava") and shutil.which("playerctl") and not test:
            self.music.start()
        app.installEventFilter(self)
        if not test:
            self.glass.shortcut(self.pressed.emit)

    # ---- the screen
    def measure(self, *_):
        s = self.app.primaryScreen()
        g, free = s.geometry(), s.availableGeometry()
        floor = free.bottom() + 1 - g.y()
        # one pixel short on Windows, which takes a window as large as the screen for a full-screen game
        self._area = {"x": g.x(), "y": g.y(), "width": g.width(), "height": g.height() - WINDOWS, "floor": floor if floor < g.height() else g.height() - 3}
        k = 1.0 if MAC else s.devicePixelRatio()
        self.screen = dict(type="screen", x=g.x(), y=g.y(), width=round(g.width() * k), height=round(g.height() * k), scale=k)
        self.desk.screen(*(self.screen[n] for n in ("x", "y", "width", "height", "scale")))
        self.areaChanged.emit()
        self.send(json.dumps(self.screen))

    def look(self):
        """The other windows, for him to walk on. Asked for beside the drawing, so that he never stutters."""
        if self.looking or not self._stays or not self.desk.can_arrange:
            return
        self.looking = True

        def work():
            rows, full = [], False
            try:
                rows = [w for w in self.desk.windows() if not w["minimized"] and w.get("here", True)]
                full = bool(rows and rows[0]["fullscreen"])
            except Exception as e:                   # never the end of him
                print("windows:", type(e).__name__, e, flush=True)
            self.looked.emit([dict(id=str(w["id"]), x=w["x"], y=w["y"], w=w["w"], h=w["h"], top=w["y"]) for w in rows if not w["fullscreen"]], full)
        threading.Thread(target=work, daemon=True).start()

    def saw(self, rows, full):
        self.looking = False
        if full != self._full:
            self._full = full
            self.fullscreenChanged.emit()
        if rows != self.apps:
            self.apps = rows
            for w in self.wins:
                if w.isVisible():
                    w.raise_()
            self.windowsMoved.emit()

    def point(self):
        p = QPointF(QCursor.pos()) - QPointF(self._area["x"], self._area["y"])
        if p != self._mouse:
            self._mouse = p
            self.mouseChanged.emit()
        if self.busy:                                # Escape twice stops him, in any app
            down = self.glass.escape()
            if down and not self.was_down:
                now = time.monotonic()
                if now - self.last_escape < 0.8:
                    self.called.emit("stop")
                self.last_escape = now
            self.was_down = down

    area = Property("QVariantMap", lambda self: self._area, notify=areaChanged)
    font = Property(str, lambda self: self._font, constant=True)
    quiet = Property(bool, lambda self: False, constant=True)
    fullscreen = Property(bool, lambda self: self._full, notify=fullscreenChanged)
    mouse = Property(QPointF, lambda self: self._mouse, notify=mouseChanged)

    def set_stays(self, on):
        if on != self._stays:
            self._stays = on
            if not self.test:
                with private(STATE) as f:
                    json.dump({"stays": on}, f)
            self.staysChanged.emit()
    stays = Property(bool, lambda self: self._stays, set_stays, notify=staysChanged)

    @Slot(result="QVariantList")
    def windows(self): return self.apps

    # ---- his see-through windows
    @Slot(QWindow)
    def shown(self, win):
        if win not in self.wins:
            self.wins.append(win)
        self.glass.dress(win)

    @Slot(QWindow, "QVariantList")
    def touch(self, win, rects):
        if win.isVisible():
            self.glass.touch(win, [QRectF(r) for r in rects])

    @Slot(QWindow, str)
    def keyboard(self, win, mode):
        old, self.modes[win] = self.modes.get(win, "none"), mode
        if not win.isVisible() or mode == old and mode != "now":
            return
        if mode == "now":
            self.take_keyboard(win)
        elif mode == "none" and win.property("typing"):
            win.setProperty("typing", False)
            if not LINUX:
                win.setFlag(Qt.WindowDoesNotAcceptFocus, True)
                self.renew(win)
            self.glass.give_back()

    def take_keyboard(self, win):
        if win.property("typing") and win.isActive():
            return
        if not win.property("typing") and not LINUX:
            win.setFlag(Qt.WindowDoesNotAcceptFocus, False)
            self.renew(win)
        win.setProperty("typing", True)
        self.glass.focus(win)

    def renew(self, win):
        """Changing a flag makes Qt set the window's style again."""
        self.glass.dress(win)
        if hasattr(self.glass, "through"):
            self.glass.through.pop(win, None)
            self.glass.look()

    def eventFilter(self, thing, event):
        if event.type() == QEvent.MouseButtonPress and self.modes.get(thing) == "wanted":
            self.take_keyboard(thing)
        return False

    # ---- the engine and the others
    def child(self, name, **env):
        if not self.log:
            self.log = open(LOG, "w", encoding="utf-8", errors="replace")
        # its input stays open as long as this runs, so that it notices when this ends
        return subprocess.Popen([sys.executable, "-u", os.path.join(HERE, name)], stdin=subprocess.PIPE, stdout=self.log, stderr=self.log,
                                env={**os.environ, "CLAWD_APP_PID": str(os.getpid()), "PYTHONIOENCODING": "utf-8", "PYTHONFAULTHANDLER": "1", **env}, **QUIET)

    @Slot()
    def startEngine(self):
        if not self.helper or self.helper.poll() is not None:
            self.helper = self.child("clawdd.py", CLAWD_PORT=str(self.server.serverPort()), CLAWD_TOKEN=self.token)

    # ---- music to dance to (Linux with cava): it hears what the speakers play, never the microphone
    def ask_song(self):
        song = self.desk.playing() if self._stays else ""
        out = desks.sh("pactl", "get-default-sink")[1] if song.startswith("Playing") else ""
        self.heard.emit(song if song.startswith("Playing") else "", out.startswith("bluez"))

    def playing(self, song, wireless):
        if (song, wireless) != (self._song, self._wireless):
            self._song, self._wireless = song, wireless
            self.songChanged.emit()

    song = Property(str, lambda self: self._song, notify=songChanged)
    wireless = Property(bool, lambda self: self._wireless, notify=songChanged)

    @Slot(bool)
    def listen(self, on):
        self.dancing = on
        if on and not (self.cava and self.cava.poll() is None):
            try:
                self.cava = subprocess.Popen(["cava", "-p", os.path.join(HERE, "ui", "share", "clawd-beat.conf")], stdin=subprocess.DEVNULL,
                                             stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
            except OSError:
                return
            threading.Thread(target=lambda out=self.cava.stdout: [self.beat.emit(line.strip()) for line in out], daemon=True).start()
        elif not on and self.cava:
            self.cava.terminate()

    def arrived(self):
        while link := self.server.nextPendingConnection():
            link.setProperty("role", "")
            link.readyRead.connect(lambda link=link: self.hear(link))
            link.disconnected.connect(lambda link=link: self.left(link))
            QTimer.singleShot(3000, link, lambda link=link: link.property("role") or link.abort())

    def hear(self, link):
        while link.canReadLine():
            text = bytes(link.readLine()).decode(errors="replace").strip()
            if link.property("role") == "engine":
                self.from_engine(text)
                continue
            try:
                m = json.loads(text)
                right = hmac.compare_digest(str(m["token"]).encode(), self.token.encode())
            except (ValueError, KeyError, TypeError):
                right = False
            if not right:
                return link.abort()
            link.setProperty("role", m.get("role"))
            if m.get("role") == "engine":
                self.engine = link
                self.send(json.dumps(self.screen))
                self.met.emit()
            else:
                link.write(b"ok\n")
                link.disconnectFromHost()
                if m.get("what") == "quit":
                    self.app.quit()
                elif m.get("what") != "start":
                    self.called.emit(str(m.get("what")))
        if link.property("role") != "engine" and link.bytesAvailable() > 4096:
            link.abort()

    def left(self, link):
        if link is self.engine:
            self.engine, self.busy = None, False
            if not self.closing:
                self.lost.emit()
        if not self.closing:                         # at the end Qt has already taken it away
            link.deleteLater()

    def from_engine(self, text):
        try:
            m = json.loads(text)
        except ValueError:
            return
        kind = m.get("type")
        if kind == "timer":
            self.remind(m["seconds"], m["label"])
        else:
            if kind == "view":
                self.busy = m.get("mode") == "working"
            self.received.emit(text)

    @Slot(str)
    def send(self, text):
        if self.engine:
            self.engine.write(text.encode() + b"\n")

    def remind(self, seconds, label):
        t = QTimer(self, singleShot=True, interval=int(min(seconds, 24 * 3600) * 1000))

        def ring():
            self.timers.discard(t)
            self.app.beep()
            self.tray.showMessage("Clawd", label or "Time is up", self.tray.icon(), 15000)
        t.timeout.connect(ring)
        t.start()
        self.timers.add(t)

    def close(self):
        self.closing = True
        self.listen(False)
        p = self.helper
        if p and p.poll() is None:
            p.stdin.close()                          # it ends by itself then
            try:
                p.wait(7)
            except subprocess.TimeoutExpired:
                p.kill()
        if read(LINK).get("token") == self.token:
            os.unlink(LINK)


def crab():
    """The tray's picture of him."""
    rows = ("..######..", "..#O##O#..", "##########", "..######..", "..#.##.#..")
    pix = QPixmap(66, 66)
    pix.fill(Qt.transparent)
    p = QPainter(pix)
    for y, row in enumerate(rows):
        for x, c in enumerate(row):
            if c != ".":
                p.fillRect(3 + x * 6, 12 + y * 9, 6, 9, QColor("#241510" if c == "O" else "#d97757"))
    p.end()
    return QIcon(pix)


def main():
    test = "--selftest" in sys.argv
    if MAC:
        from AppKit import NSApplication
        NSApplication.sharedApplication().setActivationPolicy_(1)     # no Dock icon
    app = QApplication(sys.argv[:1])
    app.setApplicationName("Clawd")
    app.setQuitOnLastWindowClosed(False)
    app.setWindowIcon(crab())
    if MAC:
        NSApplication.sharedApplication().setActivationPolicy_(1)
    host = Host(app, test)
    qml = QQmlApplicationEngine()
    problems = []
    qml.warnings.connect(lambda ws: [problems.append(w.toString()) or print(w.toString(), file=sys.stderr, flush=True) for w in ws])
    qml.rootContext().setContextProperty("Host", host)
    qml.load(QUrl.fromLocalFile(os.path.join(HERE, "ui", "Main.qml")))
    if not qml.rootObjects():
        sys.exit("Clawd's windows could not be loaded.")

    menu = QMenu()
    for text, what in (("Call Clawd", "toggle"), ("Settings", "settings"), ("Stop", "stop")):
        menu.addAction(text, lambda what=what: host.called.emit(what))
    menu.addAction("On screen or away", lambda: host.set_stays(not host._stays))
    menu.addSeparator()
    menu.addAction("Quit", app.quit)
    host.tray = QSystemTrayIcon(app.windowIcon(), app)
    host.tray.setToolTip("Clawd")
    host.tray.setContextMenu(menu)
    if not MAC:                                      # there a click opens the menu
        host.tray.activated.connect(lambda why: why == QSystemTrayIcon.Trigger and host.called.emit("toggle"))
    host.tray.show()
    if test:
        import selftest
        selftest.run(app, host, problems)
    elif wanted == "settings" or "--open" in sys.argv:
        QTimer.singleShot(600, lambda: host.called.emit("settings" if wanted == "settings" else "toggle"))
    code = app.exec()
    host.close()
    host.tray.hide()
    if sys.stdout:                                   # none without a terminal on Windows
        sys.stdout.flush()
    if WINDOWS:                                      # taking Qt apart, or unloading it, can crash there
        k = ctypes.WinDLL("kernel32")
        k.GetCurrentProcess.restype, k.TerminateProcess.argtypes = ctypes.c_void_p, [ctypes.c_void_p, ctypes.c_uint]
        k.TerminateProcess(k.GetCurrentProcess(), code)
    os._exit(code)                                   # nothing is left to do; libraries only complain while ending


if __name__ == "__main__":
    if WINDOWS:
        import ctypes.wintypes
    main()
