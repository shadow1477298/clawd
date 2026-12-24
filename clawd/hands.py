"""What Clawd can do on this computer (hands_any.py has what differs outside Hyprland). Everything the AI may use is in TOOLS; anything that matters asks first."""
import asyncio, base64, configparser, glob, io, json, os, pathlib, re, shlex, shutil, subprocess, time
from urllib.parse import quote

import aiohttp
from PIL import Image, ImageChops

from paths import DATA, HOME, QUIET, RUN

HAND = os.path.join(DATA, "hand")                # built from hand.c by setup.py
WTYPE = "wtype"
SHOT = os.path.join(RUN, "ask.jpg")              # deleted as soon as you answered
WIDE = 1280                                      # pictures for the AI are this wide
TOP, BAR = 45, 30                                 # Clawd stands this far down at the top of the screen, above the windows; their title bars

xy = {"x": {"type": "integer"}, "y": {"type": "integer"}}


def tool(name, text, need=(), /, **fields):
    return {"name": name, "description": text,
            "inputSchema": {"type": "object", "properties": fields, "required": list(need)}}


def one(*names, text=""):
    return {"type": "string", "enum": list(names), **({"description": text} if text else {})}


S, N, B = {"type": "string"}, {"type": "number"}, {"type": "boolean"}
# spoken at once when the step worked, which saves a whole round trip
SAY = {**S, "description": "Only when this step completes the request: the few words to tell the person, e.g. \"Playing it now.\" They hear it if the step works, and you are finished."}
TOOLS = [
    tool("open", "Open an app by name, a web address, or a file or folder. For a web search open the search address directly, "
         "e.g. https://www.youtube.com/results?search_query=…", ["what"], what=S, say=SAY),
    tool("window", "Control a window. `which` is part of its title or app name; leave it out for the focused window. "
         "`workspace` is needed for move and goto.", ["action"],
         action=one("focus", "close", "fullscreen", "float", "move", "goto", "center"), which=S, workspace={"type": "integer"}, say=SAY),
    tool("media", "Music, sound and screen brightness. `value` is a percentage for volume and brightness (or a change such as "
         "\"+10\"), seconds for seek.", ["action"],
         action=one("play", "pause", "toggle", "next", "previous", "seek", "volume", "mute", "unmute", "brightness", "playing"), value=S, say=SAY),
    tool("screen", "See the screen, or one window even if it is hidden or on another workspace (`window` = part of its title or app name). "
         "`zoom` enlarges an area [x, y, width, height] of the full picture for small text. Clicks always use positions in the full screen picture.",
         window=S, zoom={"type": "array", "items": {"type": "integer"}}),
    tool("act", "Use the mouse and keyboard, then see the result. Give every step you are sure about at once: e.g. click a field, type, press Return. "
         "Positions are in the latest full screen picture. press takes names like Return, Escape, Tab, Down, ctrl+l, super+2. "
         "`doing` says in a few words what this does. `risk` must be honest: send (message, post, email, form), delete, buy, or change "
         "(account or system settings); none for everything else.", ["steps", "doing", "risk"],
         say=SAY, doing=S, risk=one("none", "send", "delete", "buy", "change"),
         steps={"type": "array", "items": {"type": "object", "required": ["do"], "properties": {
             "do": one("click", "double_click", "right_click", "move", "drag", "scroll", "type", "press", "wait"), **xy,
             "to_x": {"type": "integer"}, "to_y": {"type": "integer"}, "text": S, "keys": S,
             "amount": {**N, "description": "scroll: notches, positive is down. wait: seconds"}}}}),
    tool("draw", "Draw over the screen to point things out or teach: box, circle, arrow (pointing at x,y), text. x,y is the middle of the thing; w,h its size. "
         "Replaces what was drawn before; an empty list clears it. `wait` = true waits until the person has used the marked thing, then shows you the screen: "
         "use it to guide somebody one step at a time.", ["items"], wait=B, seconds={**N, "description": "how long it stays, normally 12"},
         items={"type": "array", "items": {"type": "object", "required": ["kind", "x", "y"], "properties": {
             "kind": one("box", "circle", "arrow", "text"), **xy, "w": {"type": "integer"}, "h": {"type": "integer"}, "label": S,
             "color": {**S, "description": "e.g. #ff9f0a"}, "background": S}}}),
    tool("wait_for_change", "Wait until something on the screen changes (a page or download finishes), then see it.", seconds=N),
    tool("command", "Run a shell command and read its output: find files, read text, system information, anything without a window. "
         "Reading is instant; commands that change something ask the person first. `why` is shown to them.", ["command", "why"], command=S, why=S),
    tool("timer", "Notify the person later.", ["minutes", "text"], minutes=N, text=S, say=SAY),
]

