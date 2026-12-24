"""Gets Clawd ready on this computer: asks which brain, downloads what that needs, connects it and checks it works.

install.sh and install.ps1 start this. Run it again any time with `clawd --setup`; what is already there stays.
  --local --claude --both    the brain, without asking
  --voice soft|light         the voice, without asking (soft needs an NVIDIA card or Apple silicon)
  --yes                      take the suggested answer everywhere
  --remove                   take Clawd off this computer
"""
import json, os, platform, shutil, subprocess, sys, time, urllib.request

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
import models
from paths import DATA, HERE, HOME, LINUX, MAC, OLLAMA_PORT, QUIET, SETTINGS, WINDOWS, private, program, voice_python

MODEL = os.environ.get("CLAWD_LOCAL_MODEL", "qwen3-vl:4b-instruct")
MARK = "made by clawd's setup"
APP = os.path.join(HERE, "app.py")
VOICE = os.path.join(DATA, "voice")
AUTO = "--yes" in sys.argv
problems = []


def say(text=""):
    print(text, flush=True)


def ask(question, answers, best):
    """One letter each; Enter takes the suggested one."""
    if AUTO:
        return best
    while True:
        try:
            a = input(f"{question} [{'/'.join(x.upper() if x == best else x for x in answers)}] ").strip().lower() or best
        except EOFError:
            return best
        if a[:1] in answers:
            return a[:1]


def run(*command, **kw):
    try:
        return subprocess.run(command, **kw).returncode == 0
    except OSError as e:
        say(f"  {e}")
        return False


def official(name, unix, windows):
    """The maker's own installer, started only after a yes."""
    command = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", f"irm {windows} | iex"] if WINDOWS else ["bash", "-c", f"set -o pipefail; curl -fsSL {unix} | bash"]
    say(f"\n{name} is not here yet. Its own installer: {command[-1].replace('set -o pipefail; ', '')}")
    if ask("Run it now?", "yn", "y") == "y":
        run(*command)
    return program(name.split()[0].lower())


