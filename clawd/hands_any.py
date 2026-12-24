"""Hands for Windows, macOS and Linux with X11. What the AI may do and when it has to ask is the same as in hands.py."""
import asyncio, os, re

from PIL import Image

import desk
import hands as base
from hands import SECRET, TOP, TookOver          # noqa: F401  (brain.py looks for TookOver here)
from paths import LINUX, MAC, WINDOWS

STARTS = re.compile(r"\.(exe|com|bat|cmd|ps1|vbs|vbe|js|jse|wsf|hta|msi|scr|lnk|reg|jar|app|command|tool|pkg|terminal|workflow|desktop|appimage|sh|py)/?$", re.I)
PS_READ = set("""get-childitem gci dir ls get-content gc cat type select-string sls select-object select sort-object sort measure-object measure
    format-table ft format-list fl get-process gps ps get-date get-location pwd gl get-item gi test-path resolve-path get-volume get-psdrive get-computerinfo
    get-netipaddress get-netadapter get-service gsv get-hotfix get-timezone get-uptime whoami hostname systeminfo tasklist out-string""".split())
PS_RUIN = re.compile(r"\b(remove-item|ri|rm|del|erase|rd|rmdir)\b.*(\s-r|\*|\s/s)|format-volume|clear-disk|initialize-disk|remove-partition|\bdiskpart\b|\bformat\s+\w:|\bcipher\b", re.I | re.S)


def ps_only_reads(command):
    """PowerShell can start things in many ways, so only plain words, paths and pipes pass; the rest asks."""
    if SECRET.search(command) or not re.fullmatch(r"[\w ~\-./\\:*?,\"'|%+]+", command, re.A) or re.search(r"\\\\|//|\s-(comp|cim)", command, re.I):
        return False
    return all(part.split() and part.split()[0].lower() in PS_READ for part in command.split("|"))


if WINDOWS:                                      # these ask even when asking is switched off
    base.RUIN = PS_RUIN


