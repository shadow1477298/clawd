#!/usr/bin/python3
"""Speaks to a private copy of Clawd through a made-up microphone (nothing is audible) and times the answers.

  python3 test_speech.py "What is the capital of Peru?"…     needs ears_server.py and voice_server.py running (CLAWD_ALONE=1) and PulseAudio or PipeWire
  a line starting with ! is said while Clawd is still talking
"""
import io, json, os, re, socket, subprocess, sys, tempfile, threading, time, urllib.request, wave

import numpy as np

here = os.path.dirname(os.path.realpath(__file__))


def sh(*a):
    return subprocess.run(a, capture_output=True, text=True).stdout.strip()


def speech(text, voice=os.environ.get("CLAWD_TEST_VOICE", "clara")):
    r = urllib.request.Request("http://127.0.0.1:8199/v1/audio/speech", json.dumps({"input": text, "voice": voice}).encode(),
                               {"Content-Type": "application/json"})
    with wave.open(io.BytesIO(urllib.request.urlopen(r, timeout=60).read())) as w:
        rate, x = w.getframerate(), np.frombuffer(w.readframes(w.getnframes()), np.int16)
    loud = np.nonzero(np.abs(x) > 500)[0]
    return rate, x[:loud[-1] + 1].tobytes()          # ends exactly where the voice ends


def main(lines):
    mods = [sh("pactl", "load-module", "module-null-sink", f"sink_name={n}") for n in ("clawd_test_in", "clawd_test_out")]
    folder = tempfile.mkdtemp(prefix="clawd-test-")
    with open(folder + "/settings.json", "w") as f:
        json.dump({"brain": os.environ.get("CLAWD_TEST_BRAIN", "fast"), "voice": True, "asks": "matters", "follow": True}, f)
    server = socket.create_server(("127.0.0.1", 0))
    p = subprocess.Popen([sys.executable, here + "/../clawd/clawdd.py"],
                         env={**os.environ, "CLAWD_PORT": str(server.getsockname()[1]), "CLAWD_TOKEN": "test", "CLAWD_ALONE": "1", "CLAWD_SETTINGS": folder + "/settings.json",
                              "CLAWD_MIC": "clawd_test_in.monitor", "CLAWD_SINK": "clawd_test_out"})
    events, sound = [], {}

    def read(link):
        lines = link.makefile("r", encoding="utf-8")
        lines.readline()                                # who it is
        for raw in lines:
            events.append((time.time(), json.loads(raw)))

    def hear():                                         # when does its voice really come out?
        rec = subprocess.Popen(["parec", "--raw", "--format=s16le", "--rate=16000", "--channels=1", "--latency-msec=20",
                                "--device=clawd_test_out.monitor"], stdout=-1)
        sound["p"] = rec
        while b := rec.stdout.read(640):
            if np.abs(np.frombuffer(b, np.int16)).max() > 300:
                sound.setdefault("first", time.time())
                sound["last"] = time.time()

    try:
        link, _ = server.accept()
        threading.Thread(target=read, args=(link,), daemon=True).start()
        threading.Thread(target=hear, daemon=True).start()
        time.sleep(3)
        link.sendall(b'{"type":"open"}\n')
        time.sleep(1)
        for line in lines:
            cut = line.startswith("!")
            rate, data = speech(line.lstrip("!"))
            sound.pop("first", None)
            if cut:
                end = time.time() + 8
                while "first" not in sound and time.time() < end:
                    time.sleep(0.02)
                time.sleep(0.4)
            views = [m for _, m in events if m["type"] == "view"]
            if not views[-1]["open"] or not views[-1]["hearing"]:
                link.sendall(b'{"type":"open"}\n')
                time.sleep(0.6)
            before, old = len(events), views[-1]["said"]
            play = subprocess.Popen(["pacat", "--raw", "--format=s16le", f"--rate={rate}", "--channels=1", "--latency-msec=30",
                                     "--device=clawd_test_in"], stdin=-1)
            play.stdin.write(data)
            play.stdin.close()
            play.wait()
            ended = time.time()
            print("\n>", line)
            if cut:
                print(f"   its voice went quiet {sound.get('last', 0) - ended:+.2f}s after the words ended")
            sound.pop("first", None)
            time.sleep(float(os.environ.get("CLAWD_TEST_PAUSE", "6")))
            heard = shown = None
            for at, m in events[before:]:
                if m["type"] == "view" and at > ended - 0.5:
                    if m["said"] not in ("", old) and not heard and m["mode"] != "input":
                        heard = at
                        print(f"   {at - ended:+.2f}s understood: {m['said']}")
                    if heard and m["reply"] and m["mode"] != "working" and not shown:
                        shown = at
                        print(f"   {at - ended:+.2f}s shown")
            last = [m for _, m in events if m["type"] == "view" and (m["reply"] or m["error"])][-1]
            if "first" in sound:
                print(f"   {sound['first'] - ended:+.2f}s heard its voice")
            print("  ", last["mode"], "=", re.sub("<br>", " ", last["reply"] or last["error"]))
    finally:
        p.terminate()
        p.wait(5)
        if "p" in sound:
            sound["p"].kill()
        for m in mods:
            sh("pactl", "unload-module", m)


if __name__ == "__main__":
    main(sys.argv[1:])
