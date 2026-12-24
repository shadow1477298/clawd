#!/usr/bin/python3
"""Talks to a private copy of Clawd's engine the way his window does, without sound.

  python3 test_clawd.py            quick checks, no AI
  python3 test_clawd.py "words"…   ask these, one after another, and time them
  CLAWD_TEST_BRAIN=local           use the local model
"""
import asyncio, json, os, re, socket, subprocess, sys, tempfile, time

here = os.path.dirname(os.path.realpath(__file__))
code = os.path.join(here, "..", "clawd")
sys.path.insert(0, code)
os.environ["CLAWD_HOME"] = tempfile.mkdtemp(prefix="clawd-test-")          # never your own settings


async def doubts_short_sounds():
    """A cough can turn into a word too: a short sound only counts when it was probably a voice."""
    import ears

    class Answer:
        async def __aenter__(self): return self
        async def __aexit__(self, *a): pass
        async def json(self, **_): return {"text": " Stop.  "}

    class Http:
        def post(self, *_, **__): return Answer()
    e = ears.Ears(*[lambda *a: None] * 5)
    e.http = Http()
    frames = [b"\0" * ears.FRAME * 2] * 20
    # frames with a voice, how sure it was a voice, what counts as said
    for voiced, voice, want in ((12, .9, "Stop."), (12, .5, ""), (60, .5, "Stop.")):
        assert await e.words(frames, voiced, voice) == want, (voiced, voice)


def checks():
    from ears import is_echo
    from hands import RUIN, only_reads
    from hands_any import ps_only_reads
    from voice import speakable
    reads = ["ls -la ~/Downloads | head -5", "fd report ~ --exclude node_modules", "rg -n foo ~/code 2>/dev/null", "git status", "df -h && free -h",
             "systemctl --user status clawd", "pacman -Q"]
    asks = ["cat ~/.ssh/id_ed25519", "cat ~/.s*/id*", "find . -delete", "fd -x rm", "echo hi > f", "ls; rm a", "ls & rm a", "ls && rm a", "echo $(rm a)",
            "echo `rm a`", "git push", "systemctl --user stop x", "curl x", "cat .env", "ls\nrm a", "pacman -Rns x", "hostname evil", "X=1 rm a", "sort -o a b", ""]
    assert all(map(only_reads, reads)), [c for c in reads if not only_reads(c)]
    assert not any(map(only_reads, asks)), [c for c in asks if only_reads(c)]
    assert RUIN.search("rm -rf ~/x") and RUIN.search("mkfs.ext4 /dev/sda") and not RUIN.search("rm a.txt")
    reads = ["Get-ChildItem ~\\Downloads | Select-Object -First 5", "Get-Date"]
    asks = ["Remove-Item x", "Get-ChildItem | Remove-Item", "Get-ChildItem; rm x", "Get-Date > f", "Get-Date $(rm x)", "iex 'rm x'", "Get-Content x | % { rm $_ }", ""]
    assert all(map(ps_only_reads, reads)), [c for c in reads if not ps_only_reads(c)]
    assert not any(map(ps_only_reads, asks)), [c for c in asks if ps_only_reads(c)]
    assert is_echo("your calendar is open", "Done. Your calendar is open on the left.")
    assert not is_echo("no close it again", "Done. Your calendar is open on the left.")
    assert speakable("**Hi** [there](https://a.b/c), see https://www.x.com/y?z") == "Hi there, see x.com"
    from clawdd import Clawd
    clean = Clawd.clean
    assert clean("Hey Noah, what's the time?") == clean("Hey, Clara. what's the time?") == clean("Noah, what's the time?") == clean("Hey Claude, what's the time?") == clean("Clawd, what's the time?") == "what's the time?"
    assert clean("Hey Noah.") == clean("Clara!") == clean("Hey Clawd!") == ""
    for text in ("Noah's code", "Email Clara", "Noah is late", "Hey, no, the other one", "Hey nobody", "Hey cloud", "Claude Code is open", "Claude's answer"):
        assert clean(text) == text and Clawd.who(text) is None, text
    assert Clawd.who("Hey Noah, hi") == Clawd.who("Noah?") == "noah" and Clawd.who("Hey, Clara!") == Clawd.who("Hey Claire, hi") == "clara"
    assert Clawd.who("Hey Clawd, hi") == Clawd.who("Hey Claude.") == Clawd.who("Clawd?") == "clawd"
    called_one_answers()
    folds_away()
    noise_never_silences()
    asyncio.run(waits_for_the_voice())
    asyncio.run(doubts_short_sounds())
    print("checks ok")


async def waits_for_the_voice():
    """A sentence said while the voice is still loading must be spoken late, not lost."""
    import voice
    from aiohttp import web
    app = web.Application()

    async def answer(_):
        return web.Response(body=b"sound")
    app.router.add_post("/", answer)
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]
    old, voice.URL = voice.URL, f"http://127.0.0.1:{port}/"
    sound = asyncio.Queue()
    making = asyncio.create_task(voice.Voice(lambda: None).make("Hello.", sound))
    await asyncio.sleep(0.5)
    runner = web.AppRunner(app)
    await runner.setup()
    await web.TCPSite(runner, "127.0.0.1", port).start()
    await asyncio.wait_for(making, 5)
    assert sound.get_nowait() == b"sound"
    await runner.cleanup()
    voice.URL = old


