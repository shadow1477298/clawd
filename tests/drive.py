"""Uses Clawd with real key presses and takes pictures. For test computers only: it takes over the keyboard.
    python tests/drive.py PYTHON APP FOLDER [question...]"""
import os, re, subprocess, sys, time

python, app, folder, *questions = sys.argv[1:]
python = os.path.abspath(python)
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "clawd"))
import desk
from paths import LOG
from PIL import ImageChops

if desk.MAC:                                       # the app learns this from Qt
    import Quartz
    b = Quartz.CGDisplayBounds(Quartz.CGMainDisplayID())
    d0 = desk.this()
    d0.width, d0.height = int(b.size.width), int(b.size.height)
os.makedirs(folder, exist_ok=True)
d, n = desk.this(), 0
clawd = lambda *what: subprocess.run([python, app, *what], timeout=60)


def picture(name):
    global n
    n += 1
    p = d.grab()
    p.save(os.path.join(folder, f"{n}-{name}.png"))
    print("picture", name, p.size, flush=True)
    return p


def bubble(p):
    """How much of his speech bubble's paper is in a picture."""
    near = [c.point(lambda v, k=k: 255 * (abs(v - k) < 14)) for c, k in zip(p.convert("RGB").split(), (246, 236, 228))]
    return ImageChops.darker(ImageChops.darker(near[0], near[1]), near[2]).histogram()[255]


def turns():
    try:
        with open(LOG, encoding="utf-8", errors="replace") as f:
            return re.findall(r"^(?:local|fast|smart) [\d.]+s \w+", f.read(), re.M)
    except OSError:
        return []


before = picture("before")
running = subprocess.Popen([python, "-X", "faulthandler", app, "--start"])
time.sleep(12)
there = picture("there")
bad = [] if ImageChops.difference(before, there).getbbox() else ["he is not on the screen"]
for i, q in enumerate(questions or ["what time is it"]):
    clawd()
    time.sleep(2.5)
    opened = picture(f"open{i}")
    d.act("text " + q)
    time.sleep(1)
    typed = picture(f"typed{i}")
    if not ImageChops.difference(opened, typed).getbbox():
        bad.append("typing did not reach him")
    asked = len(turns())
    d.act("key Return")
    end = time.time() + (400 if questions else 0)
    while time.time() < end and len(turns()) == asked:     # a brain on a small processor takes its time
        time.sleep(1)
    if questions:
        print(turns()[asked:] or "no answer", flush=True)
        if not (turns()[asked:] or [""])[0].endswith("ok"):
            bad.append("no answer")
    for k in range(2):
        time.sleep(3)
        picture(f"answer{i}{k}")
    d.act("key Escape")
    time.sleep(1.5)
    if bubble(d.grab()) > bubble(before) + 3000:           # his answer never takes the keyboard, so Escape may go elsewhere
        clawd()                                            # calling him again closes it
        time.sleep(1.5)
clawd("--quit")
try:
    code = running.wait(20)
    print("ended with", code)
    if code:
        bad.append("he crashes when he quits")
except subprocess.TimeoutExpired:
    running.kill()
    bad.append("he does not quit")
print("FAILED: " + ", ".join(bad) if bad else "He can be used.")
sys.exit(bool(bad))
