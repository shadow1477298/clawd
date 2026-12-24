"""The files Clawd needs besides his code: where they come from and what they must be. Nothing unexpected is unpacked."""
import hashlib, os, shutil, tarfile, tempfile, urllib.request

from paths import MODELS

SHERPA = "https://github.com/k2-fsa/sherpa-onnx/releases/download/"
# name: address, sha256, bytes, a file inside it (None: it is one file)
PARTS = {
    "silero_vad.onnx": ("https://raw.githubusercontent.com/snakers4/silero-vad/v6.2/src/silero_vad/data/silero_vad.onnx",
                        "1a153a22f4509e292a94e67d6f9b85e8deb25b4988682b7e174c65279d8788e3", 2327524, None),
    "ears": (SHERPA + "asr-models/sherpa-onnx-nemo-parakeet-unified-en-0.6b-int8-non-streaming.tar.bz2",
             "99f63605b3a85a54c250c0869670a687b7d6598a47bf2421515e1f839a76e150", 501350460, "encoder.int8.onnx"),
    "kokoro": (SHERPA + "tts-models/kokoro-int8-en-v0_19.tar.bz2",
               "c9f0dd393615805b0bab050c340834d5e684e732aec91c0e860cd30e982c08bd", 103248205, "model.int8.onnx"),
}


def have(name):
    return os.path.exists(os.path.join(MODELS, name, PARTS[name][3] or "").rstrip("/\\"))


def get(name, progress=lambda done, whole: None):
    """Download, check, unpack, and only then put it in place."""
    address, sha, size, inside = PARTS[name]
    with tempfile.TemporaryDirectory(dir=MODELS, prefix=".getting-") as work:
        path, seen, done = os.path.join(work, "file"), hashlib.sha256(), 0
        with urllib.request.urlopen(address, timeout=30) as r, open(path, "wb") as f:
            while block := r.read(1 << 18):
                f.write(block)
                seen.update(block)
                done += len(block)
                progress(done, size)
        if seen.hexdigest() != sha:
            raise ValueError(f"{name}: the download is not the file it should be")
        place = os.path.join(MODELS, name)
        if not inside:
            return os.replace(path, place)
        out = os.path.join(work, "out")
        with tarfile.open(path, "r:bz2") as t:
            t.extractall(out, filter="data")
        folder = next(d for d, _, files in os.walk(out) if inside in files)
        shutil.rmtree(place, ignore_errors=True)
        os.replace(folder, place)
