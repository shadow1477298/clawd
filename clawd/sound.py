"""Microphone, loudspeaker and speech detection, the same on every system. Linux uses PulseAudio's own tools when they are there."""
import asyncio, collections, os, sys, threading
from concurrent.futures import ThreadPoolExecutor

import numpy as np

from paths import MODELS

RATE, FRAME = 16000, 512                       # one frame = 32 ms


class Trouble(Exception):
    """No microphone or loudspeaker, or it may not be used."""


def device(kind):
    """The device to use, or None for the usual one. CLAWD_MIC and CLAWD_SPEAKER take a number or part of a name."""
    name = os.environ.get({"input": "CLAWD_MIC", "output": "CLAWD_SPEAKER"}[kind])
    return int(name) if name and name.isdigit() else name or None


class Hearing:
    """Silero: how sure it is that a frame has a voice in it, 0 to 1."""
    def __init__(self):
        import onnxruntime as rt
        o = rt.SessionOptions()
        o.intra_op_num_threads = o.inter_op_num_threads = 1
        self.model = rt.InferenceSession(os.path.join(MODELS, "silero_vad.onnx"), o, providers=["CPUExecutionProvider"])
        self.reset()

    def reset(self):
        self.state, self.before = np.zeros((2, 1, 128), np.float32), np.zeros(64, np.float32)

    def __call__(self, frame):
        x = np.concatenate((self.before, np.frombuffer(frame, np.int16).astype(np.float32) / 32768))
        self.before = x[-64:]
        sure, self.state = self.model.run(None, {"input": x[None], "state": self.state, "sr": np.array(RATE, np.int64)})
        return float(sure[0, 0])


class Shrink:
    """Any sample rate to 16 kHz, piece by piece."""
    def __init__(self, rate):
        self.step = rate / RATE
        n = np.arange(-32, 33)                 # a plain low-pass, so that high sounds do not turn into false low ones
        cut = min(1.0, RATE / rate) * 0.92
        self.filter = (np.sinc(n * cut) * cut * np.hamming(65)).astype(np.float32)
        self.old, self.at = np.zeros(64, np.float32), 0.0

    def __call__(self, x):
        y = np.convolve(np.concatenate((self.old, x)), self.filter, "valid")
        self.old = np.concatenate((self.old, x))[-64:]
        # positions between two samples need the next one, so the last sample waits for the next piece
        y = np.concatenate((getattr(self, "last", y[:0]), y))
        at = np.arange(self.at, len(y) - 1, self.step)
        self.at = (at[-1] + self.step if len(at) else self.at) - (len(y) - 1)
        self.last = y[-1:]
        return np.interp(at, np.arange(len(y)), y).astype(np.float32)


def open_microphone(give):
    """Calls give(bytes: 16 kHz, 16 bit, mono) from its own thread until the stream it returns is closed."""
    import sounddevice as sd
    pack = lambda x: give((np.clip(x, -1, 1) * 32767).astype(np.int16).tobytes())
    kind = dict(channels=1, dtype="float32", device=device("input"))
    try:
        stream = sd.InputStream(samplerate=RATE, blocksize=FRAME, callback=lambda x, n, t, s: pack(x[:, 0]), **kind)
    except sd.PortAudioError:                  # it can't do 16 kHz itself (common on Windows): convert here
        rate = int(sd.query_devices(device("input"), "input")["default_samplerate"])
        shrink = Shrink(rate)
        stream = sd.InputStream(samplerate=rate, blocksize=rate * FRAME // RATE, callback=lambda x, n, t, s: pack(shrink(x[:, 0].copy())), **kind)
    try:
        stream.start()
    except Exception:
        stream.close()
        raise
    return stream


line = ThreadPoolExecutor(1, "sound")          # PortAudio is not made for several threads: everything is opened and closed here, in turn
running = set()                                # Python must never tidy away a stream that still runs: macOS would call a function that is gone, and he would end


async def opened(kind, *what):
    """A Microphone or Speaker, opened beside everything else. When nobody wants it any more before it is open, it is closed again."""
    opening = line.submit(kind, *what)
    try:
        return await asyncio.wrap_future(opening)
    except asyncio.CancelledError:
        line.submit(lambda: opening.cancelled() or opening.exception() or opening.result().shut())
        raise


class Stream:
    returncode = None

    def kill(self):
        """Nothing is heard or played from now on; the device itself is let go when its turn comes."""
        if self.returncode is None:
            self.returncode = 0
            line.submit(self.shut)

    def shut(self):
        self.returncode = 0
        self.stream.abort()
        self.stream.close()
        running.discard(self)


class Microphone(Stream):
    """Looks like a running `parec`, so ears.py reads either."""

    def __init__(self, loop):
        self.stdout, self.loop = asyncio.StreamReader(loop=loop), loop
        try:
            self.stream = open_microphone(self.heard)
            running.add(self)
        except Exception as e:                 # sounddevice's own errors, or no PortAudio on this computer
            raise Trouble(e) from e

    def heard(self, data):
        if self.returncode is None and not self.loop.is_closed():
            self.loop.call_soon_threadsafe(self.stdout.feed_data, data)


class Speaker(Stream):
    """Looks like a running `pacat`, so voice.py writes to either."""

    def __init__(self, rate):
        try:
            import sounddevice as sd
            self.open(sd, rate)
        except Exception as e:
            raise Trouble(e) from e

    def open(self, sd, rate):
        self.stdin, self.over = self, sd.CallbackStop
        self.pieces, self.lock, self.last = collections.deque(), threading.Lock(), False
        self.finished = threading.Event()
        self.stream = sd.RawOutputStream(samplerate=rate, channels=1, dtype="int16", device=device("output"),
                                         callback=self.fill, finished_callback=self.finished.set)
        self.stream.start()
        running.add(self)

    def write(self, data):
        with self.lock:
            self.pieces.append(data)

    async def drain(self):
        await asyncio.sleep(0)

    def fill(self, out, n, _time, _status):
        want, got = len(out), b""
        with self.lock:
            if self.returncode is not None:
                self.pieces.clear()
            while len(got) < want and self.pieces:
                x = self.pieces.popleft()
                k = want - len(got)
                got += x[:k]
                if len(x) > k:
                    self.pieces.appendleft(x[k:])
            over = self.last and not self.pieces
        out[:] = got + bytes(want - len(got))
        if over and len(got) < want:
            raise self.over

    def close(self):
        self.last = True

    async def wait(self):
        """Until everything was heard."""
        while not self.finished.is_set():
            await asyncio.sleep(0.03)
        self.kill()
