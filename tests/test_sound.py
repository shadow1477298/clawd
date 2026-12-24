"""The microphone is no longer wanted while it is still opening (someone starts to type). It must be closed again. On a Mac, not doing so ended him.
    python tests/test_sound.py          (uses the real microphone only on GitHub's Macs)"""
import asyncio, os, subprocess, sys, time
from concurrent.futures import ThreadPoolExecutor

CLAWD = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "clawd")
sys.path.insert(0, CLAWD)
import sound

ONE = """
import asyncio, gc, sys, time
sys.path.insert(0, sys.argv[1])
import sound, sounddevice as sd
async def main():
    how = asyncio.to_thread if sys.argv[2] == "old" else sound.opened
    mic = await how(sound.Microphone, asyncio.get_running_loop())      # it works at all
    await asyncio.wait_for(mic.stdout.readexactly(1024), 20)
    mic.kill()
    print("heard", flush=True)
    for pause in (0, .01, .03, .06, .1, .2):
        task = asyncio.create_task(how(sound.Microphone, asyncio.get_running_loop()))
        await asyncio.sleep(pause)
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        del task
        for _ in range(5):
            gc.collect()
            junk = [bytes(200 + i) for i in range(20000)]
            await asyncio.sleep(.1)
asyncio.run(main())
"""


async def closed_again():
    class Slow:
        killed = False
        def __init__(self): time.sleep(.2); made.append(self)
        def kill(self): self.killed = True
    made = []
    kept = await sound.opened(Slow)
    task = asyncio.create_task(sound.opened(Slow))
    await asyncio.sleep(.05)
    task.cancel()
    await asyncio.gather(task, return_exceptions=True)
    await asyncio.sleep(.4)
    assert made[0] is kept and not kept.killed, "the one in use must stay open"
    assert len(made) == 2 and made[1].killed, "the one nobody wants must be closed"


def real(how):
    def once(_):
        p = subprocess.run([sys.executable, "-X", "faulthandler", "-c", ONE, CLAWD, how], capture_output=True, text=True, timeout=100)
        return p.returncode, ("heard" in p.stdout), p.stderr.strip()[:400]
    with ThreadPoolExecutor(2) as pool:
        return list(pool.map(once, range(6)))


asyncio.run(closed_again())
print("sound: ok")
if sys.platform == "darwin" and os.environ.get("CI"):
    old, now = real("old"), real("new")
    for name, rows in (("before", old), ("now", now)):
        print(f"{name}: {sum(bool(r[0]) for r in rows)} of 6 broke, {sum(r[1] for r in rows)} heard something", *{r[2] for r in rows if r[0]}, sep="\n")
    sys.exit(any(r[0] for r in now))
