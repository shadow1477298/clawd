"""Many threads ask for the windows in the same moment, right after the start. On a Mac this once ended his engine.
    python tests/test_threads.py        (does nothing on other systems)"""
import os, subprocess, sys
from concurrent.futures import ThreadPoolExecutor

CLAWD = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "clawd")
ONE = """
import sys, threading
sys.path.insert(0, sys.argv[1])
import desk
if sys.argv[2] == "unprepared":
    desk.Mac.__init__ = lambda self: desk.Desk.__init__(self)
d, gate, bad = desk.this(), threading.Barrier(8), []
def ask():
    gate.wait()
    try: d.windows(), d.active()
    except Exception as e: bad.append(repr(e))
all_ = [threading.Thread(target=ask) for _ in range(8)]
[t.start() for t in all_]; [t.join() for t in all_]
print(*bad[:1]); sys.exit(bool(bad))
"""


def broken(how, times=20):
    def once(_):
        p = subprocess.run([sys.executable, "-X", "faulthandler", "-c", ONE, CLAWD, how], capture_output=True, text=True, timeout=90)
        return p.returncode and f"{p.returncode} {(p.stdout + p.stderr).strip()[:300]}"
    with ThreadPoolExecutor(3) as pool:
        return [r for r in pool.map(once, range(times)) if r]


if sys.platform == "darwin":
    without, now = broken("unprepared"), broken("as he is")
    print(f"unprepared: {len(without)} of 20 broke", *without[:2], sep="\n")
    print(f"as he is: {len(now)} of 20 broke", *now[:2], sep="\n")
    sys.exit(bool(now))
print("threads: only for macOS")
