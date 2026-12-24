"""`clawd --selftest`: starts everything except microphone, voice and AI, and checks that the parts work together on this computer."""
import json, sys, tempfile, threading, time

from PySide6.QtCore import QTimer

from paths import LINUX


def run(app, host, problems):
    lines, results = [], {}

    def check(name, ok, detail=""):
        results[name] = bool(ok)
        print(("ok    " if ok else "FAILED"), name, str(detail)[:200], flush=True)

    def answer(text):
        m = json.loads(text)
        lines.append(m)
        if m.get("type") == "view" and "It’s" in str(m.get("reply")) and "engine answers" not in results:
            check("engine answers", True, m["reply"])
            threading.Thread(target=system, daemon=True).start()

    def met():
        check("engine connects", True)
        host.send(json.dumps({"type": "submit", "value": "what time is it"}))

    def system():
        d = host.desk
        def tried(name, work, good=lambda r: r is not None):
            try:
                r = work()
                check(name, good(r), r if not isinstance(r, dict) else f"{len(r)} found")
            except Exception as e:
                check(name, False, f"{type(e).__name__}: {e}")
        tried("facts", d.facts, bool)
        tried("apps", d.find_apps, None.__ne__ if "--ci" in sys.argv else bool)
        tried("windows", lambda: [(w["app"], w["title"]) for w in d.windows()])
        tried("sound", lambda: d.volume() or "no sound device")
        tried("music", d.playing)
        missing = d.allowed()
        print("still to allow:", missing or "nothing", flush=True)
        if d.can_see and not missing:
            tried("picture of the screen", lambda: d.grab().size)
            tried("pointer", d.cursor)
        if "--ci" in sys.argv and d.can_touch and not missing:      # nobody is using that computer
            tried("moves the pointer", lambda: d.act("move 300 320") and d.act("key shift") and (time.sleep(0.3), d.cursor())[1],
                  lambda r: r and abs(r[0] - 300) < 3 and abs(r[1] - 320) < 3)
        with tempfile.TemporaryDirectory() as t:
            import subprocess
            tried("command", lambda: subprocess.run(d.shell("echo hello"), capture_output=True, text=True, timeout=40).stdout.strip(), lambda r: r == "hello")
        results["done"] = True

    def finish():
        if not results.get("done") and time.monotonic() < end:
            return
        timer.stop()
        check("no problems in the windows", not problems, problems[:3])
        for part in ("engine connects", "engine answers", "done"):
            if part not in results:
                check(part, False, lines[-3:])
        bad = [n for n, ok in results.items() if not ok]
        print("FAILED: " + ", ".join(bad) if bad else "Everything works.", flush=True)
        app.exit(1 if bad else 0)

    end = time.monotonic() + 50
    host.received.connect(answer)
    host.met.connect(met)
    timer = QTimer(app, interval=300, timeout=finish)
    timer.start()
    host.startEngine()
