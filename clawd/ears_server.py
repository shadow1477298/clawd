"""NVIDIA's Parakeet for Clawd, on the processor. English. 127.0.0.1 only, nothing is stored.

POST / with raw 16 kHz 16-bit mono sound -> {"text": what was said}.
"""
import json, os, sys, threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import numpy as np
import sherpa_onnx

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
from paths import EARS_PORT, MODELS, end_with_parent

HERE = os.path.join(MODELS, "ears", "")
RATE = 16000
# with this much silence around it, it hears the most one-word commands ("Stop.") and invents the fewest
BEFORE, AFTER = np.zeros(int(0.3 * RATE), np.float32), np.zeros(int(0.5 * RATE), np.float32)
model = sherpa_onnx.OfflineRecognizer.from_transducer(
    HERE + "encoder.int8.onnx", HERE + "decoder.int8.onnx", HERE + "joiner.int8.onnx", HERE + "tokens.txt",
    num_threads=max(1, min(6, (os.cpu_count() or 4) // 2)), model_type="nemo_transducer")
lock = threading.Lock()


def hear(sound):
    x = np.frombuffer(sound, np.int16).astype(np.float32) / 32768
    with lock:
        s = model.create_stream()
        s.accept_waveform(RATE, np.concatenate([BEFORE, x, AFTER]))
        model.decode_stream(s)
        return s.result.text.strip()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def do_POST(self):
        size = int(self.headers.get("Content-Length", 0))
        good = not self.headers.get("Origin") and self.path == "/" and 0 < size <= 120 * RATE and size % 2 == 0
        body = json.dumps({"text": hear(self.rfile.read(size))}).encode() if good else b""   # web pages have no business here
        try:
            self.send_response(200 if good else 403)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass


if __name__ == "__main__":
    end_with_parent()
    hear(b"\0" * RATE)                               # the first one is slow; do it before you speak
    ThreadingHTTPServer(("127.0.0.1", int(sys.argv[1]) if len(sys.argv) > 1 else EARS_PORT), Handler).serve_forever()
