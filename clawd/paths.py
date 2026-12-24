"""Where things are kept. Nothing is written anywhere else."""
import os, shutil, sys, threading

HOME = os.path.expanduser("~")
HERE = os.path.dirname(os.path.abspath(__file__))
LINUX, WINDOWS, MAC = sys.platform.startswith("linux"), sys.platform == "win32", sys.platform == "darwin"


def base():
    if os.environ.get("CLAWD_HOME"):
        return os.environ["CLAWD_HOME"]
    if WINDOWS:
        return os.path.join(os.environ.get("LOCALAPPDATA") or os.path.join(HOME, "AppData", "Local"), "ClawdDesktop")
    if MAC:
        return os.path.join(HOME, "Library", "Application Support", "ClawdDesktop")
    return os.path.join(os.environ.get("XDG_DATA_HOME") or os.path.join(HOME, ".local", "share"), "clawd-desktop")


DATA = base()
MODELS = os.path.join(DATA, "models")
RUN = os.path.join(DATA, "run")                  # only while Clawd runs
EMPTY = os.path.join(DATA, "empty")              # Claude Code runs in here, so it sees no project of yours
SETTINGS = os.environ.get("CLAWD_SETTINGS", os.path.join(DATA, "settings.json"))
STATE = os.path.join(DATA, "state.json")         # whether he stays on screen
LOG = os.path.join(DATA, "clawd.log")
LINK = os.path.join(RUN, "link.json")            # how a second `clawd` reaches the one that runs
EARS_PORT, VOICE_PORT, OLLAMA_PORT = 8198, 8199, 11445
QUIET = {"creationflags": 0x08000000} if WINDOWS else {}     # no console windows popping up

for d in (DATA, MODELS, RUN, EMPTY):
    os.makedirs(d, mode=0o700, exist_ok=True)


def private(path):
    """A file only you can read, opened for writing."""
    return open(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8")


def program(name):
    """Claude Code or Ollama, wherever their own installers put them. Apps started from an icon have a short PATH."""
    if WINDOWS:                                  # the .exe only: a .cmd cannot take a text of several lines
        found = [shutil.which(name + ".exe"), os.path.join(HOME, ".local", "bin", name + ".exe"),
                 os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs", name.capitalize(), name + ".exe")]
    else:
        found = [shutil.which(name), *(os.path.join(d, name) for d in (os.path.join(HOME, ".local/bin"), "/usr/local/bin", "/opt/homebrew/bin",
                                                                       "/Applications/Ollama.app/Contents/Resources"))]
    return next((p for p in found if p and os.path.exists(p)), None)


def voice_python():
    """The better voices need their own Python packages (clawd/setup.py puts them there)."""
    own = os.path.join(DATA, "voice", *(("Scripts", "python.exe") if WINDOWS else ("bin", "python")))
    return own if os.path.exists(own) else sys.executable


def end_with_parent(end=lambda: os._exit(0)):
    """Whoever started this keeps its input open. When that closes, even after a crash, this ends too."""
    def wait():
        try:
            while os.read(0, 1024):
                pass
        except OSError:
            pass
        end()
    if not os.environ.get("CLAWD_ALONE") or os.environ.get("CLAWD_APP_PID"):     # a test starts parts by hand
        threading.Thread(target=wait, daemon=True).start()
