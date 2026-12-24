"""The microphone is no longer wanted while it is still opening (someone starts to type). It must be closed again. On a Mac, not doing so ended him.
    python tests/test_sound.py          (uses the real microphone only on GitHub's Macs)"""
import asyncio, os, subprocess, sys, time
from concurrent.futures import ThreadPoolExecutor

CLAWD = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "clawd")
sys.path.insert(0, CLAWD)
import sound

ONE = """
import asyncio, gc, sys
sys.path.insert(0, sys.argv[1])
import sound
async def main():
    loop = asyncio.get_running_loop()
    async def works():
        mic = await sound.opened(sound.Microphone, loop)
        await asyncio.wait_for(mic.stdout.readexactly(1024), 20)
        mic.kill()
    await works()
    print("heard", flush=True)
    late = 0
    for pause in (0, .01, .03, .06, .1, .2):
        for what in ((sound.Microphone, loop), (sound.Speaker, 24000)):
            task = asyncio.create_task(sound.opened(*what))
            await asyncio.sleep(pause)
            task.cancel()
            got, = await asyncio.gather(task, return_exceptions=True)
            if isinstance(got, sound.Stream):       # it was open before the change of mind: whoever has it closes it
                got.kill()
            else:
                assert isinstance(got, asyncio.CancelledError), got
                late += 1
            del task, got
            for _ in range(3):
                gc.collect()
                junk = [bytes(200 + i) for i in range(20000)]
                await asyncio.sleep(.1)
    speaker = await sound.opened(sound.Speaker, 24000)
    speaker.write(bytes(24000)); speaker.close()
    await asyncio.wait_for(speaker.wait(), 20)
    await works()
    await loop.run_in_executor(sound.line, int)     # everything before this is done
    assert not sound.running, "something stayed open"
    print("all closed,", late, "of 12 while opening", flush=True)
asyncio.run(main())
"""


async def closed_again():
    class Slow:
        killed = False
        def __init__(self): time.sleep(.2); made.append(self)
        def shut(self): self.killed = True
    made = []
    kept = await sound.opened(Slow)
    task = asyncio.create_task(sound.opened(Slow))
    await asyncio.sleep(.05)
    task.cancel()
    await asyncio.gather(task, return_exceptions=True)
    await asyncio.sleep(.4)
    assert made[0] is kept and not kept.killed, "the one in use must stay open"
    assert len(made) == 2 and made[1].killed, "the one nobody wants must be closed"


def real(_):
    p = subprocess.run([sys.executable, "-X", "faulthandler", "-c", ONE, CLAWD], capture_output=True, text=True, timeout=100)
    return p.returncode, "all closed" in p.stdout, " ".join(p.stdout.split()), p.stderr.strip()[:4000]


asyncio.run(closed_again())
print("sound: ok")
if sys.platform == "darwin" and os.environ.get("CI"):
    with ThreadPoolExecutor(2) as pool:
        rows = list(pool.map(real, range(12)))
    for code, _, said, error in rows:
        print(code, said, error)
    sys.exit(any(code or not fine for code, fine, *_ in rows))
