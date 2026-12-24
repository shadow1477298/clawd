"""Clawd's ears: microphone -> speech detection (Silero) -> words (Parakeet, ears_server.py). All on this laptop.

Sound is kept in memory only, and only while the microphone is on.
"""
import asyncio, collections, difflib, math, os, re, shutil, time

import aiohttp
import numpy as np

import sound
from paths import EARS_PORT, LINUX

PARAKEET = f"http://127.0.0.1:{EARS_PORT}/"
PULSE = LINUX and bool(shutil.which("parec") and shutil.which("pactl"))
RATE, FRAME = 16000, 512              # one frame = 32 ms
START, KEEP = 0.55, 0.35              # how sure Silero must be: speech began / still going on
# A cough or a closing door can turn into a word. So for less than a second of voice (30 frames), Silero must be this sure on
# average that it was a voice.
SHORT, VOICE = 30, 0.6
# what it writes when there was only noise
NOISE = {"", "you", "thank you", "thanks", "thanks for watching", "thank you for watching", "bye", "okay", "so", "the", "hmm", "uh", "um"}


def plain(text):
    return re.sub(r"[^\w' ]+", " ", text.lower()).split()


def is_echo(heard, spoken):
    """True when the microphone only picked up Clawd's own voice."""
    a, b = plain(heard), plain(spoken)
    if not a or not b:
        return False
    same = sum(m.size for m in difflib.SequenceMatcher(None, a, b, autojunk=False).get_matching_blocks())
    return same / len(a) >= 0.6


async def out(*cmd):
    p = await asyncio.create_subprocess_exec(*cmd, stdout=-1, stderr=asyncio.subprocess.DEVNULL)
    return (await p.communicate())[0].decode().strip()


