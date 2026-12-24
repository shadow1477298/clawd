"""Clawd's engine: listens, thinks, acts and speaks. You see him as a little crab with a speech bubble (app.py and ui/).

Starts when you call him and ends by itself after ten quiet minutes, so it costs nothing while unused.
"""
import asyncio, html, json, os, re, shutil, signal, subprocess, sys, time

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
from brain import Claude, Local, Tools
from ears import NOISE, Ears, out, plain
from paths import EARS_PORT, HERE, LINUX, QUIET, SETTINGS, STATE, VOICE_PORT, WINDOWS, end_with_parent, voice_python
import desk
from voice import Voice
if desk.this().name == "Hyprland":
    from hands import Hands
else:
    from hands_any import Hands

PORT, TOKEN = int(os.environ.get("CLAWD_PORT", 0)), os.environ.get("CLAWD_TOKEN", "")      # where app.py listens
os.environ.pop("CLAWD_TOKEN", None)              # not for the commands he runs
CHOICES = {"brain": ("fast", "smart", "local"), "voice": (True, False), "asks": ("matters", "never"), "follow": (True, False), "pointer": ("fast", "watch"), "speaker": ("clara", "noah")}
IDLE = 600


def rich(text):
    """Plain or lightly marked text -> the little markup the bubble shows."""
    text = html.escape(text.strip())
    text = re.sub(r"\[([^\]]+)\]\((https?://[^)\s]+)\)", r'<a href="\2">\1</a>', text)
    text = re.sub(r'(?<!["\w>])(https?://[^\s<]+[^\s<.,;:!?)])', r'<a href="\1">\1</a>', text)
    text = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", text)
    text = re.sub(r"^\s*[-*•]\s+", "• ", re.sub(r"^#+\s*", "", text, flags=re.M), flags=re.M)
    return text.replace("`", "").replace("\n", "<br>")


