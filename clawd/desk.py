"""What differs between systems: windows, pointer, keys, screenshots, sound volume, apps. One class each, all with the same methods.

Positions are the ones the screen's owner sees (scaling already taken out), counted from the main screen's corner.
Windows are {"id", "app", "title", "x", "y", "w", "h", "space", "minimized", "fullscreen"}, front first.
"""
import ctypes, functools, glob, json, os, re, shutil, subprocess, sys, threading, time

from paths import HOME, MAC, QUIET, WINDOWS

OURS = "Clawd overlay"                          # his own see-through windows (ui/Overlay.qml)


def sh(*cmd, limit=10, data=None):
    try:
        p = subprocess.run(cmd, capture_output=True, input=data, timeout=limit, **QUIET)
        return p.returncode, p.stdout.decode(errors="replace").strip()
    except (OSError, subprocess.TimeoutExpired):
        return 1, ""


class Desk:
    name = "computer"
    can_see = can_touch = can_arrange = True     # screenshots; mouse and keyboard; other apps' windows
    super_key = "cmd"

    def __init__(self):
        self.x = self.y = 0                      # the main screen's corner and size, in the system's own numbers
        self.width, self.height, self.scale = 1920, 1080, 1.0
        self.keys = self.mouse = None
        self.held = threading.Lock()

    def screen(self, x, y, width, height, scale):
        self.x, self.y, self.width, self.height, self.scale = x, y, width, height, scale or 1.0

    def inward(self, x, y):
        return (x - self.x) / self.scale, (y - self.y) / self.scale

    def outward(self, x, y):
        return round(self.x + x * self.scale), round(self.y + y * self.scale)

    def window(self, id, app, title, x, y, w, h, space=1, minimized=False, fullscreen=False):
        x, y = self.inward(x, y)
        return dict(id=id, app=app or "", title=title or "", x=round(x), y=round(y), w=round(w / self.scale), h=round(h / self.scale),
                    space=space, minimized=minimized, fullscreen=fullscreen)

    # ---- to be filled in by each system
    def windows(self): return []
    def active(self): return next((w for w in self.windows() if not w["minimized"]), None)
    def control(self, action, win, space=None): return False
    def goto(self, space): return False
    def find_apps(self): return {}               # {name in small letters: (name, how to start it, other words for it)}
    def launch(self, app): pass
    def open(self, what): pass
    def shell(self, command): return ["bash", "-c", "cd ~; " + command]
    def volume(self): return None                # (percent, muted)
    def set_volume(self, percent=None, muted=None): return False
    def brightness(self, change, percent): return False
    def playing(self): return ""

    # ---- the same everywhere
    def grab(self, box=None):
        """The main screen or a part (x, y, w, h) of it as a picture."""
        import mss
        from PIL import Image
        x, y, w, h = box or (0, 0, self.width / self.scale, self.height / self.scale)
        left, top = self.outward(x, y)
        with mss.mss() as s:
            p = s.grab({"left": left, "top": top, "width": max(1, round(w * self.scale)), "height": max(1, round(h * self.scale))})
        return Image.frombytes("RGB", p.size, p.bgra, "raw", "BGRX")

    def hands(self):
        if not self.keys:
            from pynput import keyboard, mouse
            self.keys, self.mouse = keyboard.Controller(), mouse.Controller()
        return self.keys, self.mouse

    def cursor(self):
        x, y = self.inward(*self.hands()[1].position)
        return round(x), round(y)

    def move(self, x, y):
        self.hands()[1].position = self.outward(x, y)

    def act(self, line):
        """One line of what hand.c understands. False when a key is not known."""
        from pynput.keyboard import Key, KeyCode
        from pynput.mouse import Button
        what, _, rest = line.partition(" ")
        with self.held:
            keys, mouse = self.hands()
            if what == "move":
                self.move(*map(int, rest.split()[:2]))
            elif what in ("down", "up"):
                getattr(mouse, "press" if what == "down" else "release")(getattr(Button, rest))
            elif what == "scroll":
                dx, dy = map(int, rest.split())
                mouse.scroll(dx, -dy)
            elif what == "text":
                keys.type(rest)
            elif what == "key":
                names = {"Return": "enter", "Escape": "esc", "Prior": "page_up", "Next": "page_down", "super": "cmd", "plus": "+", "minus": "-"}
                found = []
                for k in rest.split():
                    k = names.get(k, k)
                    if len(k) == 1:
                        found.append(KeyCode.from_char(k.lower() if len(rest.split()) > 1 else k))
                    elif hasattr(Key, k.lower()):
                        found.append(getattr(Key, k.lower()))
                    else:
                        return False
                for k in found:
                    keys.press(k)
                for k in reversed(found):
                    keys.release(k)
        return True

    def tap(self, key):
        from pynput.keyboard import Key
        k = getattr(Key, key)
        self.hands()[0].press(k)
        self.hands()[0].release(k)

    def media(self, action, seconds=0):
        """play, pause, toggle, next, previous. False when that is known not to have worked."""
        self.tap({"next": "media_next", "previous": "media_previous"}.get(action, "media_play_pause"))

    def allowed(self):
        """What the person still has to allow in the system's settings, or ""."""
        return ""

    def facts(self):
        disk = shutil.disk_usage(HOME)
        return [f"disk {disk.free // 10**9} GB free of {disk.total // 10**9}"]


