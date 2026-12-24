#!/usr/bin/env bash
# Installs Clawd on Linux and macOS, for you only, without root. Options go to clawd/setup.py: --local --claude --both --yes
#   curl -fsSL https://raw.githubusercontent.com/shadow1477298/clawd/main/install.sh | bash
set -euo pipefail
repo="${CLAWD_REPO:-shadow1477298/clawd}"

if [ "$(uname)" = Darwin ]; then
  data="$HOME/Library/Application Support/ClawdDesktop"
  [ "$(sw_vers -productVersion | cut -d. -f1)" -ge 14 ] || { echo "Clawd needs macOS 14 or newer."; exit 1; }
else
  data="${XDG_DATA_HOME:-$HOME/.local/share}/clawd-desktop"
fi
data="${CLAWD_HOME:-$data}"

# Linux keeps these few libraries apart from Python packages
if [ "$(uname)" = Linux ]; then
  libs="$( (ldconfig -p || /sbin/ldconfig -p) 2>/dev/null || true)"
  need=""
  for l in libportaudio.so.2 libxcb-cursor.so.0 libEGL.so.1 libxkbcommon-x11.so.0 libxcb-shape.so.0 libxcb-icccm.so.4 libxcb-keysyms.so.1 libGL.so.1; do case "$libs" in *"$l"*) ;; *) need="$need $l";; esac; done
  if [ -n "$need" ]; then
    root=sudo; [ "$(id -u)" = 0 ] && root=""
    echo "Missing system libraries:$need"
    if command -v apt-get >/dev/null; then get="$root apt-get install -y libportaudio2 libxcb-cursor0 libegl1 libxkbcommon-x11-0 libxcb-icccm4 libxcb-keysyms1 libxcb-xkb1 libxcb-shape0 libxcb-randr0 libxcb-image0 libxcb-render-util0 libgl1 libdbus-1-3 libfontconfig1 libglib2.0-0"
    elif command -v dnf >/dev/null; then get="$root dnf install -y portaudio xcb-util-cursor libglvnd-egl libxkbcommon-x11 xcb-util-wm xcb-util-keysyms xcb-util-image xcb-util-renderutil libglvnd-glx"
    elif command -v pacman >/dev/null; then get="$root pacman -S --needed portaudio xcb-util-cursor libglvnd libxkbcommon-x11 xcb-util-wm xcb-util-keysyms xcb-util-image xcb-util-renderutil"
    elif command -v zypper >/dev/null; then get="$root zypper install -y libportaudio2 libxcb-cursor0 libglvnd libxkbcommon-x11-0 libxcb-shape0 libxcb-icccm4 libxcb-keysyms1 libxcb-image0 libxcb-render-util0"
    else get=""; fi
    if [ -n "$get" ]; then
      echo "This installs them: $get"
      answer=y
      case " $* " in *" --yes "*) ;; *) if [ -r /dev/tty ]; then read -r -p "Run it now? [Y/n] " answer </dev/tty || answer=n; fi;; esac
      case "$answer" in n*|N*) ;; *) $get || echo "That did not work. Going on; Clawd may not start without them.";; esac
    fi
  fi
fi

export PATH="$HOME/.local/bin:$PATH"
if ! command -v uv >/dev/null; then
  echo "Getting uv, which brings the right Python (https://docs.astral.sh/uv)"
  curl -fsSL https://astral.sh/uv/install.sh | sh
fi

mkdir -p "$data"
new="$(mktemp -d "$data/.new-XXXXXX")"
trap 'rm -rf "$new"' EXIT
here="$(cd "$(dirname "${BASH_SOURCE[0]:-/nowhere/x}")" 2>/dev/null && pwd || true)"
if [ -n "$here" ] && [ -f "$here/clawd/app.py" ]; then          # from a copy you downloaded
  cp -R "$here/clawd" "$here/requirements.txt" "$here/overrides.txt" "$here/LICENSE" "$new/"
else
  curl -fsSL "https://github.com/$repo/archive/refs/heads/main.tar.gz" | tar xz -C "$new" --strip-components=1
fi
[ -f "$new/clawd/app.py" ] || { echo "The download is not complete."; exit 1; }

echo "Python and Clawd's packages (about 0.5 GB)"
[ -x "$data/venv/bin/python" ] || uv venv -q --python 3.12 "$data/venv"
uv pip install -q --python "$data/venv/bin/python" --overrides "$new/overrides.txt" -r "$new/requirements.txt"
rm -rf "$data/app"
mv "$new" "$data/app"
trap - EXIT
chmod 700 "$data" "$data/app"

if [ ! -t 0 ] && [ -r /dev/tty ] && (: </dev/tty) 2>/dev/null; then exec </dev/tty; fi     # `curl | bash` took the keyboard
"$data/venv/bin/python" "$data/app/clawd/setup.py" "$@"