# ---- which commands only read
READ = set("ls cat head tail wc grep rg fd file stat du df free uptime date cal whoami uname hostname ps pgrep id groups lsblk lscpu lsusb lspci sensors "
           "nvidia-smi upower bc jq uniq cut tr echo printf which basename dirname realpath tree acpi pwd sort locale exa eza bat".split())
READ_SUB = {"git": {"status", "log"}, "systemctl": {"status", "is-active", "is-enabled", "list-units", "list-timers", "list-unit-files"},
            "hyprctl": {"clients", "monitors", "activewindow", "workspaces", "version"}, "wpctl": {"status", "get-volume"},
            "playerctl": {"status", "metadata"}, "pacman": {"-Q", "-Qi", "-Qs", "-Ql", "-Ss", "-Si"}, "bluetoothctl": {"devices", "show"}}
SECRET = re.compile(r"\.ssh|\.gnupg|\.env\b|\.aws|token|secret|passw|credential|keyring|cookies|\.netrc|wallet|/\.[^/\s]*[*?\[]|/proc/\S*environ", re.I)
RUIN = re.compile(r"\brm\b.*(\s/|\s~|\$HOME|\*)|\bmkfs|\bdd\b.*of=/dev|>\s*/dev/(sd|nvme|r?disk)|\bdiskutil\s+(erase|partition|apfs)|\bshred\b|:\(\)\s*\{", re.S)


def only_reads(command):
    if SECRET.search(command) or re.search(r"[>`\n]|\$\(|<\(|(?<!&)&(?!&)", command.replace("2>/dev/null", "").replace("2>&1", "")):
        return False
    for part in re.split(r"\|\||&&|[|;]", command.replace("2>/dev/null", "").replace("2>&1", "")):
        try:
            words = shlex.split(part)
        except ValueError:
            return False
        if not words:
            return False
        name, rest = words[0], words[1:]
        if name in READ_SUB:
            sub = next(iter(rest), "")
            if name == "systemctl" and sub == "--user":
                sub = next(iter(rest[1:]), "")
            if sub not in READ_SUB[name] or any(w.startswith(("--output", "--ext")) for w in rest):
                return False
        elif name not in READ:
            return False
        if name in ("fd", "rg", "sort", "tree", "bat") and any(re.match(r"-[a-zA-Z]*[xXo]|--exec|--pre|--output", w) for w in rest):
            return False                         # these can start programs or write files
        if name == "hostname" and rest:
            return False
    return True


def where(c):
    """Minimized windows sit in a special workspace without a number."""
    space = c.get("workspace") or {}
    return f"workspace {space['id']}" if "id" in space else "minimized" if "minimized" in space.get("name", "") else "hidden"


class TookOver(Exception):
    """The person moved the mouse. They come first."""