# ---------------------------------------------------------------- Linux
def desktop_entries():
    import configparser
    apps, share = {}, os.environ.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share"
    folders = [*reversed(share.split(":")), "/var/lib/flatpak/exports/share", "/var/lib/snapd/desktop", f"{HOME}/.local/share/flatpak/exports/share", f"{HOME}/.local/share"]
    for folder in folders:
        for path in glob.glob(folder + "/applications/**/*.desktop", recursive=True):
            c = configparser.ConfigParser(interpolation=None, strict=False)
            try:
                c.read(path, encoding="utf-8")
                d = c["Desktop Entry"]
            except (configparser.Error, KeyError, UnicodeDecodeError):
                continue
            if d.get("NoDisplay") != "true" and d.get("Hidden") != "true" and d.get("Type") == "Application" and d.get("Name"):
                apps[d["Name"].lower()] = (d["Name"], os.path.basename(path), (d.get("GenericName", "") + " " + d.get("Keywords", "")).lower())
    return apps


class Linux(Desk):
    """Any Linux desktop where other windows are out of reach (Wayland): talking, apps, sound and commands work."""
    name = "Linux"
    can_see = can_touch = can_arrange = False
    super_key = "super"

    def find_apps(self): return desktop_entries()

    def spawn(self, *cmd):
        try:
            subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
            return True
        except OSError:
            return False

    def launch(self, app): return self.spawn("gtk-launch", app[1]) or self.spawn("gio", "launch", app[1])
    def open(self, what): return self.spawn("xdg-open", what)
    def cursor(self): return None

    def volume(self):
        code, text = sh("wpctl", "get-volume", "@DEFAULT_AUDIO_SINK@")
        if m := code == 0 and re.search(r"([\d.]+)", text):
            return round(float(m[1]) * 100), "MUTED" in text
        code, text = sh("pactl", "get-sink-volume", "@DEFAULT_SINK@")
        if m := code == 0 and re.search(r"(\d+)%", text):
            return int(m[1]), "yes" in sh("pactl", "get-sink-mute", "@DEFAULT_SINK@")[1]

    def set_volume(self, percent=None, muted=None):
        ok = True
        if percent is not None:
            ok = not sh("wpctl", "set-volume", "@DEFAULT_AUDIO_SINK@", f"{percent}%")[0] or not sh("pactl", "set-sink-volume", "@DEFAULT_SINK@", f"{percent}%")[0]
        if muted is not None:
            ok = not sh("wpctl", "set-mute", "@DEFAULT_AUDIO_SINK@", str(int(muted)))[0] or not sh("pactl", "set-sink-mute", "@DEFAULT_SINK@", str(int(muted)))[0]
        return ok

    def brightness(self, change, percent):
        return not sh("brightnessctl", "set", f"{'+' if change == '+' else ''}{percent}%{'-' if change == '-' else ''}")[0]

    def playing(self):
        code, text = sh("playerctl", "metadata", "--format", "{{status}}: {{title}} by {{artist}} ({{playerName}})")
        return "" if code else text[:120]

    def media(self, action, seconds=0):
        return not sh("playerctl", "play-pause" if action == "toggle" else action)[0]

    def facts(self):
        def read(path):
            try:
                with open(path) as f:
                    return f.read().strip()
            except OSError:
                return ""
        rows = [f"Battery {read(b + '/capacity')}% ({read(b + '/status').lower()})" for b in glob.glob("/sys/class/power_supply/BAT*")]
        mem = dict(re.findall(r"(\w+):\s+(\d+)", read("/proc/meminfo")))
        up = [os.path.basename(os.path.dirname(p)) for p in glob.glob("/sys/class/net/[ew]*/operstate") if read(p) == "up"]
        return rows + super().facts() + [f"memory {int(mem['MemAvailable']) / 2**20:.1f} GB free of {int(mem['MemTotal']) / 2**20:.0f}",
                                         "online via " + ", ".join(up) if up else "offline"]