class Hands(base.Hands):
    def __init__(self, *args):
        super().__init__(*args)
        self.desk = desk.this()

    if WINDOWS:
        reads = staticmethod(ps_only_reads)

    def shell(self, command):
        return self.desk.shell(command)

    def can_not(self, name):
        """Why this tool is out of reach here, or ""."""
        d, able = self.desk, {"screen": "can_see", "wait_for_change": "can_see", "act": "can_touch", "draw": "can_see", "window": "can_arrange"}.get(name)
        if not able:
            return ""
        if not getattr(d, able):
            return "That did not work: this desktop does not let any program do that. Answering, opening apps, sound, commands and timers work."
        missing = d.allowed()
        return f"That did not work: macOS has to allow it first. Tell the person to switch on Clawd under System Settings > Privacy & Security > {missing}, then restart Clawd." if missing else ""

    # ---- windows, told the way hands.py expects them
    @staticmethod
    def told(w):
        return w and {"address": w["id"], "class": w["app"], "title": w["title"], "at": (w["x"], w["y"]), "size": (w["w"], w["h"]), "mapped": True, "fullscreen": w["fullscreen"],
                      "workspace": {"name": "minimized"} if w["minimized"] else {"id": w["space"]}, "tags": ["inline"], "own": w}

    async def hypr(self, what):
        if what == "clients":
            return [{**self.told(w), "focusHistoryID": i} for i, w in enumerate(await asyncio.to_thread(self.desk.windows))]
        return self.told(await asyncio.to_thread(self.desk.active)) or {}

    async def monitor(self):
        d = self.desk
        self.screen_size, self.origin = (round(d.width / d.scale), round(d.height / d.scale)), (0, 0)
        return {"name": ""}

    async def cursor(self):
        return self.desk.cursor()

    async def context(self):
        import time
        d = self.desk
        rows, active, song, volume, facts = await asyncio.gather(
            self.hypr("clients"), self.hypr("activewindow"), *(asyncio.to_thread(f) for f in (d.playing, d.volume, d.facts)))
        lines = [f"- {c['class']}: {c['title'][:70]} ({base.where(c) if LINUX else 'minimized' if c['own']['minimized'] else 'open'}"
                 f"{', focused' if c['address'] == active.get('address') else ''})" for c in rows[:14]]
        return "\n".join([time.strftime("%A %d %B %Y, %H:%M"), "Windows:", *(lines or ["none" if d.can_arrange else "this desktop does not tell"]),
                          "Music: " + (song or ("nothing" if LINUX else "unknown")), self.loudness(volume), ", ".join(facts), *([self.weather] if self.weather else [])])

    @staticmethod
    def loudness(v):
        return f"Volume: {v[0]}%{' (muted)' if v[1] else ''}" if v else "Volume: unknown"

    # ---- pictures
    async def whole(self):
        await self.monitor()
        try:
            return await asyncio.to_thread(self.desk.grab)
        except Exception as e:                   # each system has its own errors for this
            raise RuntimeError(f"The screen could not be read ({type(e).__name__}).")

    async def thumb(self):
        w, h = self.screen_size
        image = (await self.whole()).convert("L").resize((round(w * 0.15), round(h * 0.15)), Image.BILINEAR)
        for feet in self.feet | {TOP}:             # Clawd and his bubble move there; that is no reaction
            image.paste(0, (0, max(0, round((feet - 58) * 0.15)), image.size[0], max(0, round((feet + 2) * 0.15))))
        return image

    async def do_screen(self, window="", zoom=None):
        if not window:
            return await super().do_screen(zoom=zoom)
        c = await self.find(window)
        if not c:
            return "No such window is open."
        (x, y), (w, h) = c["at"], c["size"]
        wide, high = (await self.monitor()) and self.screen_size
        left, top, right, bottom = max(0, x), max(0, y), min(wide, x + w), min(high, y + h)
        if c["own"]["minimized"] or not c["own"].get("here", True) or right - left < 10 or bottom - top < 10:
            return "That did not work: it is minimized or on another workspace or screen. Focus it first, then look."
        image = await self.whole()
        k = image.size[0] / wide
        image = image.crop(tuple(round(v * k) for v in (left, top, right, bottom)))
        image.thumbnail((base.WIDE, base.WIDE))
        return [{"type": "text", "text": f"{c['class']}: {c['title']}. Other windows may cover parts of it. To click in it, focus it and look at the full screen."}, self.pack(image)]

    # ---- mouse and keys
    async def try_hand(self, line):
        async with self.lock:
            return await asyncio.to_thread(self.desk.act, line)

    async def go_workspace(self, n):
        if await asyncio.to_thread(self.desk.goto, n):
            return "ok"
        if LINUX:
            return "That did not work: this desktop has no numbered workspaces."
        return "ok" if await self.try_hand(f"key {'super' if WINDOWS else 'ctrl'} {n}") else "That did not work."

    # ---- the tools
    def find_apps(self):
        if self.apps is None:
            self.apps = self.desk.find_apps()
        return self.apps

    def browsers(self):
        return super().browsers() if LINUX else ("safari", "google chrome", "firefox") if MAC else ("microsoft edge", "google chrome", "firefox")

    async def do_open(self, what):
        what = what.strip()
        path = os.path.expanduser(what)
        if re.match(r"https?://", what) or re.fullmatch(r"[\w-]+(\.[\w-]+)+(/\S*)?", what) and not os.path.exists(path) and not self.match_app(what, True):
            await asyncio.to_thread(self.desk.open, what if "://" in what else "https://" + what)
        elif os.path.isabs(path):
            if path.startswith(("\\\\", "//")) or STARTS.search(path):       # opening a program file runs it
                if not await self.allowed("Open this program?", path, "Open"):
                    return "The person said no. Do not try it another way; stop."
            if not os.path.exists(path):
                return f"There is no {path}."
            await asyncio.to_thread(self.desk.open, path)
        else:
            app = await asyncio.to_thread(self.match_app, what)
            if not app:
                close = [a[0] for a in self.find_apps().values() if any(w in a[0].lower() for w in what.lower().split())][:8]
                return f"There is no app called {what}." + (f" Similar: {', '.join(close)}." if close else "")
            await asyncio.to_thread(self.desk.launch, app)
            what = app[0]
        return f"Opening {what}. It may take a moment to appear."

    async def do_window(self, action, which="", workspace=None):
        if action == "goto":
            return await self.go_workspace(int(workspace))
        c = await self.find(which)
        if not c:
            return "No such window is open."
        ok = await asyncio.to_thread(self.desk.control, action, c["own"], int(workspace) if workspace else None)
        return f"Done: {action} {c['class']}." if ok else f"That did not work: {action} is not possible with this window here."

    async def do_media(self, action, value=""):
        value, d = str(value or "").strip(), self.desk
        num = int(re.sub(r"[^\d]", "", value) or 0)
        change = "+" if value.startswith("+") else "-" if value.startswith("-") else ""
        ok, run = True, asyncio.to_thread
        if action == "volume" and value:
            now = await run(d.volume)
            want = num if not change else (now[0] if now else 50) + (num if change == "+" else -num)
            ok = await run(d.set_volume, max(0, min(100, want)))
            await run(d.set_volume, None, False)
        elif action == "brightness" and value:
            ok = await run(d.brightness, change, min(100, num))
        elif action in ("mute", "unmute"):
            ok = await run(d.set_volume, None, action == "mute")
        elif action == "seek":
            ok = LINUX and not (await self.run("playerctl", "position", f"{num}{change}"))[0]
        elif action in ("play", "pause", "toggle", "next", "previous"):
            if await run(d.media, action) is False:
                return "Nothing is playing and no player is open."
            await asyncio.sleep(0.25)
        if not ok:
            return f"That did not work: {action} cannot be changed that way on this computer."
        volume, song = await run(d.volume), await run(d.playing)
        return f"{self.loudness(volume)}. " + (song or ("No player." if LINUX else "Which song plays is not known here."))
