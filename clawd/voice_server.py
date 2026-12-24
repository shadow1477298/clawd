"""Clawd's voice. 127.0.0.1 only, nothing is stored.

POST /v1/audio/speech {"input", "voice"} -> WAV. With "stream": true the answer is raw 24 kHz 16-bit mono sound,
sent while it is still being made. Whichever of these is installed speaks (setup.py picks the best for the computer):
  Qwen3-TTS on an NVIDIA card or on Apple silicon: soft, human voices, copied from voices/<name>.wav, all saying
  voices/words.txt. Those are invented people, made with Qwen3-TTS VoiceDesign.
  Kokoro on any processor: small and quick, a little plainer.
"""
import glob, io, json, os, sys, threading, wave
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from paths import DATA, MODELS, VOICE_PORT, end_with_parent

os.environ["HF_HOME"] = os.path.join(DATA, "voice-model")
os.environ.setdefault("HF_HUB_OFFLINE", "1")         # everything it needs is on this disk
import numpy as np

HERE = os.path.join(os.path.dirname(os.path.realpath(__file__)), "voices")
VOICE, RATE = "clara", 24000
with open(HERE + "/words.txt") as f:
    WORDS = f.read().strip()
VOICES = [os.path.basename(p)[:-4] for p in sorted(glob.glob(HERE + "/*.wav"))]


def qwen_nvidia():
    import torch
    from faster_qwen3_tts import FasterQwen3TTS
    from huggingface_hub import snapshot_download
    torch.cuda.set_per_process_memory_fraction(min(1, 2.8 * 2 ** 30 / torch.cuda.get_device_properties(0).total_memory))   # it would take 4 GB; this is as fast
    model = FasterQwen3TTS.from_pretrained(snapshot_download("Qwen/Qwen3-TTS-12Hz-0.6B-Base"), max_seq_len=1024)

    def make(text, voice):
        with torch.inference_mode():
            making = model.generate_voice_clone_streaming(
                text=text, language="English", ref_audio=f"{HERE}/{voice}.wav", ref_text=WORDS, chunk_size=4,
                temperature=0.6, max_new_tokens=60 + 2 * len(text))   # 12 steps are a second: a runaway ends soon
            try:
                for piece, _, _ in making:
                    yield piece
            finally:
                making.close()                       # nobody listens any more: do not finish it
    return make


def qwen_apple():
    from mlx_audio.tts.utils import load_model
    model = load_model("mlx-community/Qwen3-TTS-12Hz-0.6B-Base-8bit")

    def make(text, voice):
        making = model.generate(text, ref_audio=f"{HERE}/{voice}.wav", ref_text=WORDS, lang_code="english", temperature=0.6,
                                max_tokens=60 + 2 * len(text), stream=True, streaming_interval=0.32)
        try:
            for piece in making:
                yield np.array(piece.audio, dtype=np.float32).reshape(-1)
        finally:
            making.close()
    return make