class X11(Linux):
    can_see = can_touch = can_arrange = True

    def __init__(self):
        super().__init__()
        from Xlib import X, Xatom, display, error
        self.X, self.Xatom, self.error = X, Xatom, error
        self.d = display.Display()
        self.root = self.d.screen().root
        self.width, self.height = self.d.screen().width_in_pixels, self.d.screen().height_in_pixels
        self.busy = threading.RLock()

    def atom(self, name): return self.d.intern_atom(name)

    def get(self, win, name):
        p = win.get_full_property(self.atom(name), self.X.AnyPropertyType)
        return p.value if p else None

    def text(self, win, name):
        v = self.get(win, name)
        return v.decode(errors="replace") if isinstance(v, bytes) else v or ""

    def windows(self):
        with self.busy:
            ids = self.get(self.root, "_NET_CLIENT_LIST_STACKING")
            if ids is None:
                ids = self.get(self.root, "_NET_CLIENT_LIST")
            here = self.get(self.root, "_NET_CURRENT_DESKTOP")
            here = here[0] if here is not None and len(here) else 0
            rows = [self.about(id, here) for id in reversed(ids if ids is not None else [])]
            return sorted((r for r in rows if r), key=lambda r: not r["here"])

    def about(self, id, here):
        try:
            w = self.d.create_resource_object("window", id)
            title = self.text(w, "_NET_WM_NAME") or w.get_wm_name() or ""
            kinds = self.get(w, "_NET_WM_WINDOW_TYPE")
            if title == OURS or any(k in (self.atom("_NET_WM_WINDOW_TYPE_DOCK"), self.atom("_NET_WM_WINDOW_TYPE_DESKTOP")) for k in (kinds if kinds is not None else [])):
                return None
            state = self.get(w, "_NET_WM_STATE")
            state = list(state) if state is not None else []
            space = self.get(w, "_NET_WM_DESKTOP")
            space = space[0] if space is not None and len(space) else here
            g, at = w.get_geometry(), w.translate_coords(self.root, 0, 0)
            left, right, top, bottom = self.get(w, "_NET_FRAME_EXTENTS") or (0, 0, 0, 0)
            app = (w.get_wm_class() or ("", ""))[1]
            row = self.window(id, app, title, -at.x - left, -at.y - top, g.width + left + right, g.height + top + bottom,
                              space + 1, self.atom("_NET_WM_STATE_HIDDEN") in state, self.atom("_NET_WM_STATE_FULLSCREEN") in state)
            return {**row, "here": space in (here, 0xFFFFFFFF)}
        except (self.error.XError, TypeError, ValueError):
            return None                          # it closed while we looked

    def active(self):
        with self.busy:
            v = self.get(self.root, "_NET_ACTIVE_WINDOW")
        return next((w for w in self.windows() if v is not None and len(v) and w["id"] == v[0]), None)

    def tell(self, win, name, *data):
        from Xlib.protocol import event
        with self.busy:
            w = self.d.create_resource_object("window", win) if win else self.root
            e = event.ClientMessage(window=w, client_type=self.atom(name), data=(32, (list(data) + [0] * 5)[:5]))
            self.root.send_event(e, event_mask=self.X.SubstructureRedirectMask | self.X.SubstructureNotifyMask)
            self.d.flush()
        return True

    def control(self, action, win, space=None):
        id = win["id"]
        if action == "close": return self.tell(id, "_NET_CLOSE_WINDOW", 0, 2)
        if action == "move": return self.tell(id, "_NET_WM_DESKTOP", space - 1, 2)
        if action == "minimize": return self.tell(id, "WM_CHANGE_STATE", 3)
        self.tell(id, "_NET_ACTIVE_WINDOW", 2, 0)
        if action == "fullscreen": return self.tell(id, "_NET_WM_STATE", 2, self.atom("_NET_WM_STATE_FULLSCREEN"), 0, 2)
        if action == "maximize": return self.tell(id, "_NET_WM_STATE", 1, self.atom("_NET_WM_STATE_MAXIMIZED_VERT"), self.atom("_NET_WM_STATE_MAXIMIZED_HORZ"), 2)
        return action == "focus"

    def goto(self, space): return self.tell(0, "_NET_CURRENT_DESKTOP", space - 1)
    def cursor(self): return Desk.cursor(self)


