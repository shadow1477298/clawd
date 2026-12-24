<p align="center"><img src="docs/icon.png" width="120" alt=""></p>
<h1 align="center">Clawd</h1>
<p align="center"><b>A pixel crab who lives on your desktop, and can actually use your computer.</b><br>
Talk to him, type to him, or throw him across the screen.<br>
100% local with an open model, or with your own Claude Code.</p>
<p align="center">Linux · macOS · Windows · free and open source · <b>beta</b></p>
<p align="center"><a href="https://github.com/shadow1477298/clawd/actions/workflows/test.yml"><img src="https://github.com/shadow1477298/clawd/actions/workflows/test.yml/badge.svg" alt="tests"></a>
<a href="https://github.com/shadow1477298/clawd/actions/workflows/install.yml"><img src="https://github.com/shadow1477298/clawd/actions/workflows/install.yml/badge.svg" alt="install"></a>
<a href="LICENSE"><img src="https://img.shields.io/badge/licence-MIT-d97757" alt="MIT licence"></a></p>

![Clawd is picked up, thrown, lands on a window and jumps to the next one](docs/pet.gif)

He walks on your windows, rides along when you move one, and naps. Call him and he sees your screen, opens apps, finds files and answers:

![Clawd answers in his speech bubble](docs/talk.gif)

- **Private if you want it.** Hearing, voice and brain can all run on your computer. No account, no analytics, no wake word.
- **Asks before he changes anything.** You see exactly what he wants to do, and Escape twice stops him.
- **One command to install.** It downloads the models, connects them and checks that he answers.

## Install

**Linux and macOS**

```sh
curl -fsSL https://raw.githubusercontent.com/shadow1477298/clawd/main/install.sh | bash
```

**Windows 10 and 11** (PowerShell)

```powershell
irm https://raw.githubusercontent.com/shadow1477298/clawd/main/install.ps1 | iex
```

The installer asks which brain you want, says how big each download is, downloads and connects it, and checks that it answers.
It installs for you only and needs no administrator rights. On Linux it may offer to install a few system libraries with `sudo`.

Then start him from your apps menu, or run `clawd`. Call him with:

| | |
|---|---|
| Windows, Linux on X11 | **Ctrl+Alt+C** |
| macOS | **Control+Option+C** |
| Linux on Wayland | bind the command `clawd` to a key in your desktop's keyboard settings |
| anywhere | click him, or his icon in the tray |

## What he can do

| Say or type | |
|---|---|
| "Open the calculator" | starts, focuses and closes apps |
| "What's on my screen?" | looks at the screen and tells you |
| "Set a timer for ten minutes" | timers, time, battery, volume, brightness |
| "Next song" | controls the music that is playing |
| "Find the PDF I downloaded yesterday" | finds and reads files, runs commands |
| "Rename this layer to sky" | works in any app with mouse and keyboard |

- **He asks first.** Anything that changes, deletes or sends something waits for your yes. You see exactly what he wants to do.
- **Stop him any time.** Press Escape twice, say "stop", or press the stop button. Moving the mouse yourself makes him let go of it.
- **Talk over him** to interrupt or change direction.
- **Two voices**, Clara and Noah. Say "Hey Noah" or "Hey Clara" while he is open to switch.

![He asks before he deletes a file](docs/asks.png)

### He also just lives there

Turn on "On screen or away" and he stays: he walks along the bottom of the screen, climbs onto your windows, rides along when you move
one, and naps. Rub him, carry him, throw him. Right-click for his ball, a cookie, a dance or a backflip.

![His menu](docs/menu.png)

## Choose his brain

You choose when you install, and can switch later in his settings or with `clawd --setup`.

### Local: private, offline, free