def kokoro():
    import sherpa_onnx as s
    d = os.path.join(MODELS, "kokoro")
    model = s.OfflineTts(s.OfflineTtsConfig(model=s.OfflineTtsModelConfig(num_threads=max(1, min(6, (os.cpu_count() or 2) // 2)), kokoro=s.OfflineTtsKokoroModelConfig(
        model=d + "/model.int8.onnx", voices=d + "/voices.bin", tokens=d + "/tokens.txt", data_dir=d + "/espeak-ng-data"))))

    def make(text, voice):
        yield np.array(model.generate(text, sid={"noah": 6}.get(voice, 1), speed=1.0).samples, dtype=np.float32)
    return make


for maker in (qwen_nvidia, qwen_apple, kokoro):
    try:
        make = maker()
        break
    except ImportError:
        make = None
if not make:
    sys.exit("No voice is installed.")
SILENT = 0.004                                       # below this there is no speech
STEP = RATE // 100                                   # 10 ms
LEVEL = 0.1                                          # how loud speech is made (-20 dB), whatever the model does
lock = threading.Lock()                              # the model makes one sentence at a time


class Leveller:
    """Brings the pieces of one sentence to the same loudness, slowly enough not to be heard working."""
    def __init__(self):
        self.gain, self.power = None, 0.0

    def __call__(self, x):
        steps = x[:len(x) // STEP * STEP].reshape(-1, STEP)
        power = (steps * steps).mean(1)
        power = power[power > 0.01 ** 2]             # speech, not the quiet between words
        old = self.gain
        if len(power):
            self.power = power.mean() if old is None else 0.7 * self.power + 0.3 * power.mean()
            self.gain = float(np.clip(LEVEL / np.sqrt(self.power), 0.5, 3))
        new = self.gain or 1
        y = x * np.linspace(old or new, new, len(x), dtype=np.float32)
        over = np.abs(y) > 0.7                       # round the peaks off instead of cutting them
        y[over] = np.sign(y[over]) * (0.7 + 0.3 * np.tanh((np.abs(y[over]) - 0.7) / 0.3))
        return y


def speak(text, voice):
    """Pieces of sound, as soon as each is ready, without the silence around a sentence."""
    if voice not in VOICES:
        raise ValueError("no such voice")
    with lock:
        held, begun = np.zeros(0, np.float32), False
        level = Leveller()
        out = lambda x: (level(x) * 32767).astype(np.int16).tobytes()
        making = make(text, voice)
        try:
            for piece in making:
                held = np.concatenate([held, piece])
                steps = held[:len(held) // STEP * STEP].reshape(-1, STEP)
                loud = np.nonzero(np.sqrt((steps * steps).mean(1)) > SILENT)[0]
                if not len(loud):
                    held = held if begun else held[-8 * STEP:]
                    continue
                start = 0 if begun else max(0, loud[0] - 6) * STEP      # keep the breath before the first sound
                end = (loud[-1] + 1) * STEP
                begun = True
                yield out(held[start:end])
                held = held[end:]                    # quiet so far: only sent if more speech follows
            if begun:
                yield out(held[:12 * STEP])          # let the last sound fade
        finally:
            making.close()                           # nobody listens any more: do not finish it


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def reply(self, status, body=b"", kind="text/plain"):
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        size = int(self.headers.get("Content-Length", 0))
        if self.headers.get("Origin") or self.path != "/v1/audio/speech" or not 0 < size < 50_000:
            return self.reply(403)                   # web pages have no business here
        try:
            q = json.loads(self.rfile.read(size))
            sound = speak(q["input"], q.get("voice") or VOICE)
            first = next(sound, b"")                 # a wrong voice fails here, before anything was sent
        except (ValueError, KeyError, AssertionError, OSError) as e:
            return self.reply(400, str(e).encode())
        if not q.get("stream"):
            box = io.BytesIO()
            with wave.open(box, "wb") as w:
                w.setnchannels(1); w.setsampwidth(2); w.setframerate(RATE)
                w.writeframes(first + b"".join(sound))
            return self.reply(200, box.getvalue(), "audio/wav")
        self.send_response(200)
        self.send_header("Content-Type", f"audio/pcm;rate={RATE}")
        self.end_headers()                           # no length: it ends when the connection closes
        try:
            self.wfile.write(first)
            for piece in sound:
                self.wfile.write(piece)
        except (BrokenPipeError, ConnectionResetError):
            pass
        finally:
            sound.close()


if __name__ == "__main__":
    if "--test" in sys.argv:                         # setup.py: does it speak on this computer, and how fast
        import time
        for text in ("Hello.", "Hi, I am Clawd. What can I do for you today?"):      # the first one warms it up
            begun = time.monotonic()
            size = len(b"".join(speak(text, VOICE)))
            took = time.monotonic() - begun
        print(f"{size / 2 / RATE:.1f} seconds of speech in {took:.1f}")
        sys.exit(0 if size > RATE and (maker is kokoro or took < size / 2 / RATE) else 1)
    end_with_parent()
    ThreadingHTTPServer(("127.0.0.1", int(sys.argv[1]) if len(sys.argv) > 1 else VOICE_PORT), Handler).serve_forever()