class Hyprland(Linux):
    """hands.py has its own ways here; this is only what the crab himself needs."""
    name = "Hyprland"
    can_see = can_touch = can_arrange = True

    def windows(self):
        try:
            rows = json.loads(sh("hyprctl", "clients", "-j")[1])
            shown = {m["activeWorkspace"]["id"] for m in json.loads(sh("hyprctl", "monitors", "-j")[1])}
        except (ValueError, KeyError):
            return []
        rows.sort(key=lambda c: c.get("focusHistoryID", 99))
        return [self.window(c["address"], c["class"], c["title"], *c["at"], *c["size"], c["workspace"].get("id", 0), c["workspace"].get("id") not in shown, bool(c.get("fullscreen")))
                for c in rows if c.get("mapped", True) and c["title"] != OURS]

    def grab(self, box=None):
        import io
        from PIL import Image
        part = ["-g", "%d,%d %dx%d" % tuple(map(round, box))] if box else []
        p = subprocess.run(["grim", *part, "-t", "ppm", "-"], capture_output=True, timeout=10)
        return Image.open(io.BytesIO(p.stdout)).convert("RGB")

    def cursor(self):
        m = re.findall(r"-?\d+", sh("hyprctl", "cursorpos")[1])
        return (int(m[0]), int(m[1])) if len(m) == 2 else None