class Hands:
    def __init__(self, settings, ask, note, draw, at):
        self.settings, self.ask, self.note, self.draw_marks = settings, ask, note, draw
        self.at, self.feet = at, set()              # tells Clawd where to stand; the heights he was seen at
        self.hand, self.lock = None, asyncio.Lock()
        self.left_at, self.left_when = None, 0       # where Clawd last put the pointer
        self.grid = None                             # the local model counts positions 0-1000
        self.screen_size = (1920, 1080)
        self.origin = (0, 0)
        self.stopped = False
        self.apps = None
        self.weather = ""
        self.failed = False                          # the last tool did not do what was asked

    # ---- small helpers
    async def run(self, *cmd, data=None, limit=15):
        try:
            p = await asyncio.create_subprocess_exec(*cmd, stdin=-1 if data is not None else asyncio.subprocess.DEVNULL, stdout=-1, stderr=asyncio.subprocess.STDOUT, **QUIET)
        except OSError:
            return 127, f"{cmd[0]} is not installed.".encode()
        try:
            text, _ = await asyncio.wait_for(p.communicate(data), limit)
        except asyncio.TimeoutError:
            p.kill()
            return 124, b"It took too long and was stopped."
        except asyncio.CancelledError:
            if p.returncode is None:
                p.kill()
            raise
        return p.returncode, text

    async def hypr(self, what):
        code, text = await self.run("hyprctl", *what.split(), "-j")
        try:
            return json.loads(text)
        except ValueError:
            return [] if what in ("clients", "monitors") else {}

    async def lua(self, text):
        return (await self.run("hyprctl", "eval", text))[1].decode().strip()

    async def go_workspace(self, n):
        return await self.lua(f"hl.dispatch(hl.dsp.focus({{ workspace = {n} }}))")

    reads = staticmethod(only_reads)
    can_not = staticmethod(lambda what: "")

    def shell(self, command):
        return "bash", "-c", "cd ~; " + command

    def remind(self, seconds, text):
        """clawdd.py puts the real one here."""

    async def monitor(self):
        rows = await self.hypr("monitors")
        m = next((r for r in rows if r.get("focused")), rows[0] if rows else None)
        if m:
            self.screen_size = (round(m["width"] / m["scale"]), round(m["height"] / m["scale"]))
            self.origin = (m["x"], m["y"])
        return m

    async def cursor(self):
        m = re.findall(r"-?\d+", (await self.run("hyprctl", "cursorpos"))[1].decode())
        return (int(m[0]), int(m[1])) if len(m) == 2 else None

    async def find(self, which):
        rows = [c for c in await self.hypr("clients") if c.get("mapped", True)]
        rows.sort(key=lambda c: c.get("focusHistoryID", 99))
        if not which:
            return rows[0] if rows else None
        want = which.lower().strip()
        for test in (lambda c: want == c["class"].lower(), lambda c: want in c["class"].lower() or want in c["title"].lower(),
                     lambda c: any(w in (c["class"] + " " + c["title"]).lower() for w in want.split() if len(w) > 3)):
            hit = next((c for c in rows if test(c)), None)
            if hit:
                return hit

    async def context(self):
        """A short description of the moment, so simple requests need no look at the screen."""
        clients, active, player, volume = await asyncio.gather(
            self.hypr("clients"), self.hypr("activewindow"),
            self.run("playerctl", "metadata", "--format", "{{status}}: {{title}} by {{artist}} ({{playerName}})"),
            self.run("wpctl", "get-volume", "@DEFAULT_AUDIO_SINK@"))
        rows = [f"- {c['class']}: {c['title'][:70]} ({where(c)}{', focused' if c['address'] == active.get('address') else ''})" for c in clients[:14]]
        return "\n".join([time.strftime("%A %d %B %Y, %H:%M"), "Windows:", *(rows or ["none"]),
                          "Music: " + (player[1].decode().strip()[:120] if player[0] == 0 else "nothing"),
                          volume[1].decode().strip(), self.machine(), *([self.weather] if self.weather else [])])

    async def learn_weather(self):
        """The forecast from wttr.in, only when you gave a place in the settings. Kept for an hour."""
        place = self.settings.get("place", "").strip()
        if not place:
            return
        try:
            async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=15)) as http:
                async with http.get("https://wttr.in/" + quote(place) + "?format=j1") as r:
                    d = await r.json(content_type=None)
            now, days = d["current_condition"][0], []
            for name, day in zip(("today", "tomorrow", "the day after"), d["weather"]):
                noon = day["hourly"][4]
                days.append(f"{name} {day['mintempC']}-{day['maxtempC']}°C, {noon['weatherDesc'][0]['value'].strip().lower()}, rain {max(int(h['chanceofrain']) for h in day['hourly'])}%")
            self.weather = f"Weather in {place}: now {now['temp_C']}°C, {now['weatherDesc'][0]['value'].strip().lower()}; " + "; ".join(days)
        except (OSError, aiohttp.ClientError, asyncio.TimeoutError, ValueError, KeyError, IndexError):
            pass

    @staticmethod
    def machine():
        def read(path):
            try:
                with open(path) as f:
                    return f.read().strip()
            except OSError:
                return ""
        facts = []
        for b in glob.glob("/sys/class/power_supply/BAT*"):
            facts.append(f"Battery {read(b + '/capacity')}% ({read(b + '/status').lower()})")
        disk = shutil.disk_usage(HOME)
        facts.append(f"disk {disk.free // 10**9} GB free of {disk.total // 10**9}")
        mem = dict(re.findall(r"(\w+):\s+(\d+)", read("/proc/meminfo")))
        facts.append(f"memory {int(mem['MemAvailable']) / 2**20:.1f} GB free of {int(mem['MemTotal']) / 2**20:.0f}")
        up = [os.path.basename(os.path.dirname(p)) for p in glob.glob("/sys/class/net/[ew]*/operstate") if read(p) == "up"]
        facts.append("online via " + ", ".join(up) if up else "offline")
        return ", ".join(facts)

    # ---- pictures
    async def grab(self, *args, scale=None):
        code, data = await self.run("grim", *(["-s", str(scale)] if scale else []), "-t", "ppm", *args, "-")
        if code:
            raise RuntimeError("The screen could not be read.")
        return Image.open(io.BytesIO(data))

    def pack(self, image, quality=72):
        box = io.BytesIO()
        image.convert("RGB").save(box, "JPEG", quality=quality)
        return {"type": "image", "data": base64.b64encode(box.getvalue()).decode(), "mimeType": "image/jpeg"}

    async def whole(self):
        return await self.grab("-o", (await self.monitor())["name"])

    async def full(self):
        image = await self.whole()
        return image.resize((WIDE, round(WIDE * self.screen_size[1] / self.screen_size[0])), Image.BILINEAR)

    async def thumb(self):
        m = await self.monitor()
        image = (await self.grab("-o", m["name"], scale=0.15)).convert("L")
        for feet in self.feet | {TOP}:             # Clawd and his bubble move there; that is no reaction
            image.paste(0, (0, max(0, round((feet - 58) * 0.15)), image.size[0], round((feet + 2) * 0.15)))
        return image

    def stand(self, win, x=None):
        """Clawd walks to this window and stands on its upper edge, above x."""
        if win and win.get("at") and win.get("mapped", True) and not win.get("fullscreen"):
            (left, top), (wide, _) = win["at"], win["size"]
            bar = 0 if any(t.startswith("inline") for t in win.get("tags") or []) else BAR    # windows.lua tags those without one
            left, top = left - self.origin[0], max(TOP, top - self.origin[1] - bar)
            self.feet = {top}
            self.at(round(min(left + wide - 40, max(left + 40, left + wide / 2 if x is None else x))), top)

    @staticmethod
    def differs(a, b, share=0.004):
        if a.size != b.size:
            return True
        h = ImageChops.difference(a, b).histogram()
        return sum(h[14:]) / (a.size[0] * a.size[1]) > share

    async def settle(self, before=None, limit=1.6):
        """Wait until the screen has reacted and stopped moving."""
        end, last = time.monotonic() + limit, None
        await asyncio.sleep(0.12)
        while time.monotonic() < end:
            now = await self.thumb()
            if last and not self.differs(last, now) and (not before or self.differs(before, now) or time.monotonic() > end - limit / 2):
                return
            last = now
            await asyncio.sleep(0.08)

    def place(self, x, y):
        """A position in the picture -> on the screen."""
        w, h = self.screen_size
        if self.grid:
            px, py = x / self.grid * w, y / self.grid * h
        else:
            px, py = x * w / WIDE, y * w / WIDE
        return round(min(w - 1, max(0, px))), round(min(h - 1, max(0, py)))

    # ---- mouse
    async def move_hand(self, line):
        if not await self.try_hand(line):
            raise RuntimeError("The mouse could not be moved.")

    async def try_hand(self, line):
        async with self.lock:
            if not self.hand or self.hand.returncode is not None:
                try:
                    self.hand = await asyncio.create_subprocess_exec(HAND, stdin=-1, stdout=-1)
                except OSError:
                    raise RuntimeError("the part that moves the mouse is missing. Run the installer again")
            self.hand.stdin.write(line.encode() + b"\n")
            return (await self.hand.stdout.readline()).strip() == b"ok"

    async def check(self):
        if self.stopped:
            raise asyncio.CancelledError
        if self.left_at and time.monotonic() - self.left_when < 25:
            now = await self.cursor()
            if now and max(abs(now[0] - self.left_at[0]), abs(now[1] - self.left_at[1])) > 4:
                self.left_at = None
                raise TookOver

    async def go(self, x, y):
        await self.check()
        w, h = self.screen_size
        target, start = self.place(x, y), await self.cursor()
        steps = 1
        if start and self.settings["pointer"] == "watch":
            steps = 22
            start = (start[0] - self.origin[0], start[1] - self.origin[1])
        for i in range(1, steps + 1):
            k = i / steps
            k = k * k * (3 - 2 * k)
            px, py = (target if i == steps else (round(start[0] + (target[0] - start[0]) * k), round(start[1] + (target[1] - start[1]) * k)))
            await self.move_hand(f"move {px} {py} {w} {h}")
            if steps > 1:
                await asyncio.sleep(0.018)
        self.left_at, self.left_when = (target[0] + self.origin[0], target[1] + self.origin[1]), time.monotonic()
        await asyncio.sleep(0.03)

    async def press(self, keys):
        mods = {"ctrl": "ctrl", "control": "ctrl", "shift": "shift", "alt": "alt", "super": "super", "meta": "super", "win": "super", "cmd": "super"}
        names = {"enter": "Return", "return": "Return", "esc": "Escape", "escape": "Escape", "tab": "Tab", "space": "space", "backspace": "BackSpace",
                 "delete": "Delete", "del": "Delete", "up": "Up", "down": "Down", "left": "Left", "right": "Right", "home": "Home", "end": "End",
                 "pageup": "Prior", "page_up": "Prior", "pagedown": "Next", "page_down": "Next", "plus": "plus", "minus": "minus"}
        for combo in keys.split():
            *held, key = [k for k in combo.split("+") if k] or ["plus"]
            held = [mods.get(k.lower(), k.lower()) for k in held]
            # the window manager's own shortcuts do not hear virtual keys, so workspaces go directly
            if held == ["super"] and key.isdigit():
                await self.go_workspace(int(key))
                continue
            if not await self.try_hand(" ".join(["key", *held, names.get(key.lower(), key)])):
                raise RuntimeError(f"The key {combo} is not known.")

    async def step(self, s):
        do = s["do"]
        if do in ("click", "double_click", "right_click", "move", "drag", "scroll") and "x" in s and "y" in s:
            await self.go(s["x"], s["y"])
        else:
            await self.check()
        button = "right" if do == "right_click" else "left"
        if do in ("click", "double_click", "right_click"):
            for _ in range(2 if do == "double_click" else 1):
                await self.move_hand("down " + button)
                await asyncio.sleep(0.03)
                await self.move_hand("up " + button)
                await asyncio.sleep(0.05)
        elif do == "drag":
            await self.move_hand("down left")
            try:
                await asyncio.sleep(0.06)
                (x, y), (tx, ty) = (s["x"], s["y"]), (s["to_x"], s["to_y"])
                for i in range(1, 16):
                    await self.go(x + (tx - x) * i / 15, y + (ty - y) * i / 15)
                await asyncio.sleep(0.06)
            finally:
                await self.move_hand("up left")
        elif do == "scroll":
            amount = max(-30, min(30, round(s.get("amount") or 5)))
            for _ in range(abs(amount)):
                await self.move_hand(f"scroll 0 {1 if amount > 0 else -1}")
                await asyncio.sleep(0.012)
        elif do == "type":
            for i, part in enumerate(s.get("text", "").split("\n")):
                if i:
                    await self.try_hand("key Return")
                # letters that are not on a US keyboard go through wtype, which can type anything
                if part and not await self.try_hand("text " + part) and (await self.run(WTYPE, "--", part, limit=60))[0]:
                    raise RuntimeError("The text could not be typed.")
        elif do == "press":
            await self.press(s.get("keys") or s.get("text", ""))
        elif do == "wait":
            await asyncio.sleep(max(0, min(5, s.get("amount") or 0.5)))
        await asyncio.sleep(0.04)

    async def allowed(self, title, details, yes, always=False, marker=None):
        if self.settings["asks"] == "never" and not always:
            return True
        picture = None
        if marker:
            (await self.whole()).convert("RGB").save(SHOT, "JPEG", quality=85)
            os.chmod(SHOT, 0o600)
            x, y = self.place(*marker)
            picture = {"picture": f"{pathlib.Path(SHOT).as_uri()}?{time.time()}", "marker": {"x": x, "y": y, "w": 0, "h": 0}}
        self.left_at = None                       # answering moves the mouse; that is not taking over
        ok = await self.ask({"title": title, "details": details, "yes": yes, "no": "Don’t", **(picture or {})})
        if picture and os.path.exists(SHOT):
            os.unlink(SHOT)
        self.left_at = None
        return ok

    # ---- the tools
    async def call(self, name, args):
        """Returns a list of text and image parts."""
        self.note(name, args)
        self.failed, self.feet = False, set()
        try:
            result = self.can_not(name) or await getattr(self, "do_" + name)(**args)
            if name in ("open", "window", "screen") and args.get("action") != "close" and not self.can_not("window"):
                await self.monitor()
                self.stand(await self.find(args["window"]) if args.get("window") else await self.hypr("activewindow"))
        except TookOver:
            raise
        except (RuntimeError, KeyError, TypeError, AttributeError) as e:
            result = f"That did not work: {e or type(e).__name__}"
        if isinstance(result, str) and re.match(r"That did not work|There is no|No such|Nothing is playing|The person said no", result):
            self.failed = True
        return result if isinstance(result, list) else [{"type": "text", "text": result}]

    def find_apps(self):
        if self.apps is None:
            self.apps = {}
            for folder in ("/usr/share/applications", "/var/lib/flatpak/exports/share/applications", f"{HOME}/.local/share/flatpak/exports/share/applications",
                           f"{HOME}/.local/share/applications"):
                for path in glob.glob(folder + "/**/*.desktop", recursive=True):
                    c = configparser.ConfigParser(interpolation=None, strict=False)
                    try:
                        c.read(path, encoding="utf-8")
                        d = c["Desktop Entry"]
                    except (configparser.Error, KeyError, UnicodeDecodeError):
                        continue
                    if d.get("NoDisplay") != "true" and d.get("Hidden") != "true" and d.get("Type") == "Application" and d.get("Name"):
                        self.apps[d["Name"].lower()] = (d["Name"], os.path.basename(path), (d.get("GenericName", "") + " " + d.get("Keywords", "")).lower())
        return self.apps

    def browsers(self):
        """The person's own choice first."""
        try:
            own = subprocess.run(["xdg-settings", "get", "default-web-browser"], capture_output=True, text=True, timeout=3).stdout.strip()
        except (OSError, subprocess.TimeoutExpired):
            own = ""
        return *(n for n, a in self.find_apps().items() if own and a[1] == own), "firefox", "google chrome", "chromium", "brave", "safari", "microsoft edge"

    def match_app(self, what, exact=False):
        apps, want = self.find_apps(), re.sub(r"^(the|my)\s+|\s+(app|application|browser)$", "", what.lower().strip())
        if want in ("browser", "web browser", "the browser") or what.lower().strip() in ("browser", "the browser", "my browser"):
            want = "browser"
        names = {"browser": self.browsers(), "terminal": ("kitty", "ghostty", "alacritty", "wezterm", "konsole", "ptyxis", "console", "windows terminal", "iterm", "windows powershell"),
                 "files": ("finder", "file explorer", "dolphin", "nautilus", "thunar"), "vscode": ("visual studio code",), "vs code": ("visual studio code",)}
        names["file manager"] = names["file explorer"] = names["files"]
        for n in (want, *names.get(want, ())):
            if n and n in apps:
                return apps[n]
        if exact:
            return None
        for test in (lambda n, a: n.startswith(want), lambda n, a: re.search(r"\b" + re.escape(want), n), lambda n, a: re.search(r"\b" + re.escape(want), a[2])):
            hits = sorted((n for n, a in apps.items() if test(n, a)), key=len)
            if hits:
                return apps[hits[0]]

    async def do_open(self, what):
        what = what.strip()
        path = os.path.expanduser(what)
        if re.match(r"https?://", what) or re.fullmatch(r"[\w-]+(\.[\w-]+)+(/\S*)?", what) and not os.path.exists(path):
            url = what if "://" in what else "https://" + what
            await self.run("xdg-open", url, limit=8)
        elif os.path.isabs(path) and os.path.exists(path):
            await self.run("xdg-open", path, limit=8)
        else:
            app = self.match_app(what)
            if not app:
                close = [a[0] for a in self.find_apps().values() if any(w in a[0].lower() for w in what.lower().split())][:8]
                return f"There is no app called {what}." + (f" Similar: {', '.join(close)}." if close else "")
            await self.run("systemd-run", "--user", "--quiet", "--collect", "--slice=app.slice", "gtk-launch", app[1], limit=8)
            what = app[0]
        return f"Opening {what}. It may take a moment to appear."

    async def do_window(self, action, which="", workspace=None):
        if action == "goto":
            return await self.go_workspace(int(workspace))
        c = await self.find(which)
        if not c:
            return "No such window is open."
        win = f'"address:{c["address"]}"'
        if where(c) in ("minimized", "hidden") and action not in ("close", "move"):
            m = await self.monitor()                 # bring it back to where the person is
            await self.lua(f"hl.dispatch(hl.dsp.window.move({{ workspace = {m['activeWorkspace']['id']}, window = {win} }}))")
        if action == "focus":
            r = await self.lua(f"hl.dispatch(hl.dsp.focus({{ window = {win} }}))")
        elif action == "close":
            r = await self.lua(f"hl.dispatch(hl.dsp.window.close({{ window = {win} }}))")
        elif action == "move":
            r = await self.lua(f"hl.dispatch(hl.dsp.window.move({{ workspace = {int(workspace)}, window = {win}, follow = false }}))")
        else:
            what = {"fullscreen": "fullscreen()", "float": "float({ action = \"toggle\" })", "center": "center()"}[action]
            await self.lua(f"hl.dispatch(hl.dsp.focus({{ window = {win} }}))")
            r = await self.lua(f"hl.dispatch(hl.dsp.window.{what})")
        return f"Done: {action} {c['class']}." if r == "ok" else f"That did not work: {r}"

    async def do_media(self, action, value=""):
        value = str(value or "").strip()
        num = re.sub(r"[^\d]", "", value)
        change = "+" if value.startswith("+") else "-" if value.startswith("-") else ""
        if action in ("volume", "brightness") and num:
            if action == "volume":
                await self.run("wpctl", "set-mute", "@DEFAULT_AUDIO_SINK@", "0")
                await self.run("wpctl", "set-volume", "-l", "1", "@DEFAULT_AUDIO_SINK@", f"{num}%{change}")
            else:
                await self.run("brightnessctl", "set", f"{change if change == '+' else ''}{num}%{'-' if change == '-' else ''}")
        elif action in ("mute", "unmute"):
            await self.run("wpctl", "set-mute", "@DEFAULT_AUDIO_SINK@", "1" if action == "mute" else "0")
        elif action == "seek":
            await self.run("playerctl", "position", f"{num}{change}")
        elif action in ("play", "pause", "toggle", "next", "previous"):
            code, _ = await self.run("playerctl", "play-pause" if action == "toggle" else action)
            if code:
                return "Nothing is playing and no player is open."
            await asyncio.sleep(0.25)
        _, volume = await self.run("wpctl", "get-volume", "@DEFAULT_AUDIO_SINK@")
        code, song = await self.run("playerctl", "metadata", "--format", "{{status}}: {{title}} by {{artist}}")
        return f"{volume.decode().strip()}. " + (song.decode().strip() if code == 0 else "No player.")

    async def do_screen(self, window="", zoom=None):
        if window:
            c = await self.find(window)
            if not c:
                return "No such window is open."
            image = await self.grab("-T", c["stableId"])
            image.thumbnail((WIDE, WIDE))
            return [{"type": "text", "text": f"{c['class']}: {c['title']} ({where(c)}). To click in it, focus it and look at the full screen."}, self.pack(image)]
        if zoom and len(zoom) == 4:
            image = await self.whole()
            k = image.size[0] / self.screen_size[0]
            x, y = self.place(zoom[0], zoom[1])
            x2, y2 = self.place(zoom[0] + max(20, zoom[2]), zoom[1] + max(20, zoom[3]))
            image = image.crop(tuple(round(v * k) for v in (x, y, max(x + 10, x2), max(y + 10, y2))))
            k = min(2, WIDE / image.size[0])
            return [self.pack(image.resize((round(image.size[0] * k), round(image.size[1] * k)), Image.LANCZOS), 82)]
        return [self.pack(await self.full())]

    async def do_act(self, steps, doing="", risk="none"):
        if isinstance(steps, str):
            steps = json.loads(steps)
        await self.monitor()
        await self.check()
        if risk == "none" and re.search(r"\b(send|delete|buy|pay|purchase|order now|checkout|publish|post|submit|erase|uninstall|transfer)\b", doing, re.I):
            risk = "change"
        active = await self.hypr("activewindow")
        self.stand(active, next((self.place(s["x"], s["y"])[0] for s in steps if "x" in s and "y" in s), None))
        words = "".join(x.get("text", "") for x in steps if x.get("do") == "type")
        if risk == "none" and words and re.search(r"kitty|term|konsole|alacritty|foot|ghostty|warp|console|ptyxis|tilix|powershell|pwsh|^cmd$", active.get("class", ""), re.I) and not self.reads(words.strip()):
            risk, doing = "change", doing or "Type this in the terminal?"
        if risk != "none":
            typed = " ".join(s.get("text", "") for s in steps if s.get("do") == "type")
            spot = next(((s["x"], s["y"]) for s in reversed(steps) if "x" in s and "y" in s), None)
            yes = {"send": "Send", "delete": "Delete", "buy": "Buy"}.get(risk, "Do it")
            if not await self.allowed(doing or "Go ahead?", typed, yes, marker=spot):
                return "The person said no. Do not try it another way; stop."
        before = await self.thumb()
        for s in steps[:25]:
            await self.step(s)
        await self.settle(before)
        self.left_when = time.monotonic()
        self.failed = not self.differs(before, await self.thumb(), 0.0005)
        return [self.pack(await self.full())]

    async def do_draw(self, items, wait=False, seconds=12):
        await self.monitor()
        if isinstance(items, str):
            items = json.loads(items)
        marks = []
        for i in items[:20]:
            x, y = self.place(i["x"], i["y"])
            x2, y2 = self.place(i["x"] + (i.get("w") or 0), i["y"] + (i.get("h") or 0))
            marks.append({"kind": i["kind"], "x": x, "y": y, "w": max(0, x2 - x), "h": max(0, y2 - y), "label": i.get("label", ""),
                          "color": i.get("color", ""), "background": i.get("background", "")})
        before = await self.thumb()
        self.draw_marks(marks, 90 if wait else max(2, min(120, seconds or 12)))
        if not wait or not marks:
            return "Drawn." if marks else "Cleared."
        await asyncio.sleep(0.6)
        before, end, near = await self.thumb(), time.monotonic() + 75, False
        while time.monotonic() < end and not self.stopped:
            at = await self.cursor()
            near = near or bool(at and any(abs(at[0] - self.origin[0] - m["x"]) < m["w"] / 2 + 40 and abs(at[1] - self.origin[1] - m["y"]) < m["h"] / 2 + 40 for m in marks))
            if near and self.differs(before, await self.thumb(), 0.02):
                break
            await asyncio.sleep(0.3)
        else:
            self.draw_marks([], 0)
            return "The person has not used it yet. Ask whether they need help."
        self.draw_marks([], 0)
        await self.settle()
        return [{"type": "text", "text": "They used it. The screen now:"}, self.pack(await self.full())]

    async def do_wait_for_change(self, seconds=20):
        before, end = await self.thumb(), time.monotonic() + max(1, min(120, seconds or 20))
        while time.monotonic() < end:
            await asyncio.sleep(0.4)
            if self.differs(before, await self.thumb(), 0.02):
                await self.settle()
                break
        return [self.pack(await self.full())]

    async def do_command(self, command, why=""):
        ruin = bool(RUIN.search(command))
        if not self.reads(command) and not await self.allowed(why or "Run this command?", command, "Run", always=ruin):
            return "The person said no. Do not try it another way; stop."
        code, text = await self.run(*self.shell(command), limit=60)
        text = text.decode(errors="replace").strip()
        if len(text) > 6000:
            text = text[:4500] + "\n…\n" + text[-1200:]
        return (text or "(no output)") + (f"\n(exit {code})" if code else "")

    async def do_timer(self, minutes, text):
        self.remind(max(1, round(float(minutes) * 60)), text)
        return f"Timer set: {text}, in {float(minutes):g} minutes."

    def close(self):
        if self.hand and self.hand.returncode is None:
            self.hand.kill()
        if os.path.exists(SHOT):
            os.unlink(SHOT)