class Clawd:
    def __init__(self):
        self.settings = {k: v[0] for k, v in CHOICES.items()}
        try:
            with open(SETTINGS, encoding="utf-8") as f:
                self.settings.update({k: v for k, v in json.load(f).items() if v in CHOICES.get(k, ()) or k == "place" and isinstance(v, str)})
        except (OSError, ValueError, TypeError):
            pass
        self.link = None
        self.open, self.mode = False, "input"          # input, working, reply, done, paused
        self.partial = self.step = self.answer = self.said = self.error = ""
        self.review, self.review_id = None, 0
        self.reading = False                           # the pointer is on his bubble
        self.turn, self.hide, self.missed, self.history = None, None, [], []
        self.used = time.monotonic()
        self.silence, self.waking, self.helpers = None, asyncio.Lock(), {}
        self.sent_view = None
        self.hands = Hands(self.settings, self.ask_person, self.note, self.draw, lambda x, y: self.send(type="at", x=x, y=y))
        self.hands.remind = lambda seconds, label: self.send(type="timer", seconds=seconds, label=label)
        self.tools = Tools(self.hands, self.took_over, self.told, self.ready)
        self.sure = asyncio.Event()                     # off while it only guesses that you finished speaking
        self.guess, self.told_turn = "", None
        self.voice = Voice(lambda: self.ears.sink)
        self.voice.name = self.settings["speaker"]
        self.ears = Ears(lambda v: self.send(type="level", value=round(v, 2)), self.heard_part, self.guessed, self.heard, lambda: self.voice.saying if self.voice.talking or time.monotonic() - self.spoke < 1 else "")
        self.spoke = 0
        self.brain = None

    # ---- the app, which draws him
    def send(self, **message):
        if self.link and not self.link.is_closing():
            self.link.write(json.dumps(message).encode() + b"\n")

    def show(self):
        view = dict(type="view", open=self.open, mode=self.mode, hearing=self.ears.on, partial=self.partial, step=self.step, said=self.said,
                    reply=rich(self.answer), error=self.error, speaking=self.voice.talking, settings=self.settings)
        if view != self.sent_view:
            self.sent_view = json.loads(json.dumps(view))
            self.send(**view)
            asyncio.create_task(self.keep_awake())

    async def keep_awake(self):
        """Bluetooth headphones sleep between sounds and swallow the first word, so play silence while Clawd is open."""
        async with self.waking:
            want = LINUX and shutil.which("pacat") and self.open and self.settings["voice"] and not os.environ.get("CLAWD_SINK")
            running = self.silence is not None and self.silence.returncode is None
            if want and not running and (await out("pactl", "get-default-sink")).startswith("bluez"):
                with open("/dev/zero", "rb") as zero:
                    self.silence = await asyncio.create_subprocess_exec(
                        "pacat", "--playback", "--raw", "--format=s16le", "--rate=48000", "--channels=2", "--latency-msec=200",
                        "--client-name=Clawd", stdin=zero, stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL)
            elif not want and running:
                self.silence.kill()

    async def connect(self):
        while True:
            try:
                reader, self.link = await asyncio.open_connection("127.0.0.1", PORT, limit=2 ** 20)
                self.send(token=TOKEN, role="engine")
            except OSError:
                await asyncio.sleep(0.3)
                continue
            self.sent_view, self.reading = None, False
            self.show()
            while line := await reader.readline():
                try:
                    m = json.loads(line)
                    self.receive(m.get("type"), m)
                except (ValueError, TypeError, KeyError):
                    pass
            self.link = None                           # the app is ending, or lost this for a moment
            if self.review:
                self.review.set_result(False) if not self.review.done() else None
            await asyncio.sleep(0.3)

    def receive(self, kind, m):
        self.used = time.monotonic()
        value = m.get("value")
        if kind == "screen": desk.this().screen(*(m[k] for k in ("x", "y", "width", "height", "scale")))
        elif kind == "open": self.show_up()
        elif kind == "toggle":
            if not self.open: self.show_up()
            elif self.mode == "working": self.stop()
            else: self.close()
        elif kind == "typing": self.typing()
        elif kind == "reading": self.reading = value is True
        elif kind == "submit" and str(value).strip(): self.submit(str(value).strip())
        elif kind == "talk": self.listen()
        elif kind == "quiet": self.voice.stop(); self.show()
        elif kind == "stop": self.stop()
        elif kind == "close": self.close()
        elif kind == "carry": self.submit("Carry on with what you were doing. I moved things, so look at the screen first.")
        elif kind == "answer" and self.review and m.get("id") == self.review_id and not self.review.done():
            self.review.set_result(value is True)
            if value == "stop": self.stop()
        elif kind == "link" and re.match(r"https?://", str(value)): asyncio.create_task(self.hands.do_open(value))
        elif kind == "set" and value in CHOICES.get(m.get("key"), ()): self.set(m["key"], value)

    def set(self, key, value):
        self.settings[key] = value
        self.save()
        if key == "brain":
            self.choose_brain()
        elif key == "voice":
            if value:
                asyncio.create_task(self.heavy_services("start"))
                asyncio.create_task(self.voice.warm())
            else:
                self.voice.stop()
        elif key == "speaker":                         # let the new voice introduce itself
            self.voice.stop()
            self.voice.name = value
            if self.settings["voice"]:
                self.voice.say("Hi, I'm Clawd. This is how I sound now.")
                self.voice.finish()
        self.show()

    def save(self):
        os.makedirs(os.path.dirname(SETTINGS), exist_ok=True)
        with open(SETTINGS + ".new", "w", encoding="utf-8") as f:
            json.dump(self.settings, f, indent=2)
        os.replace(SETTINGS + ".new", SETTINGS)

    def answer_as(self, name):
        """Clawd answers in the voice from the settings. Clara or Noah, called by name, answers until he folds away."""
        if name == "clawd":
            self.voice.name = self.settings["speaker"]
        elif name in CHOICES["speaker"]:
            self.voice.name = name

    def choose_brain(self):
        if self.turn and not self.turn.done():
            self.stop()
        if self.brain:
            self.brain.close()
        kind = self.settings["brain"]
        self.brain = Local(self.tools) if kind == "local" else Claude({"fast": "sonnet", "smart": "opus"}[kind], self.tools)
        self.brain.used = False
        self.hands.grid = self.brain.grid
        asyncio.create_task(self.brain.warm())

    # ---- opening, listening, closing
    def stays_on_screen(self):
        """Whether Clawd is kept on screen (pet mode). Heavy helpers only stay loaded then."""
        try:
            with open(STATE) as f:
                return bool(json.load(f).get("stays", True))
        except (OSError, ValueError, TypeError, AttributeError):
            return True

    async def heavy_services(self, action):
        """Start or stop the speech-to-text and text-to-speech helpers."""
        if os.environ.get("CLAWD_ALONE"):
            return                                     # a test runs its own
        for name, python, port in (("ears_server.py", sys.executable, EARS_PORT), ("voice_server.py", voice_python(), VOICE_PORT)):
            old = self.helpers.get(name)
            runs = old is not None and old.poll() is None
            if action == "stop" and runs:
                old.terminate()
            elif action == "start" and name == "voice_server.py" and not self.settings["voice"]:
                pass                                   # it is large, and he keeps quiet
            elif action == "start" and not runs:       # its input stays open as long as this runs, so it ends with this
                self.helpers[name] = subprocess.Popen([python, "-u", os.path.join(HERE, name), str(port)], stdin=subprocess.PIPE, **QUIET)

    def show_up(self):
        self.open, self.error, self.partial = True, "", ""
        if self.mode != "working":
            self.mode, self.answer, self.said = "input", "", ""
        asyncio.create_task(self.heavy_services("start"))      # nothing happens if they already run
        self.listen()

    def listen(self):
        self.voice.stop()
        self.ears.start()
        self.ears.last_heard = time.monotonic()
        self.later(12)
        self.show()

    def typing(self):
        self.later(0)
        self.partial = ""
        asyncio.create_task(self.deaf())

    async def deaf(self):
        await self.ears.stop()
        self.show()

    def close(self):
        self.voice.stop()
        self.answer_as("clawd")
        self.later(0)
        if self.turn and not self.turn.done():
            self.stop()
        self.open, self.mode, self.partial, self.answer, self.error = False, "input", "", "", ""
        asyncio.create_task(self.deaf())
        if not self.stays_on_screen():
            asyncio.create_task(self.heavy_services("stop"))
        self.show()

    def later(self, seconds):
        """Fold away (or stop listening) when nothing was said for a while."""
        if self.hide:
            self.hide.cancel()
        self.hide = asyncio.create_task(self.fold(seconds)) if seconds else None

    async def fold(self, seconds):
        while True:
            await asyncio.sleep(0.4)
            thinking = self.turn and not self.turn.done() and self.told_turn is not self.turn
            if self.voice.talking or self.ears.speaking or self.review or self.reading or thinking:
                self.ears.last_heard = time.monotonic()
            elif time.monotonic() - self.ears.last_heard > seconds:
                break
        self.hide = None
        if self.mode == "paused":
            self.partial = ""
            await self.deaf()                          # it waits for "Carry on"
        else:
            self.close()

    # ---- hearing
    def heard_part(self, text):
        if self.voice.talking:                         # talking over it; a cough or a word made up from noise is not
            words = plain(text)
            if not self.QUIET.fullmatch(" ".join(words)) and (len(words) < 2 or " ".join(words) in NOISE) and words not in (["wait"], ["no"], ["noah"], ["clara"], ["clawd"], ["claude"]):
                return
            self.voice.stop()
        self.answer_as(self.who(text))
        self.partial = self.clean(text)
        self.show()

    def guessed(self, text):
        """It sounds as if the sentence is over. Think already, but show, say and do nothing until that is certain."""
        busy = self.turn and not self.turn.done() and not self.guess
        if self.review or busy or self.voice.talking or text == self.guess or self.settings["brain"] == "local":
            return
        asked = self.clean(text)
        if not asked:
            return
        if self.QUIET.fullmatch(re.sub(r"[^\w ]", "", asked.lower()).strip()) or self.simple(asked):
            return                                     # these are immediate anyway
        self.drop_guess()
        self.guess, old = text, self.turn
        self.sure.clear()
        self.turn = asyncio.create_task(self.work(asked, old if old and not old.done() else None, True, (self.mode, self.answer, self.said), guess=True))

    def drop_guess(self):
        """You went on speaking: forget the guess."""
        if self.guess:
            self.guess = ""
            turn = self.turn
            if turn and not turn.done():
                self.tools.cancel()
                asyncio.create_task(self.brain.interrupt())

    async def ready(self):
        await self.sure.wait()

    @staticmethod
    def clean(text):
        """Without "Hey Clawd", "Hey Clara" or "Hey Noah" in front. Nothing is left when it was only called."""
        return Clawd.CALL.sub("", text)

    # with "hey" also what the ears make of the names; without it only the name and a comma or the end
    CALL = re.compile(r"^\W*(?:(?:hey|hi|ok|okay)\W+(?:(noah|noa|nora|norah|nova)|(clara|klara|clare|claire|carla|kara|cara)|(clawd|claude|claud|clawed|clod|klaud|klawd))|(?:(noah)|(clara)|(clawd|claude))(?=\s*(?:[,.!?…]|$)))\b(?!['’])\W*", re.I)

    @staticmethod
    def who(text):
        m = Clawd.CALL.match(text)
        return m and ("noah" if m[1] or m[4] else "clara" if m[2] or m[5] else "clawd")

    QUIET = re.compile(r"(please )?(stop|cancel|never mind|nevermind|stop it|be quiet|shut up|enough|thats all|that is all|quiet)( please| thanks| thank you| noah| clara| clawd| claude)?")

    def heard(self, text):
        self.used, self.partial = time.monotonic(), ""
        self.answer_as(self.who(text))
        words = re.sub(r"[^\w ]", "", self.clean(text).lower()).strip()
        if not words:                                  # only called: go on listening
            self.voice.stop()
            self.ears.last_heard = time.monotonic()
            return self.show()
        if self.review and not self.review.done():
            if re.fullmatch(r"(yes|yeah|yep|sure|go ahead|do it|yes please|yes do it|send it|confirm)", words):
                self.review.set_result(True)
            elif re.match(r"(no|nope|dont|do not|cancel|stop|wait)\b", words):
                self.review.set_result(False)
            return
        if self.QUIET.fullmatch(words):
            return self.stop() if self.mode == "working" else self.close()
        if self.guess and re.sub(r"\W", "", self.guess.lower()) == re.sub(r"\W", "", text.lower()) and self.turn:
            self.guess = ""                            # it was right: show, say and do what is ready
            self.open, self.error, self.said = True, "", self.clean(text)
            self.mode, self.step, self.answer = "working", "Thinking", ""
            if not self.settings["follow"]:
                asyncio.create_task(self.deaf())
            self.later(9)
            self.show()
            self.sure.set()
            return
        self.submit(self.clean(text), spoken=True)

    # ---- one request
    def submit(self, text, spoken=False):
        guessing = bool(self.guess)
        self.drop_guess()
        old, busy = self.turn, bool(self.turn and not self.turn.done())
        told = guessing or self.turn is not None and self.told_turn is self.turn
        self.voice.stop()
        self.open, self.error, self.partial = True, "", ""
        before = (self.mode, self.answer, self.said)
        self.mode, self.said, self.step, self.answer = "working", text, "Changing course" if busy and not told else "Thinking", ""
        if not self.settings["follow"]:
            asyncio.create_task(self.deaf())
        self.ears.last_heard = time.monotonic()
        self.later(9)
        self.turn = asyncio.create_task(self.work(text, old if busy else None, spoken, before, told=told))
        self.sure.set()
        self.show()

    async def work(self, text, old, spoken, before, told=False, guess=False):
        me = asyncio.current_task()
        mine = lambda: self.turn is me
        start = time.monotonic()
        if old and (told or guess):
            await asyncio.gather(old, return_exceptions=True)      # only its goodbye is left
        elif old:
            self.tools.cancel()
            await self.brain.interrupt()
            await asyncio.gather(old, return_exceptions=True)
            text = f"(I said this while you were still working: \"{text}\". Change what you are doing to fit and carry on. If it was not meant for you, just carry on.)"
        if not mine():
            return
        self.hands.stopped = False
        try:
            quick = None if guess or old and not told else await self.instant(text)
            if quick is not None:
                answer, aloud = quick
                self.missed.append(f"(Done directly: \"{text}\" -> {answer})")
                self.finish(answer, aloud)
                return
            message = [f"[{await self.hands.context()}]"]
            if not self.brain.used and self.history:
                message.append("[Earlier in this conversation:\n" + "\n".join(self.history[-10:]) + "]")
            message += self.missed + [text]
            self.missed, self.brain.used = [], True
            held = ""

            def on_text(piece):
                nonlocal held
                if not mine() or self.told_turn is me:
                    return
                held += piece
                if not self.sure.is_set():
                    return
                if "<ignore>".startswith(held.strip()[:8]):      # maybe not meant for Clawd; wait a moment
                    return
                fresh, self.answer = held[len(self.answer):], held
                self.mode = "reply"
                if self.settings["voice"]:
                    self.voice.feed(fresh)
                self.show()

            def on_tool(name):
                nonlocal held
                if not mine() or not self.sure.is_set() or self.told_turn is me:
                    held = ""
                    return
                held, self.answer, self.mode = "", "", "working"
                if name == "WebSearch":
                    self.step = "Searching the web"
                self.show()

            if guess:                                  # the moment it is certain, everything held back comes out
                async def release():
                    await self.sure.wait()
                    if mine():
                        if held:
                            on_text("")
                releasing = asyncio.create_task(release())
            ok, answer = await self.brain.ask("\n\n".join(message), on_text, on_tool)
            if guess and ok is not None:
                await self.sure.wait()
                await releasing
            elif guess:
                releasing.cancel()
            print(f"{self.settings['brain']} {time.monotonic() - start:.1f}s {'stopped' if ok is None else 'ok' if ok else 'problem'}", flush=True)
            if not mine() or ok is None or self.told_turn is me:
                return
            if not ok:
                self.brain.used = False
                self.error, self.mode = answer, "reply"
                self.show()
                return
            if answer.strip().startswith("<ignore>") or not answer.strip():
                self.mode, self.answer, self.said = before if before[0] != "working" else ("done", "", "")
                self.show()
                return
            self.history += [f"Person: {text[:300]}", f"You: {answer[:300]}"]
            self.answer = answer
            self.finish(answer, None)
        except asyncio.CancelledError:
            raise
        except Exception as e:                          # say it instead of hanging
            print("problem:", type(e).__name__, e, flush=True)
            if mine():
                self.error, self.mode = "Something went wrong. Try again.", "reply"
                self.show()

    def told(self, say):
        """The step worked and completes the request: say so now, without asking the AI again."""
        if not self.turn or self.turn.done() or self.told_turn is self.turn:
            return False
        self.told_turn = self.turn
        self.history += [f"Person: {self.said[:300]}", f"You: {say[:300]}"]
        self.finish(say, True)
        return True

    def finish(self, answer, aloud):
        self.answer = answer
        self.mode = "done" if len(answer) <= 60 and "\n" not in answer else "reply"
        if self.settings["voice"] and aloud is not False:
            if aloud:
                self.voice.say(answer)
            self.voice.finish()
            asyncio.create_task(self.after_voice())
        self.ears.last_heard = time.monotonic()
        # a few seconds after his last word; what he doesn't say aloud needs time to be read
        spoken = self.settings["voice"] and aloud is not False
        self.later(5 if spoken or self.ears.on else 3 if self.mode == "done" else min(30, 5 + len(answer) / 15))
        self.show()

    async def after_voice(self):
        await self.voice.done()
        self.spoke = self.ears.last_heard = time.monotonic()
        self.show()

    def simple(self, text):
        t = re.sub(r"[^\w%+ ]", "", text.lower()).strip()
        return bool(re.fullmatch(r"(please )?((pause|play|resume|next|skip|previous|mute|unmute|louder|quieter|open|launch|start)( \S+){0,3}|(set |turn |put )?(the |it )?(volume|brightness|sound|music|up|down)( \S+){0,4}|(go to|switch to) workspace \d+|what time is it|whats the time)", t))

    async def instant(self, text):
        """Everyday commands that need no thinking. (answer, aloud) or None."""
        t = re.sub(r"[^\w%+ ]", "", text.lower()).strip()
        t = re.sub(r"^(please|can you|could you|would you) ", "", re.sub(r" (please|for me|now)$", "", t))
        m = lambda p: re.fullmatch(p, t)
        media = self.hands.do_media
        if m(r"(pause|stop)( the| this)? (music|song|video)|pause"): await media("pause"); return "Paused", False
        if m(r"(play|resume|continue)( the)?( music| song)?|unpause"):
            r = await media("play"); return (r, True) if r.startswith("Nothing") else ("Playing", False)
        if m(r"(next|skip)( the| this)?( song| track| one)?"): r = await media("next"); return r.split(": ", 2)[-1], False
        if m(r"(previous|last)( song| track)|go back a (song|track)"): r = await media("previous"); return r.split(": ", 2)[-1], False
        if m(r"mute( the)?( sound| volume| music)?"): await media("mute"); return "Muted", False
        if m(r"unmute( the)?( sound| volume| music)?"): await media("unmute"); return "Sound on", False
        if m(r"(turn |put )?(the |it )?(volume |sound |music )?up( a bit| a little)?|louder") and t != "up": await media("volume", "+10"); return "Louder", False
        if m(r"(turn |put )?(the |it )?(volume |sound |music )?down( a bit| a little)?|quieter|lower the volume") and t != "down": await media("volume", "-10"); return "Quieter", False
        if g := m(r"(?:set |turn |put )?(?:the )?(volume|brightness)(?: up| down)? (?:to |at )?(\d{1,3}) ?(?:%|percent)?"):
            await media(g[1], g[2]); return f"{g[1].capitalize()} {min(100, int(g[2]))}%", False
        if g := m(r"(?:go to|switch to|open) workspace (\d{1,2})"): await self.hands.do_window("goto", workspace=int(g[1])); return f"Workspace {g[1]}", False
        if m(r"(what time is it|whats the time|what is the time|time)"): return time.strftime("It’s %H:%M."), True
        if g := m(r"(?:open|launch|start)(?: up)? (.+)"):
            app = await asyncio.to_thread(self.hands.match_app, g[1], True)
            if app:
                r = await self.hands.do_open(app[0])
                if "rror" in r[:8]: return r, True
                return f"Opening {app[0]}", False
        return None

    def stop(self):
        self.voice.stop()
        self.guess = ""
        turn, self.turn = self.turn, None
        self.tools.cancel()
        self.draw([], 0)
        if self.review and not self.review.done():
            self.review.set_result(False)
        if turn and not turn.done():
            asyncio.create_task(self.brain.interrupt())
            self.mode, self.answer = "done", "Stopped"
            self.later(2)
        self.show()

    def took_over(self):
        turn, self.turn = self.turn, None
        self.voice.stop()
        self.tools.cancel()
        if turn and not turn.done():
            asyncio.create_task(self.brain.interrupt())
        self.mode, self.answer = "paused", "You took over"
        self.later(20)
        self.show()

    # ---- what the tools need from the person or the app
    def note(self, name, args):
        a = {k: str(v) for k, v in args.items()}
        self.step = {"open": f"Opening {a.get('what', '')}", "window": f"{a.get('action', '').capitalize()} {a.get('which', 'window')}", "media": "Music and sound",
                     "screen": "Looking", "act": a.get("doing") or "Working", "draw": "Showing you", "wait_for_change": "Waiting",
                     "command": a.get("why") or "Running a command", "timer": "Setting a timer"}.get(name, "Working")[:80]
        self.mode = "working"
        self.show()

    def draw(self, marks, seconds):
        self.send(type="draw", marks=marks, seconds=seconds)

    async def ask_person(self, question):
        if not self.link:
            return False
        self.review_id += 1
        self.review = asyncio.get_running_loop().create_future()
        self.send(type="review", id=self.review_id, **question)
        if self.settings["voice"]:
            self.voice.say("Shall I go ahead?")
            self.voice.finish()
        try:
            return await asyncio.wait_for(self.review, 120)
        except asyncio.TimeoutError:
            return False
        finally:
            self.review = None
            self.send(type="review", id=None)

    # ---- life
    async def forecast(self):
        while True:
            await self.hands.learn_weather()
            await asyncio.sleep(3600 if self.hands.weather else 300)

    async def main(self):
        await self.tools.start()
        if self.stays_on_screen():
            asyncio.create_task(self.heavy_services("start"))
        self.choose_brain()
        asyncio.create_task(self.voice.warm())
        asyncio.create_task(asyncio.to_thread(self.hands.find_apps))
        link = asyncio.create_task(self.connect())
        weather = asyncio.create_task(self.forecast())
        done = asyncio.Event()
        for s in (signal.SIGTERM, signal.SIGINT):
            if not WINDOWS:
                asyncio.get_running_loop().add_signal_handler(s, done.set)
        end_with_parent(lambda loop=asyncio.get_running_loop(): (loop.call_soon_threadsafe(done.set), time.sleep(6), os._exit(1)))
        if "--open" in sys.argv:
            self.show_up()
        while not done.is_set():
            if self.open:
                self.used = time.monotonic()
            elif time.monotonic() - self.used > IDLE:
                break
            try:
                await asyncio.wait_for(done.wait(), 5)
            except asyncio.TimeoutError:
                pass
        await asyncio.sleep(0.05)
        link.cancel()
        weather.cancel()
        self.voice.stop()
        if self.silence and self.silence.returncode is None:
            self.silence.kill()
        await self.ears.stop()
        self.brain.close()
        self.hands.close()
        await self.heavy_services("stop")
        for f in (self.tools.config,):
            if os.path.exists(f):
                os.unlink(f)


if __name__ == "__main__":
    asyncio.run(Clawd().main())