# ---------------------------------------------------------------- Windows
class Windows(Desk):
    name = "Windows PC"
    super_key = "win"

    def __init__(self):
        super().__init__()
        from ctypes import wintypes as t
        self.t, self.u, self.k, self.dwm = t, ctypes.WinDLL("user32"), ctypes.WinDLL("kernel32"), ctypes.WinDLL("dwmapi")
        try:
            self.u.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))      # real pixels, not made-up ones
        except AttributeError:
            pass
        self.seek = ctypes.WINFUNCTYPE(t.BOOL, t.HWND, t.LPARAM)
        for f in ("GetWindowTextLengthW", "IsWindowVisible", "IsIconic", "SetForegroundWindow", "GetWindowLongW", "ShowWindow", "PostMessageW", "GetClassNameW",
                  "GetWindowTextW", "GetWindowRect", "GetWindowThreadProcessId"):
            getattr(self.u, f).argtypes = {"GetWindowLongW": [t.HWND, ctypes.c_int], "ShowWindow": [t.HWND, ctypes.c_int],
                                           "PostMessageW": [t.HWND, t.UINT, t.WPARAM, t.LPARAM], "GetClassNameW": [t.HWND, t.LPWSTR, ctypes.c_int],
                                           "GetWindowTextW": [t.HWND, t.LPWSTR, ctypes.c_int], "GetWindowRect": [t.HWND, ctypes.POINTER(t.RECT)],
                                           "GetWindowThreadProcessId": [t.HWND, ctypes.POINTER(t.DWORD)]}.get(f, [t.HWND])
        self.u.EnumWindows.argtypes = [self.seek, t.LPARAM]
        self.u.GetForegroundWindow.restype = t.HWND
        self.dwm.DwmGetWindowAttribute.argtypes = [t.HWND, t.DWORD, ctypes.c_void_p, t.DWORD]
        self.k.OpenProcess.restype, self.k.OpenProcess.argtypes = t.HANDLE, [t.DWORD, t.BOOL, t.DWORD]
        self.k.CloseHandle.argtypes = [t.HANDLE]
        self.k.QueryFullProcessImageNameW.argtypes = [t.HANDLE, t.DWORD, t.LPWSTR, ctypes.POINTER(t.DWORD)]
        self.width, self.height = self.u.GetSystemMetrics(0), self.u.GetSystemMetrics(1)

    def program(self, hwnd):
        pid, size, name = self.t.DWORD(), self.t.DWORD(520), ctypes.create_unicode_buffer(520)
        self.u.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        h = self.k.OpenProcess(0x1000, False, pid.value)
        if h:
            self.k.QueryFullProcessImageNameW(h, 0, name, ctypes.byref(size))
            self.k.CloseHandle(h)
        return os.path.splitext(os.path.basename(name.value))[0]

    def windows(self):
        rows, u = [], self.u

        def see(hwnd, _):
            n = u.GetWindowTextLengthW(hwnd)
            if not n or not u.IsWindowVisible(hwnd) or u.GetWindowLongW(hwnd, -20) & 0x80:       # tool windows
                return True
            hidden = self.t.DWORD()
            self.dwm.DwmGetWindowAttribute(hwnd, 14, ctypes.byref(hidden), 4)
            kind, title, r = ctypes.create_unicode_buffer(80), ctypes.create_unicode_buffer(n + 1), self.t.RECT()
            u.GetClassNameW(hwnd, kind, 80)
            u.GetWindowTextW(hwnd, title, n + 1)
            if hidden.value or kind.value in ("Progman", "WorkerW", "Shell_TrayWnd") or title.value == OURS:
                return True
            if self.dwm.DwmGetWindowAttribute(hwnd, 9, ctypes.byref(r), ctypes.sizeof(r)):       # without its invisible border
                u.GetWindowRect(hwnd, ctypes.byref(r))
            full = r.left <= self.x and r.top <= self.y and r.right >= self.x + self.width and r.bottom >= self.y + self.height
            rows.append(self.window(hwnd, self.program(hwnd), title.value, r.left, r.top, r.right - r.left, r.bottom - r.top, 1, bool(u.IsIconic(hwnd)), full))
            return True
        u.EnumWindows(self.seek(see), 0)
        return rows

    def active(self):
        front = self.u.GetForegroundWindow()
        return next((w for w in self.windows() if w["id"] == front), None)

    def front(self, hwnd):
        if self.u.IsIconic(hwnd):
            self.u.ShowWindow(hwnd, 9)
        self.u.keybd_event(0x87, 0, 0, 0)          # F24: whoever sent the last key may bring a window to the front
        self.u.keybd_event(0x87, 0, 2, 0)
        return bool(self.u.SetForegroundWindow(hwnd))

    def control(self, action, win, space=None):
        id = win["id"]
        if action == "close": return bool(self.u.PostMessageW(id, 0x10, 0, 0))
        if action in ("minimize", "maximize"): self.u.ShowWindow(id, 6 if action == "minimize" else 3); return True
        if action == "focus": return self.front(id)
        if action == "fullscreen": return self.front(id) and self.act("key F11")
        return False

    def cursor(self):
        p = self.t.POINT()
        self.u.GetCursorPos(ctypes.byref(p))
        x, y = self.inward(p.x, p.y)
        return round(x), round(y)

    def move(self, x, y): self.u.SetCursorPos(*self.outward(x, y))

    @staticmethod
    def powershell(text, **more):
        return sh("powershell.exe", "-NoProfile", "-NonInteractive", "-Command", "[Console]::OutputEncoding=[Text.Encoding]::UTF8; " + text, limit=25, **more)

    def find_apps(self):
        try:
            rows = json.loads(self.powershell("Get-StartApps | Select-Object Name, AppID | ConvertTo-Json -Compress")[1])
        except ValueError:
            return {}
        return {r["Name"].lower(): (r["Name"], r["AppID"], "") for r in (rows if isinstance(rows, list) else [rows])}

    def launch(self, app): subprocess.Popen(["explorer.exe", "shell:AppsFolder\\" + app[1]])
    def open(self, what): os.startfile(what)
    def shell(self, command): return ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", "[Console]::OutputEncoding=[Text.Encoding]::UTF8; Set-Location ~; " + command]

    def speakers(self):
        import comtypes
        from pycaw.pycaw import AudioUtilities
        comtypes.CoInitialize()
        return AudioUtilities.GetSpeakers().EndpointVolume

    def volume(self):
        try:
            v = self.speakers()
            return round(v.GetMasterVolumeLevelScalar() * 100), bool(v.GetMute())
        except Exception:                        # no sound device; comtypes has many ways to say so
            return None

    def set_volume(self, percent=None, muted=None):
        try:
            v = self.speakers()
            if percent is not None: v.SetMasterVolumeLevelScalar(percent / 100, None)
            if muted is not None: v.SetMute(int(muted), None)
            return True
        except Exception:
            return False

    def brightness(self, change, percent):
        now = "(Get-CimInstance -Namespace root/WMI -ClassName WmiMonitorBrightness).CurrentBrightness"
        want = f"[Math]::Max(1, [Math]::Min(100, {now + change if change else ''}{int(percent)}))"
        return not self.powershell(f"$ErrorActionPreference='Stop'; Get-CimInstance -Namespace root/WMI -ClassName WmiMonitorBrightnessMethods | "
                                   f"Invoke-CimMethod -MethodName WmiSetBrightness -Arguments @{{Timeout=1; Brightness=[byte]{want}}}")[0]

    def facts(self):
        class Power(ctypes.Structure):
            _fields_ = [("plugged", ctypes.c_byte), ("flag", ctypes.c_ubyte), ("percent", ctypes.c_ubyte), ("x", ctypes.c_byte), ("a", self.t.DWORD), ("b", self.t.DWORD)]

        class Memory(ctypes.Structure):
            _fields_ = [("size", self.t.DWORD), ("load", self.t.DWORD)] + [(n, ctypes.c_ulonglong) for n in ("total", "free", "c", "d", "e", "f", "g")]
        p, m = Power(), Memory(size=ctypes.sizeof(Memory))
        self.k.GetSystemPowerStatus(ctypes.byref(p))
        self.k.GlobalMemoryStatusEx(ctypes.byref(m))
        battery = [f"Battery {p.percent}% ({'charging' if p.plugged else 'discharging'})"] if p.percent <= 100 and not p.flag & 128 else []
        return battery + super().facts() + [f"memory {m.free / 2**30:.1f} GB free of {m.total / 2**30:.0f}"]