def called_one_answers():
    from clawdd import Clawd

    async def go():
        j = Clawd()
        j.show, j.save = lambda: None, lambda: None
        j.settings["speaker"] = j.voice.name = "clara"
        j.heard_part("Hey Noah, what")
        assert j.voice.name == "noah" and j.settings["speaker"] == "clara"
        j.close()
        assert j.voice.name == "clara"                 # he folded away: back to the main voice
    asyncio.run(go())


def folds_away():
    """His bubble goes a few seconds after the last word, however long the answer; not while it is being read."""
    import clawdd

    async def go():
        for answer in ("Done.", "A long answer. " * 20):
            j = clawdd.Clawd()
            j.show, j.settings["voice"], j.open = lambda: None, True, True
            waits, later = [], j.later
            j.later = lambda s: (waits.append(s), later(s and 0.5))
            j.voice.finish = lambda: None
            j.receive("reading", {"value": True})
            j.finish(answer, None)
            assert 3 <= waits[0] <= 6
            await asyncio.sleep(1.4)
            assert j.open
            j.receive("reading", {"value": False})
            await asyncio.sleep(1.4)
            assert not j.open
    asyncio.run(go())


def noise_never_silences():
    """Words made up from noise must not cut its voice off; real ones must."""
    from clawdd import Clawd

    async def go():
        j, stopped = Clawd(), []
        j.show = lambda: None

        class Talking:
            talking = True
            stop = lambda _: stopped.append(1)
        j.voice = Talking()
        for text, cut in (("", 0), ("you", 0), ("Thank you.", 0), ("Okay.", 0), ("Mm", 0), ("stop", 1), ("Wait", 1), ("no the other one", 1), ("Hey Noah", 1), ("Clara", 1), ("Claude", 1)):
            stopped.clear()
            j.heard_part(text)
            assert len(stopped) == cut, text
    asyncio.run(go())


def talk(lines):
    folder = tempfile.mkdtemp(prefix="clawd-test-")
    with open(os.path.join(folder, "settings.json"), "w") as f:
        json.dump({"brain": os.environ.get("CLAWD_TEST_BRAIN", "fast"), "voice": False, "asks": "matters", "follow": False}, f)
    server = socket.create_server(("127.0.0.1", 0))
    p = subprocess.Popen([sys.executable, os.path.join(code, "clawdd.py")], env={**os.environ, "CLAWD_PORT": str(server.getsockname()[1]), "CLAWD_TOKEN": "test",
                         "CLAWD_ALONE": "1", "CLAWD_SETTINGS": folder + "/settings.json"})
    try:
        link, _ = server.accept()
        stream = link.makefile("r", encoding="utf-8")
        stream.readline()                              # who it is
        link.sendall(b'{"type":"screen","x":0,"y":0,"width":1920,"height":1080,"scale":1}\n')
        time.sleep(float(os.environ.get("CLAWD_TEST_WAIT", "2")))
        for line in lines:
            start, step, first = time.time(), "", None
            link.sendall(json.dumps({"type": "submit", "value": line}).encode() + b"\n")
            print("\n>", line)
            working = False
            for raw in stream:
                m = json.loads(raw)
                at = f"{time.time() - start:5.1f}s"
                if m["type"] == "review" and m.get("id"):
                    yes = os.environ.get("CLAWD_TEST_YES") == "1"
                    print(at, "ASKS:", m["title"], "|", m["details"][:100], "->", "yes" if yes else "no")
                    link.sendall(json.dumps({"type": "answer", "id": m["id"], "value": yes}).encode() + b"\n")
                elif m["type"] == "draw":
                    print(at, "draws", [(k["kind"], k["x"], k["y"], k["w"], k["h"], k["label"]) for k in m["marks"]])
                elif m["type"] == "view":
                    working = working or m["mode"] == "working"
                    if m["mode"] == "working" and m["step"] != step:
                        step = m["step"]; print(at, "·", step)
                    if m["mode"] == "reply" and m["reply"] and first is None:
                        first = at; print(at, "starts answering")
                    if working and (m["error"] or m["mode"] in ("done", "paused") or (m["mode"] == "reply" and m["reply"])):
                        last = m
                        link.settimeout(1.2)       # the answer is complete when nothing more comes
                        try:
                            while True:
                                n = json.loads(stream.readline())
                                if n["type"] == "view":
                                    last = n
                                    if n["mode"] == "working":
                                        break
                        except (TimeoutError, OSError):
                            link.settimeout(None)
                            stream = link.makefile("r")
                            print(f"{time.time() - start - 1.2:5.1f}s", last["mode"], "=", re.sub("<br>", "\n", last["error"] or last["reply"]))
                            break
                        link.settimeout(None)
    finally:
        p.terminate(); p.wait(5)


if __name__ == "__main__":
    talk(sys.argv[1:]) if len(sys.argv) > 1 else checks()