The installer gets [Ollama](https://ollama.com) with its own installer, if you don't have it, and downloads the model. By hand it is:

```sh
ollama pull qwen3-vl:4b-instruct
```

After the downloads he works without internet. Best with 8 GB or more of graphics memory, or an Apple
silicon Mac with 16 GB. Without a graphics card he still works, but the first answer after a start can take a minute or more. A small model makes more mistakes than Claude, above all with the mouse.
Another Ollama model that can see and use tools: set `CLAWD_LOCAL_MODEL` to its name when you run the setup and when you start him.

### Claude: smarter

Clawd uses [Claude Code](https://code.claude.com/docs/en/setup), Anthropic's own program, as it is.

1. Install Claude Code. Clawd's installer offers this, or:
   ```sh
   curl -fsSL https://claude.ai/install.sh | bash      # Linux, macOS
   irm https://claude.ai/install.ps1 | iex             # Windows PowerShell
   ```
2. Run `claude` in a terminal and sign in with your **Pro or Max** plan, or a Claude Console account. The free plan does not include Claude Code.
3. Check it: `claude auth status` should say `"loggedIn": true`.
4. In Clawd's settings choose **Fast** (Claude Sonnet) or **Smart** (Claude Opus).

You sign in to Claude Code, never to Clawd. He does not see, ask for or store your password, token or key. What he asks counts toward
your plan's limits. If `ANTHROPIC_API_KEY` is set on your computer, Claude Code may use that key, and those requests are billed to it.

## What runs where

| Part | What it is | Size |
|---|---|---|
| Hearing | [Parakeet Unified](https://huggingface.co/nvidia/parakeet-unified-en-0.6b), on the processor. English only | 0.5 GB |
| Voice, soft | [Qwen3-TTS](https://huggingface.co/Qwen/Qwen3-TTS-12Hz-0.6B-Base), on an NVIDIA card or Apple silicon | 2 to 2.5 GB, and its packages |
| Voice, light | [Kokoro](https://huggingface.co/hexgrad/Kokoro-82M), on any processor. Sounds more like a machine | 0.1 GB |
| Local brain | [Qwen3-VL 4B](https://ollama.com/library/qwen3-vl) in Ollama | 3.3 GB |
| Claude brain | your Claude Code | |

The installer tries the soft voice if your computer looks able to run it, and keeps it only if it speaks fast enough.

## Privacy

- The microphone is on only while his bubble is open. There is no wake word and nothing listens in the background.
- Your voice is turned into text on your computer, whichever brain you use.
- **Local:** what you say and what he sees stays on your computer. Only what you ask him to do online goes out: a page he opens, or your
  place, sent to [wttr.in](https://wttr.in) for the weather, if you entered one in his settings.
- **Claude:** your words, the titles of open windows, what he reads for you, and the screen when he needs to look go to Anthropic through your Claude Code.
- No accounts, no analytics.

## What works where

| | Windows | macOS 14+ | Linux X11 | GNOME, KDE on Wayland | Hyprland |
|---|---|---|---|---|---|
| Talk, answers, files, commands, apps | yes | yes | yes | yes | yes |
| See the screen | yes | yes | yes | no | yes |
| Mouse, keyboard, windows | yes | yes | yes | no | experimental |
| Dances to music | no | no | with `cava` | with `cava` | with `cava` |

This is a beta. It was built and used on Linux. On Windows and macOS only the automatic tests run so far, and they cannot try a real microphone,
speakers or mouse. If something is wrong there, please [open an issue](https://github.com/shadow1477298/clawd/issues) with what `clawd --selftest` prints.

**macOS asks for permissions** under System Settings, Privacy & Security: *Microphone* so he can hear you, *Screen & System Audio Recording* so he
can look when you ask, *Accessibility* so he can use the mouse and keyboard. He works without the last two; he just can't do those things.

## Change or remove him

```sh
clawd --setup       # another brain or voice
clawd --selftest    # check that everything works here
clawd --remove      # take him off this computer
```

If you already had a command called `clawd`, his is `clawd-desktop`. Ollama and Claude Code are separate programs and stay.

## How it is built

`app.py` shows him (Qt, `ui/`) and starts `clawdd.py`, the engine. The engine hears through `ears.py`, thinks through `brain.py` (Claude Code or
Ollama), acts through `hands.py` and speaks through `voice.py`. Everything that differs between systems is in `desk.py`.

```sh
git clone https://github.com/shadow1477298/clawd && cd clawd
uv venv --python 3.12 && uv pip install --overrides overrides.txt -r requirements.txt
.venv/bin/python tests/test_clawd.py
```

## Licence

[MIT](LICENSE). The models and libraries keep their own licences: see [THIRD_PARTY.md](THIRD_PARTY.md).

Clawd is an unofficial community project. It is not made, endorsed or supported by Anthropic. Claude and Claude Code are Anthropic's.