# ---------------------------------------------------------------- what this computer can do
def graphics():
    """Free choice of voice and model depends on this: GB of an NVIDIA card's own memory."""
    try:
        out = subprocess.run(["nvidia-smi", "--query-gpu=memory.total", "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=10, **QUIET).stdout
        return max(int(x) for x in out.split()) / 1024
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return 0


def soft_voice(brain):
    if MAC and platform.machine() == "arm64":
        return "apple"
    card = graphics()
    return "nvidia" if card >= (3.8 if brain == "claude" else 7.5) and platform.machine().lower() in ("x86_64", "amd64") else None


# ---------------------------------------------------------------- downloads
def part(name, words):
    if models.have(name):
        return say(f"  {words}: already here")
    shown = [-1]

    def progress(done, whole):
        now = 100 * done // whole
        if now != shown[0] and (sys.stdout.isatty() or now % 25 == 0):
            shown[0] = now
            print(f"\r  {words}: {now}%", end="", flush=True)
    for again in (True, False):
        try:
            models.get(name, progress)
            return say(f"\r  {words}: done ")
        except (OSError, ValueError) as e:
            say(f"\n  {e}" + ("; trying once more" if again else ""))
    problems.append(f"{words} could not be downloaded")


def better_voice(kind):
    """Its packages are large and particular, so they live in a folder of their own. Kept only if it really speaks here."""
    uv = shutil.which("uv") or program("uv")
    packages = ["faster-qwen3-tts==0.5.4", "transformers==5.15.1", "--torch-backend=auto"] if kind == "nvidia" else ["mlx-audio[tts]==0.6.13"]
    python = os.path.join(VOICE, *(("Scripts", "python.exe") if WINDOWS else ("bin", "python")))
    say("  the soft voice: packages, then the model, then a test. This is the longest part.")
    ok = uv and (os.path.exists(python) or run(uv, "venv", "-q", "--python", "3.12", VOICE)) and run(uv, "pip", "install", "-q", "--python", python, *packages) \
        and run(python, os.path.join(HERE, "voice_server.py"), "--test", env={**os.environ, "HF_HUB_OFFLINE": "0"})
    if not ok:
        say("  The soft voice does not run well enough here. Clawd uses the light one instead.")
        for d in (VOICE, os.path.join(DATA, "voice-model")):
            shutil.rmtree(d, ignore_errors=True)
    return ok


# ---------------------------------------------------------------- the brains
def local_brain():
    ollama = program("ollama") or official("Ollama", "https://ollama.com/install.sh", "https://ollama.com/install.ps1")
    if not ollama:
        return problems.append("Ollama is missing, so there is no local brain. Get it from https://ollama.com/download and run `clawd --setup` again")
    host = f"127.0.0.1:{OLLAMA_PORT}"
    env = {**os.environ, "OLLAMA_HOST": host, "OLLAMA_NOPRUNE": "1"}

    def reach(path, body=None, wait=5):
        r = urllib.request.Request(f"http://{host}{path}", body and json.dumps(body).encode(), {"Content-Type": "application/json"})
        with urllib.request.urlopen(r, timeout=wait) as a:
            return json.load(a)

    def up():
        try:
            return bool(reach("/api/version"))
        except (OSError, ValueError):
            return False
    server = None if up() else subprocess.Popen([ollama, "serve"], env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **QUIET)
    try:
        for _ in range(60):
            if up():
                break
            time.sleep(0.5)
        if not run(ollama, "pull", MODEL, env=env):
            return problems.append(f"The model {MODEL} could not be downloaded")
        say("  asking it something, without the internet's help…")
        try:
            begun = time.monotonic()
            r = reach("/api/chat", {"model": MODEL, "stream": False, "keep_alive": 0, "messages": [{"role": "user", "content": "Say hello in three words."}]}, 180)
            say(f"  it says: {r['message']['content'].strip()[:80]}  ({time.monotonic() - begun:.0f} s, loading included)")
        except (OSError, ValueError, KeyError) as e:
            problems.append(f"The local model did not answer: {e}")
    finally:
        if server:
            if WINDOWS:
                subprocess.run(["taskkill", "/T", "/F", "/PID", str(server.pid)], capture_output=True, **QUIET)
            else:
                server.terminate()
            server.wait(10)


def signed_in(claude):
    try:
        out = subprocess.run([claude, "auth", "status"], capture_output=True, text=True, timeout=30, **QUIET)
        return bool(json.loads(out.stdout).get("loggedIn"))
    except (OSError, ValueError, AttributeError, subprocess.TimeoutExpired):
        return False


def claude_brain():
    """Clawd uses your own Claude Code as it is. You sign in there; he never sees or keeps the sign-in."""
    claude = program("claude") or official("Claude Code", "https://claude.ai/install.sh", "https://claude.ai/install.ps1")
    if not claude:
        return problems.append("Claude Code is missing. See https://code.claude.com/docs/en/setup, then run `clawd --setup` again")
    if signed_in(claude):
        return say("  Claude Code is here and signed in.")
    say("\n  Claude Code is here but not signed in. Open a new terminal, run `claude`, and sign in there")
    say("  with your Pro or Max plan or a Console account. Clawd works with it from then on.")
    problems.append("Claude Code still needs you to sign in: run `claude` once")


# ---------------------------------------------------------------- how you start him
def write(path, text, mode=0o644):
    """Never over a file somebody else made."""
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            if MARK not in f.read():
                return False
    except OSError:
        pass
    if os.path.islink(path):
        return False
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\r\n" if path.endswith(".cmd") else "\n") as f:
        f.write(text)
    os.chmod(path, mode)
    return True


def places():
    """Every file that setup makes outside Clawd's own folder."""
    bin = os.path.join(HOME, ".local", "bin")
    end = ".cmd" if WINDOWS else ""
    p = {"command": os.path.join(bin, "clawd" + end), "second": os.path.join(bin, "clawd-desktop" + end)}
    if WINDOWS:
        menu = os.path.join(os.environ.get("APPDATA", HOME), "Microsoft", "Windows", "Start Menu", "Programs")
        p.update(menu=os.path.join(menu, "Clawd.lnk"), login=os.path.join(menu, "Startup", "Clawd.lnk"))
    elif MAC:
        p.update(menu=os.path.join(HOME, "Applications", "Clawd.app"), login=os.path.join(HOME, "Library", "LaunchAgents", "clawd-desktop.plist"))
    else:
        share, config = os.environ.get("XDG_DATA_HOME") or HOME + "/.local/share", os.environ.get("XDG_CONFIG_HOME") or HOME + "/.config"
        p.update(menu=share + "/applications/clawd-desktop.desktop", login=config + "/autostart/clawd-desktop.desktop")
    return p


def link_file(path, target, arguments):
    q = lambda s: "'" + s.replace("'", "''") + "'"
    return run("powershell", "-NoProfile", "-Command", f"$s=(New-Object -ComObject WScript.Shell).CreateShortcut({q(path)});$s.TargetPath={q(target)};$s.Arguments={q(arguments)};"
               f"$s.WorkingDirectory={q(HERE)};$s.Description='Clawd ({MARK.replace(chr(39), '')})';$s.Save()", **QUIET)


def launchers(login):
    p, python = places(), sys.executable
    if WINDOWS:
        text = f'@rem {MARK}\n@"{python}" "{APP}" %*\n'
    else:
        text = f'#!/bin/sh\n# {MARK}\nexec "{python}" "{APP}" "$@"\n'
    name = "clawd"
    if not write(p["command"], text, 0o755):         # you have another `clawd`: it stays
        name = "clawd-desktop"
        write(p["second"], text, 0o755)
    if WINDOWS:
        quiet = os.path.join(os.path.dirname(python), "pythonw.exe")
        link_file(p["menu"], quiet, f'"{APP}"')
        if login:
            link_file(p["login"], quiet, f'"{APP}" --start')
        elif os.path.exists(p["login"]):
            os.unlink(p["login"])
        return name
    if MAC:                                          # macOS gives the microphone to apps, and says why they ask
        inside = os.path.join(p["menu"], "Contents")
        write(os.path.join(inside, "Info.plist"), f"""<?xml version="1.0" encoding="UTF-8"?>
<!-- {MARK} -->
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>CFBundleIdentifier</key><string>io.github.clawd-desktop</string>
<key>CFBundleName</key><string>Clawd</string>
<key>CFBundleExecutable</key><string>Clawd</string>
<key>CFBundlePackageType</key><string>APPL</string>
<key>CFBundleShortVersionString</key><string>1.0</string>
<key>LSUIElement</key><true/>
<key>NSMicrophoneUsageDescription</key><string>So you can talk to Clawd. Your words are understood on this Mac.</string>
<key>NSAppleEventsUsageDescription</key><string>So Clawd can control your music and windows when you ask.</string>
</dict></plist>
""")
        write(os.path.join(inside, "MacOS", "Clawd"), text, 0o755)
        run("codesign", "--force", "-s", "-", p["menu"], stderr=subprocess.DEVNULL)
        if login:
            write(p["login"], f"""<?xml version="1.0" encoding="UTF-8"?>
<!-- {MARK} -->
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict><key>Label</key><string>io.github.clawd-desktop</string><key>RunAtLoad</key><true/>
<key>ProgramArguments</key><array><string>/usr/bin/open</string><string>-a</string><string>{p["menu"]}</string><string>--args</string><string>--start</string></array></dict></plist>
""")
        elif os.path.exists(p["login"]):
            os.unlink(p["login"])
        return name
    entry = f'[Desktop Entry]\n# {MARK}\nType=Application\nName=Clawd\nComment=A small crab who helps you with your computer\nExec="{python}" "{APP}"%s\nIcon={HERE}/ui/share/clawd.png\nTerminal=false\nCategories=Utility;\n'
    write(p["menu"], entry % "")
    if login:
        write(p["login"], entry % " --start")
    elif os.path.exists(p["login"]):
        os.unlink(p["login"])
    return name


def hyprland_hand():
    """Hyprland moves the pointer only through a small program of our own; it is built if the tools are here."""
    if not LINUX or not os.environ.get("HYPRLAND_INSTANCE_SIGNATURE"):
        return
    missing = [t for t in ("gcc", "wayland-scanner", "pkg-config") if not shutil.which(t)]
    if missing:
        return say(f"  Without {', '.join(missing)} Clawd cannot use the mouse on Hyprland. Everything else works.")
    import tempfile
    with tempfile.TemporaryDirectory() as work:
        for xml, name in (("wlr-virtual-pointer-unstable-v1.xml", "pointer"), ("virtual-keyboard-unstable-v1.xml", "keyboard")):
            for kind, end in (("client-header", ".h"), ("private-code", ".c")):
                run("wayland-scanner", kind, os.path.join(HERE, xml), os.path.join(work, name + end))
        flags = subprocess.run(["pkg-config", "--cflags", "--libs", "wayland-client", "xkbcommon"], capture_output=True, text=True).stdout.split()
        if not run("gcc", "-O2", "-I" + work, os.path.join(HERE, "hand.c"), work + "/pointer.c", work + "/keyboard.c", "-o", os.path.join(DATA, "hand"), *flags):
            say("  The mouse helper could not be built. Everything else works.")


# ---------------------------------------------------------------- all of it
def remove():
    say(f"This removes Clawd, his voice, his ears and his settings:\n  {DATA}")
    if ask("Remove him?", "yn", "y" if AUTO else "n") != "y":
        return
    run(sys.executable, APP, "--quit")
    for path in places().values():
        file = os.path.join(path, "Contents", "Info.plist") if path.endswith(".app") else path
        try:
            with open(file, encoding="utf-8", errors="replace") as f:
                ours = MARK in f.read() or path.endswith(".lnk")
        except OSError:
            continue
        if ours:
            shutil.rmtree(path) if os.path.isdir(path) else os.unlink(path)
    for name in ("models", "voice", "voice-model", "run", "empty", "app", "hand", "settings.json", "state.json", "clawd.log", *([] if WINDOWS else ["venv"])):
        path = os.path.join(DATA, name)
        shutil.rmtree(path, ignore_errors=True) if os.path.isdir(path) else os.path.exists(path) and os.unlink(path)
    say(f"Done. Still there, because other programs may use them: Ollama (`ollama rm {MODEL}` frees 3.3 GB), Claude Code and uv.")
    if WINDOWS:
        say(f"A running Python cannot remove itself: delete what is left of {DATA} when you like.")


def main():
    if "--remove" in sys.argv:
        return remove()
    say("\nClawd: a small crab who helps you with your computer.\n")
    say("Which brain should he have?")
    say("  l  Local    everything stays on this computer, works offline, free. 3.3 GB. Best with 8 GB or more of graphics or Apple memory.")
    say("  c  Claude   smarter. Uses your own Claude Code, signed in with your Pro or Max plan or an API account.")
    say("  b  Both     you switch in his settings.\n")
    brain = next((b for b in ("local", "claude", "both") if "--" + b in sys.argv), None) \
        or {"l": "local", "c": "claude", "b": "both"}[ask("Brain?", "lcb", "b" if program("claude") else "l")]
    kind = soft_voice(brain)
    if "--voice" in sys.argv:
        soft = kind and sys.argv[sys.argv.index("--voice") + 1:][:1] == ["soft"]
    elif os.path.exists(VOICE):
        soft = True
    else:
        soft = kind and ask(f"\nThis computer can run the soft, human voice (about {'7 GB' if kind == 'nvidia' else '3 GB'}). The light one is 0.1 GB. Soft?", "yn", "y") == "y"
    size = 0.6 + (3.3 if brain != "claude" else 0) + ((7 if kind == "nvidia" else 3) if soft else 0)
    say(f"\nAbout {size:.1f} GB, kept in {DATA}")
    if shutil.disk_usage(DATA).free < (size * 1.6 + 1) * 1e9:
        say("Careful: this disk may be too full for that.")
    if ask("Start?", "yn", "y") != "y":
        return say("Nothing was downloaded.")

    say("\nEars and voice")
    part("silero_vad.onnx", "noticing when you speak")
    part("ears", "understanding speech")
    part("kokoro", "the light voice")
    if soft:
        better_voice(kind)
    if voice_python() == sys.executable and not run(sys.executable, os.path.join(HERE, "voice_server.py"), "--test"):
        problems.append("The voice test failed. He still writes his answers")
    if brain != "claude":
        say("\nLocal brain")
        local_brain()
    if brain != "local":
        say("\nClaude")
        claude_brain()
    hyprland_hand()

    try:
        with open(SETTINGS, encoding="utf-8") as f:
            settings = json.load(f)
    except (OSError, ValueError):
        settings = {}
    settings["brain"] = "local" if brain == "local" else "fast" if brain == "claude" or settings.get("brain") != "local" else "local"
    with private(SETTINGS) as f:
        json.dump(settings, f, indent=1)
    name = launchers(ask("\nStart him when you sign in to this computer?", "yn", "n") == "y")

    say("\n" + ("Ready." if not problems else "Ready, except for:\n  - " + "\n  - ".join(problems)))
    if LINUX and os.environ.get("WAYLAND_DISPLAY"):
        say(f"Start him from your apps or with `{name}`. On Wayland, bind `{name}` to a key in your desktop's keyboard settings.")
    else:
        say(f"Start him from your apps or with `{name}`. Ctrl+Alt+C calls him." + (" (On a Mac: Control+Option+C.)" if MAC else ""))
    sys.exit(1 if problems and "--ci" in sys.argv else 0)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit("\nStopped. Run it again to go on where it ended.")
