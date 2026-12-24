"""Clawd's voice, made on this computer (voice_server.py). Speaks sentence by sentence while the answer is still being written."""
import asyncio, re, shutil, time

import aiohttp

from paths import LINUX, VOICE_PORT
from sound import Speaker, Trouble

URL = f"http://127.0.0.1:{VOICE_PORT}/v1/audio/speech"
PULSE = LINUX and bool(shutil.which("pacat"))
NAME = "clara"                               # voices/*.wav; the settings choose
RATE = 24000
AHEAD = RATE                                 # bytes (half a second) to have before it starts, so it never stutters
PAUSE, BREAK = 0.25, 0.42                    # seconds of quiet after a sentence, and after a line or paragraph
# a sentence end, or for a long one a comma, so the first words come early
END = re.compile(r"(?<=[.!?…])[\"')\]*_]*\s+|\n+")
# a full stop after these does not end the sentence
SHORT = re.compile(r"(?:\b(?:Dr|Mr|Mrs|Ms|Prof|St|Sr|Jr|vs|e\.g|i\.e|approx|No|Fig|Vol)|\b[A-Z]|(?:^|\n)\s*\d+)\.$")
MAYBE = re.compile(r"(?:\b(?:[ap]\.m|etc|Inc|Ltd|Co)|\b(?:[A-Z]\.)+[A-Z])\.$", re.I)   # after these it depends on the next word


def sentence_end(text):
    """Where the first finished sentence of a text that is still growing ends, or None."""
    for m in END.finditer(text):
        if "\n" in m.group():
            return m.end()
        so_far = text[:m.start()]
        if MAYBE.search(so_far):
            if m.end() == len(text):
                return None                  # wait for the next word
            if not text[m.end()].isupper():
                continue
        elif SHORT.search(so_far):
            continue
        return m.end()
    return None


def speakable(text):
    text = re.sub(r"```.*?(```|$)", " ", text, flags=re.S)
    text = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"https?://(www\.)?([^\s/]+)\S*", r"\2", text)
    text = re.sub(r"^\s*([-*•]|#+)\s+", "", text, flags=re.M)
    return re.sub(r"\s+", " ", re.sub(r"[*_`#|]", "", text)).strip()


class Voice:
    def __init__(self, sink):
        self.sink = sink                     # () -> where to play, or None
        self.name = NAME
        self.saying = ""                     # everything in this answer that is or was spoken
        self.rest = ""
        self.jobs, self.task, self.player = None, None, None
        self.silent = False
        self.ended = False                   # no more sentences are coming for this answer

    @property
    def talking(self):
        return self.task is not None and not self.task.done()

    def feed(self, piece):
        """More of the answer arrived."""
        if not self.talking and not self.rest:
            self.silent = False
        self.rest += piece
        while True:
            end = sentence_end(self.rest)
            if end is None and len(self.rest) > 90 and not self.saying:
                m = re.search(r"(?<=[,;:])\s+", self.rest[30:])
                end = m and 30 + m.end()
            if not end:
                return
            self.say(self.rest[:end])
            self.rest = self.rest[end:]

    def finish(self):
        self.say(self.rest)
        self.rest = ""
        if self.jobs and not self.ended:
            self.ended = True
            self.jobs.put_nowait(None)

    def say(self, text):
        pause = BREAK if text.endswith("\n") else PAUSE if re.search(r"[.!?…][\"')\]*_]*\s*$", text) else 0.05
        text = speakable(text)
        if re.match(r"Sources?:", text) or self.silent:
            self.silent = not self.ended             # links are for reading, not for hearing
            return
        if not re.search(r"\w", text):
            return
        if not self.talking or self.ended:
            before = self.task if self.talking else None
            self.saying = self.saying if before else ""
            self.jobs, self.ended = asyncio.Queue(), False
            self.task = asyncio.create_task(self.play(self.jobs, before))
        self.saying += " " + text
        sound = asyncio.Queue()
        self.jobs.put_nowait((asyncio.create_task(self.make(text, sound)), sound, pause))

    async def make(self, text, sound):
        """Put the sound of one sentence in a queue piece by piece, then None."""
        try:
            async with self.lock():
                end = time.monotonic() + 20
                async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=40)) as http:
                    while True:
                        try:
                            async with http.post(URL, json={"input": text, "voice": self.name, "stream": True}) as r:
                                r.raise_for_status()
                                async for piece in r.content.iter_any():
                                    sound.put_nowait(piece)
                            return
                        except aiohttp.ClientConnectorError:
                            if time.monotonic() > end:
                                raise
                            await asyncio.sleep(0.1)          # just started: it is still loading, so the words wait
        except (aiohttp.ClientError, asyncio.TimeoutError) as e:
            print("the voice failed:", type(e).__name__, getattr(e, "status", ""), flush=True)
            raise
        finally:
            sound.put_nowait(None)

    _lock = None

    def lock(self):                          # one sentence at a time, in order
        self._lock = self._lock or asyncio.Lock()
        return self._lock

    async def play(self, jobs, before):
        quiet = lambda seconds: bytes(2 * int(RATE * seconds))
        making = None
        try:
            if before:
                await before
            pause = 0
            while (job := await jobs.get()) is not None:
                making, sound, after = job
                left, ahead = b"", b""
                while True:
                    piece = await sound.get()
                    if not self.player and piece is not None and len(ahead) + len(piece) < AHEAD:
                        ahead += piece
                        continue
                    if piece is None and not ahead:
                        break
                    last, piece, ahead = piece is None, ahead + (piece or b""), b""
                    if not self.player:
                        sink = self.sink()
                        self.player = await asyncio.to_thread(Speaker, RATE) if not PULSE else await asyncio.create_subprocess_exec(
                            "pacat", "--playback", "--raw", "--format=s16le", f"--rate={RATE}", "--channels=1", "--latency-msec=60",
                            "--client-name=Clawd", *([f"--device={sink}"] if sink else []), stdin=-1, stderr=asyncio.subprocess.DEVNULL)
                    piece = left + piece
                    left = piece[len(piece) // 2 * 2:]            # a sample is two bytes
                    self.player.stdin.write(quiet(pause) + piece[:len(piece) // 2 * 2])
                    pause = 0
                    await self.player.stdin.drain()
                    if last:
                        break
                await asyncio.gather(making, return_exceptions=True)
                making, pause = None, after
            if self.player:
                self.player.stdin.write(quiet(0.3))               # so that nothing cuts the last word
                self.player.stdin.close()
                await self.player.wait()
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Trouble as e:
            print("the loudspeaker:", e, flush=True)
        finally:
            if making:
                making.cancel()
            player, self.player = self.player, None
            if player and player.returncode is None:
                player.kill()

    def stop(self):
        self.rest = ""
        if self.jobs:
            while not self.jobs.empty():
                job = self.jobs.get_nowait()
                if job:
                    job[0].cancel()
        if self.task:
            self.task.cancel()
        self.task = self.jobs = None

    async def done(self):
        if self.task:
            await asyncio.gather(self.task, return_exceptions=True)

    async def warm(self):
        """Load the voice before it is needed."""
        for _ in range(80):
            try:
                return await self.make("Hello.", asyncio.Queue())
            except (aiohttp.ClientError, asyncio.TimeoutError):
                await asyncio.sleep(0.25)