# ---------------------------------------------------------------- macOS
class Mac(Desk):
    name = "Mac"

    def __init__(self):
        super().__init__()
        self.hands()                             # reads the keyboard layout; macOS ends a program that does so beside its main thread
        self.windows()                           # Python loads Apple's libraries bit by bit as they are used, and two threads doing so at once
        from AppKit import NSRunningApplication  # noqa: F401  break it: so each is used once here, before there are threads

    def windows(self):
        import Quartz as q
        rows, me = [], os.environ.get("CLAWD_APP_PID", str(os.getpid()))
        for w in q.CGWindowListCopyWindowInfo(q.kCGWindowListOptionOnScreenOnly | q.kCGWindowListExcludeDesktopElements, q.kCGNullWindowID) or []:
            b = w["kCGWindowBounds"]
            if w.get("kCGWindowLayer") or str(w.get("kCGWindowOwnerPID")) == me or b["Width"] < 60 or b["Height"] < 40:
                continue
            full = b["Width"] >= self.width and b["Height"] >= self.height
            row = self.window(int(w["kCGWindowNumber"]), w.get("kCGWindowOwnerName"), w.get("kCGWindowName"), b["X"], b["Y"], b["Width"], b["Height"], 1, False, full)
            rows.append({**row, "pid": int(w["kCGWindowOwnerPID"])})
        return rows

    @staticmethod
    def script(text, *args): return sh("osascript", "-", *map(str, args), data=text.encode())

    def control(self, action, win, space=None):
        from AppKit import NSRunningApplication
        app = NSRunningApplication.runningApplicationWithProcessIdentifier_(win["pid"])
        if action != "minimize" and app:
            app.activateWithOptions_(3)
        do = {"focus": 'perform action "AXRaise" of w', "close": 'click (first button of w whose subrole is "AXCloseButton")',
              "minimize": 'set value of attribute "AXMinimized" of w to true', "maximize": 'perform action "AXZoomWindow" of w',
              "fullscreen": 'set value of attribute "AXFullScreen" of w to not (value of attribute "AXFullScreen" of w)'}.get(action)
        if not do:
            return False
        return not self.script('on run a\ntell application "System Events" to tell (first process whose unix id is ((item 1 of a) as integer))\n'
                               'set w to window 1\nrepeat with x in windows\nif name of x is (item 2 of a) then set w to contents of x\nend repeat\n'
                               f'{do}\nend tell\nend run', win["pid"], win["title"])[0]

    def find_apps(self):
        apps = {}
        for folder in ("/System/Applications", "/System/Applications/Utilities", "/Applications", "/Applications/Utilities", HOME + "/Applications"):
            for path in glob.glob(folder + "/*.app"):
                name = os.path.basename(path)[:-4]
                apps[name.lower()] = (name, path, "")
        if os.path.exists("/System/Library/CoreServices/Finder.app"):
            apps["finder"] = ("Finder", "/System/Library/CoreServices/Finder.app", "files")
        return apps

    def launch(self, app): return not sh("open", "-a", app[1])[0]
    def open(self, what): return not sh("open", what)[0]
    def shell(self, command): return ["/bin/bash", "-c", "cd ~; " + command]

    def volume(self):
        m = re.search(r"output volume:(\d+).*output muted:(\w+)", sh("osascript", "-e", "get volume settings")[1])
        return (int(m[1]), m[2] == "true") if m else None

    def set_volume(self, percent=None, muted=None):
        what = f"output volume {int(percent)}" if percent is not None else f"output muted {str(bool(muted)).lower()}"
        return not sh("osascript", "-e", "set volume " + what)[0]

    def brightness(self, change, percent):
        if not change:
            return False                         # macOS only offers the keys
        for _ in range(max(1, round(int(percent) / 6))):
            if self.script(f'tell application "System Events" to key code {144 if change == "+" else 145}')[0]:
                return False
        return True

    def allowed(self):
        import Quartz as q
        from ApplicationServices import AXIsProcessTrusted
        need = [] if q.CGPreflightScreenCaptureAccess() else ["Screen & System Audio Recording"]
        return " and ".join(need + ([] if AXIsProcessTrusted() else ["Accessibility"]))

    def facts(self):
        rows = [f"Battery {m[1]}% ({m[2]})" for m in [re.search(r"(\d+)%; ([\w ]+);", sh("pmset", "-g", "batt")[1])] if m]
        total = sh("sysctl", "-n", "hw.memsize")[1]
        return rows + super().facts() + ([f"memory {int(total) / 2**30:.0f} GB"] if total.isdigit() else [])


@functools.lru_cache(None)
def this():
    """The one for this computer."""
    if WINDOWS: return Windows()
    if MAC: return Mac()
    if os.environ.get("HYPRLAND_INSTANCE_SIGNATURE") and shutil.which("hyprctl"): return Hyprland()
    if os.environ.get("DISPLAY") and not os.environ.get("WAYLAND_DISPLAY"):
        try:
            return X11()
        except Exception as e:                   # no X server after all
            print("X11:", type(e).__name__, file=sys.stderr)
    return Linux()