class Ears:
    def __init__(self, on_level, on_partial, on_guess, on_final, spoken):
        self.on_level, self.on_partial, self.on_guess, self.on_final = on_level, on_partial, on_guess, on_final
        self.spoken = spoken          # () -> what Clawd is saying right now, or ""
        self.task, self.procs, self.echo_module = None, [], None
        self.http = None
        self.speaking = False         # somebody is talking right now
        self.last_heard = 0

    @property
    def on(self):
        return self.task is not None and not self.task.done()

    def start(self):
        if not self.on:
            self.last_heard = time.monotonic()
            self.task = asyncio.create_task(self.run())

    async def stop(self):
        task, self.task = self.task, None
        if task:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    async def microphone(self):
        """(source, module). Bluetooth headsets drop to phone quality while their microphone is on,
        so the laptop's own microphone is used with them."""
        if os.environ.get("CLAWD_MIC"):
            return os.environ["CLAWD_MIC"], None
        source, sink = await asyncio.gather(out("pactl", "get-default-source"), out("pactl", "get-default-sink"))
        if source.startswith("bluez") or source.endswith(".monitor") or not source:
            rows = [r.split("\t")[1] for r in (await out("pactl", "list", "short", "sources")).splitlines() if "\t" in r]
            source = next((r for r in rows if r.startswith("alsa_input")), source)
        if not source or sink.startswith("bluez"):
            return source, None       # headphones: nothing to cancel
        module = await out("pactl", "load-module", "module-echo-cancel", "aec_method=webrtc", "source_name=clawd_mic",
                           "sink_name=clawd_echo", f"source_master={source}", f"sink_master={sink}")
        return ("clawd_mic", module) if module.isdigit() else (source, None)

    @property
    def sink(self):
        """Where Clawd's voice must play so the microphone can ignore it."""
        return os.environ.get("CLAWD_SINK") or ("clawd_echo" if self.echo_module else None)

    async def run(self):
        quiet = asyncio.subprocess.DEVNULL
        mic = None
        try:
            source, self.echo_module = await self.microphone() if PULSE else (None, None)
            self.http = aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=20))
            vad = sound.Hearing()
            mic = await asyncio.to_thread(sound.Microphone, asyncio.get_running_loop()) if not PULSE else await asyncio.create_subprocess_exec(
                "parec", "--raw", "--format=s16le", f"--rate={RATE}", "--channels=1", "--latency-msec=30",
                "--client-name=Clawd", "--property=node.dont-move=true",      # never onto a headset's microphone that connects later
                *([f"--device={source}"] if source else []), stdout=-1, stderr=quiet)
            await self.listen(mic, vad)
        except (asyncio.IncompleteReadError, BrokenPipeError, ConnectionResetError, OSError, sound.Trouble) as e:
            print("the microphone stopped:", type(e).__name__, e, flush=True)
        finally:
            if mic and mic.returncode is None:
                mic.kill()
            if self.http:
                await self.http.close()
            module, self.echo_module = self.echo_module, None
            if module:
                await out("pactl", "unload-module", module)
            self.speaking = False

    async def listen(self, mic, vad):
        before = collections.deque(maxlen=12)        # the moment before speech is noticed
        said, sure_run, silent, voiced, tick = [], 0, 0, 0, 0
        voice = 0                                    # how sure Silero was, added up over the voiced frames
        partial, text, covered, asked_at = None, "", 0, 0
        while True:
            frame = await mic.stdout.readexactly(FRAME * 2)
            sure = vad(frame)
            tick += 1
            if tick % 2 == 0:
                x = np.frombuffer(frame, np.int16) / 32768
                loud = 20 * math.log10(float(np.sqrt(np.mean(x * x))) + 1e-6)
                self.on_level(min(1, max(0, (loud + 55) / 40)) if sure > 0.2 else 0)
            if not self.speaking:
                before.append(frame)
                sure_run, voice = (sure_run + 1, voice + sure) if sure >= START else (0, 0)
                if sure_run >= 4:                     # 130 ms of speech
                    self.speaking, said = True, list(before)
                    silent, voiced, text, covered, partial, asked_at = 0, sure_run, "", 0, None, 0
                    before.clear()
                continue
            said.append(frame)
            self.last_heard = time.monotonic()
            if sure >= KEEP:
                silent, voiced, voice = 0, voiced + 1, voice + sure
            else:
                silent += 1
            if partial and partial.done():
                got = partial.result() if not partial.cancelled() and not partial.exception() else None
                partial, text = None, got or ""
                if got:
                    if not is_echo(text, self.spoken()):
                        self.on_partial(text)
                        # it covers everything so far and it is quiet: probably the whole sentence
                        if silent >= 3 and covered >= len(said) - silent and " ".join(plain(text)) not in NOISE:
                            self.on_guess(text)
            if not partial and voiced >= 8 and (silent < 3 and len(said) - asked_at >= 14 or silent >= 3 and covered < len(said) - silent):
                asked_at = covered = len(said)
                partial = asyncio.create_task(self.words(said, voiced, voice / voiced))
            # a finished sentence ends sooner than a pause for thought
            limit = 15 if re.search(r"[.?!]$", text) else 25
            if silent < limit and len(said) < 60 * RATE / FRAME:
                continue
            self.speaking = False
            before.clear()
            if voiced < 8:
                self.on_partial("")
                continue
            if partial and covered >= len(said) - silent:
                final = await partial                 # it already covers everything that was said
            elif partial is None and covered >= len(said) - silent and text:
                final = text
            else:
                final = await self.words(said, voiced, voice / voiced)
            partial = None
            if " ".join(plain(final)) in NOISE and voiced < SHORT or not plain(final):
                self.on_partial("")
            elif is_echo(final, self.spoken()):
                pass
            else:
                self.on_final(final)

    async def words(self, frames, voiced, voice):
        """What was said, or "" when it was probably no speech at all."""
        if voiced < SHORT and voice < VOICE:
            return ""
        end = time.monotonic() + 12
        while True:
            try:
                async with self.http.post(PARAKEET, data=b"".join(frames)) as r:
                    return re.sub(r"\s+", " ", (await r.json(content_type=None)).get("text", "")).strip()
            except aiohttp.ClientConnectorError:
                if time.monotonic() > end:
                    return ""
                await asyncio.sleep(0.1)      # just started: it is still loading, so what you said waits
            except (aiohttp.ClientError, asyncio.TimeoutError, ValueError):
                return ""
