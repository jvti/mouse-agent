"""Hearing and speaking, and the badge for models being loaded."""

import atexit
import contextlib
import itertools
import json
import logging
import os
import re
import signal
import subprocess
import threading
import time
import wave
from pathlib import Path

from gi.repository import GLib

import api_keys
import online_voice
import runtime
from offline import in_words
from prompts import STT_PROMPT
from settings import NAME, SPEAK, STT, TTS, UI_LANGUAGE, VOICE_SEND
from i18n import tr

log = logging.getLogger("mouse-agent")

# Speech, run locally by voice.py in its own venv (install.sh sets both up), or online by
# online_voice.py when the user chose so; then the local one steps in when that fails.
APP_DIR = Path(__file__).resolve().parent
VOICE_PYTHON = APP_DIR / "voice-venv" / "bin" / "python"
VOICE_MODELS = APP_DIR / "voice-models"  # a link to the project's deps/voice
VOICE_IDLE = 600  # seconds; then the worker exits and gives its memory back
# After "too many requests" the online voice isn't tried again for this long (s), or until the
# service says (api_keys.py).
QUOTA_REST = 60
PERSIAN_DIGITS = str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")


class Loading:
    """Tells the user which local models are being loaded, until they are ready."""

    def __init__(self, shell):
        self.shell = shell
        self.lock = threading.Lock()
        self.names = []

    @contextlib.contextmanager
    def show(self, name):
        self._change(self.names.append, name)
        ok = False
        try:
            yield
            ok = True
        finally:
            self._change(self.names.remove, name, tr("✓ {name} آماده است", name=tr(name)) if ok else tr("⚠ {name} بار نشد", name=tr(name)))

    def _change(self, change, name, last=""):
        with self.lock:
            change(name)
            busy = bool(self.names)
            text = tr("در حال بار کردن {names}…", names=tr(" و ").join(tr(n) for n in self.names)) if busy else last
            try:
                self.shell.call("SetLoading", "(sb)", (text, not busy), timeout_ms=3000)
            except GLib.Error as e:  # an extension from before this; log out and in
                log.info("can't show the loading (%s)", e.message)
                if busy:
                    notify(text)


def notify(text):
    """A desktop notification; it stays in the list when the user looked away."""
    try:
        subprocess.run(["notify-send", "-a", NAME, NAME, text], timeout=5, check=False)
    except (OSError, subprocess.TimeoutExpired):
        pass


class Voice:
    """Records while space is held, turns speech into text, and reads replies aloud."""

    # What a request to the worker needs loaded, and what the user is told it is.
    PARTS = {"load": "مدل شنیدن (Whisper)", "transcribe": "مدل شنیدن (Whisper)",
             "load_voice": "صدای محلی", "speak": "صدای محلی"}

    def __init__(self, shell, loading):
        self.shell = shell
        self.loading = loading
        self.loaded = set()  # PARTS the running worker has loaded
        self.folder = Path(os.environ.get("XDG_RUNTIME_DIR", "/tmp")) / "mouse-agent"
        self.lock = threading.Lock()  # one request to the worker at a time
        self.session = None  # whose box is being talked to
        self.speaking_for = None  # whose reply is read, or None: Mouse Agent's own words
        self.files = itertools.count()  # recordings and speech take turns over a few files
        self.heard_path = None  # the recording being made
        self.worker = None
        self.last_used = 0.0
        self.recorder = None
        self.player = None
        self.pick_stt = lambda: None  # Agent._pick_stt: the chat model's ears, or None for Whisper
        self.offline = set()  # Agent.offline: what the user let go on locally
        # Agent._offer_offline(part, error) -> True: go on locally, False: don't, None: can't ask
        self.offer_offline = lambda part, error: None
        self.needs_whisper = lambda: False  # Agent._needs_whisper
        self.turn = 0  # goes up when speaking has to stop, also for speech still being made
        self.trouble = ""  # why the last reply wasn't read aloud, in Persian; "" when it was
        self.told = None  # (box, trouble) the user was last told about
        self.quota_error, self.quota_until = None, 0.0  # the online voice's used-up quota, and when it is back
        self.quota_back = ""  # that time on the clock, for the user
        threading.Thread(target=self._reap_idle, daemon=True).start()
        atexit.register(self.close)

    def installed(self):
        return VOICE_PYTHON.exists() and (VOICE_MODELS / "whisper").is_dir()

    def _request(self, **request):
        with self.lock:
            self.last_used = time.monotonic()
            if self.worker is None or self.worker.poll() is not None:
                # cuDNN from deps/voice/cuda and cuBLAS from Ollama's copy, for the GPU.
                deps = VOICE_MODELS.resolve().parent
                libs = [VOICE_MODELS / "cuda", deps / "ollama" / "lib" / "ollama" / "cuda_v12"]
                env = dict(os.environ, LD_LIBRARY_PATH=":".join(
                    [str(p) for p in libs if p.is_dir()] + [os.environ.get("LD_LIBRARY_PATH", "")]))
                self.worker = subprocess.Popen(
                    [str(VOICE_PYTHON), str(APP_DIR / "voice.py"), "serve", str(VOICE_MODELS)],
                    stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, cwd=APP_DIR, env=env)
                self.loaded.clear()
            part = self.PARTS[request["op"]]
            with contextlib.nullcontext() if part in self.loaded else self.loading.show(part):
                self.worker.stdin.write(json.dumps(request, ensure_ascii=False) + "\n")
                self.worker.stdin.flush()
                line = self.worker.stdout.readline()
                self.last_used = time.monotonic()
                if not line:
                    raise OSError("the speech worker stopped; see journalctl --user -u mouse-agent")
                reply = json.loads(line)
                if "error" in reply:
                    raise OSError(reply["error"])
                self.loaded.add(part)
        return reply

    @property
    def online_stt(self):
        """The Ear plugin that hears, or None for this computer."""
        return None if "stt" in self.offline else runtime.PLUGINS.ears.get(STT)

    @property
    def online_tts(self):
        """The Voice plugin that reads, or None for this computer."""
        return None if "tts" in self.offline else runtime.PLUGINS.voices.get(TTS)

    def load_whisper(self):
        self._request(op="load")

    def free_whisper(self):
        """Gives Whisper's memory back."""
        if self.PARTS["load"] not in self.loaded:
            return
        with self.lock:
            if self.worker and self.worker.poll() is None:
                self.worker.stdin.close()
                self.worker.wait()
            self.worker = None
            self.loaded.clear()
        log.info("whisper left memory")

    def _reap_idle(self):
        while True:
            time.sleep(60)
            if self.PARTS["load"] in self.loaded and self.needs_whisper():
                continue  # it is the one that hears now; the next word shouldn't wait for it
            with self.lock:
                if self.worker and self.worker.poll() is None and \
                        time.monotonic() - self.last_used > VOICE_IDLE:
                    self.worker.stdin.close()
                    self.worker.wait()
                    self.worker = None
                    self.loaded.clear()

    def _result(self, session, text, error=""):
        try:
            session.shell.call("VoiceResult", "(ssb)", (text, error, VOICE_SEND and bool(text)))
        except GLib.Error as e:
            log.warning("VoiceResult failed: %s", e.message)

    def _file(self, name, kind):
        """A few names in turn: with several boxes one can still be in use when the next begins."""
        return self.folder / f"{name}-{next(self.files) % 4}.{kind}"

    def start(self, session):
        self.stop_speaking()
        self.stop_recording()
        self.session = session
        if not self.online_stt and not self.pick_stt() and not self.installed():
            self._result(session, "", "Voice isn't installed; run install.sh again.")
            return
        self.folder.mkdir(mode=0o700, exist_ok=True)
        self.heard_path = self._file("voice-in", "wav")
        # PipeWire, so the same on Wayland and X11. 16 kHz mono is what Whisper reads.
        self.recorder = subprocess.Popen(
            ["pw-record", "--rate", "16000", "--channels", "1", "--format", "s16",
             str(self.heard_path)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        # Load the models while the user is still talking.
        threading.Thread(target=self._preload, daemon=True).start()

    def _preload(self):
        try:
            if not self.online_stt and self.pick_stt() is None and self.installed():
                self.load_whisper()
            if SPEAK != "never" and not self.online_tts and self.installed():
                self._request(op="load_voice")
        except OSError as e:
            log.warning("loading speech failed: %s", e)

    def stop_recording(self):
        """Stops a recording; returns whether there was one."""
        recorder, self.recorder = self.recorder, None
        if recorder is None:
            return False
        recorder.send_signal(signal.SIGINT)  # lets pw-record finish the file
        try:
            recorder.wait(3)
        except subprocess.TimeoutExpired:
            recorder.kill()
            recorder.wait()
        return True

    def finish(self):
        """Ends the recording and puts its text in the box. Returns whether there was text."""
        session, path = self.session, self.heard_path
        if not self.stop_recording():
            return False
        ear = self.online_stt
        if ear:
            start = time.monotonic()
            try:
                text = online_voice.hear(ear, path, STT_PROMPT)
            except (online_voice.OnlineError, OSError, EOFError, wave.Error) as e:
                log.warning("online speech to text failed: %s", e)
                if self.offer_offline("stt", e, session) is False:
                    self._result(session, "", tr("باشه. سرویس شنیدن جواب نداد؛ می‌توانی بنویسی."))
                    return False
            else:
                log.info("heard by %s in %.1fs", ear.name, time.monotonic() - start)
                self._result(session, text, "" if text else "I didn't catch that.")
                return bool(text)
        model_stt = self.pick_stt()
        if model_stt:
            start = time.monotonic()
            try:
                text = model_stt(path)
            except Exception as e:
                log.warning("speech to text by the model failed: %s", e)
                self._result(session, "", str(e)[:200])
                return False
            log.info("heard by the model in %.1fs", time.monotonic() - start)
            self._result(session, text, "" if text else "I didn't catch that.")
            return bool(text)
        try:
            reply = self._request(op="transcribe", path=str(path))
        except (OSError, ValueError) as e:
            log.warning("speech to text failed: %s", e)
            self._result(session, "", str(e)[:200])
            return False
        log.info("heard %s", {k: v for k, v in reply.items() if k != "text"})
        text = reply.get("text", "")
        self._result(session, text, "" if text else "I didn't catch that.")
        return bool(text)

    def _make_speech(self, text, urgent, session):
        """Text as an audio file, or None when there is nothing to read or nobody to read it."""
        self.folder.mkdir(mode=0o700, exist_ok=True)
        voice = self.online_tts
        if voice:
            # A used-up quota isn't asked again with each reply.
            error = self.quota_error if time.monotonic() < self.quota_until else None
            if error is None:
                path = self._file("voice-out", voice.file)
                start = time.monotonic()
                try:
                    made = online_voice.say(voice, text, path)
                except online_voice.OnlineError as e:
                    log.warning("online text to speech failed: %s", e)
                    error = e
                    self._note_quota(e)
                else:
                    log.info("speech by %s in %.1fs", voice.name, time.monotonic() - start)
                    self.trouble = ""
                    return path if made else None
            # An urgent warning is read at once, by whoever can.
            if not urgent and self.offer_offline("tts", error, session) is False:
                until = tr(" بعد از ساعت {time} دوباره امتحانش می‌کنم.", time=self.quota_back) if self.quota_error is error else ""
                self._tell(session, in_words(voice.label or voice.name, error, until))
                return None
        path = self._file("voice-out", "wav")
        made = self._request(op="speak", text=text, path=str(path)).get("ok")
        self.trouble = ""
        return path if made else None

    def _note_quota(self, error):
        """A used-up quota: the online voice rests until the service says, or QUOTA_REST."""
        if not api_keys.LIMIT.search(str(error)):
            return
        rest = error.rest or api_keys.retry_in(error) or QUOTA_REST  # error.rest: of the first key that is back
        self.quota_error, self.quota_until = error, time.monotonic() + rest
        self.quota_back = time.strftime("%H:%M", time.localtime(time.time() + rest))
        if UI_LANGUAGE == "fa":
            self.quota_back = self.quota_back.translate(PERSIAN_DIGITS)
        log.info("the online voice rests for %.0f min", rest / 60)

    def _tell(self, session, why):
        """Says why replies aren't read aloud: once a box, and to the model with the next message."""
        self.trouble = why
        if self.told != (session, why):
            self.told = (session, why)
            notify(tr("🔇 جوابم با صدا خوانده نشد. {why}", why=why))

    def speak(self, text, urgent=False, session=None):
        turn = self.turn
        self.speaking_for = session
        try:
            path = self._make_speech(text, urgent, session)
            # Making it can take seconds; by now the user may be talking or have closed the box.
            if path and turn == self.turn:
                self.stop_speaking()
                self.player = player = subprocess.Popen(["pw-play", str(path)], stdout=subprocess.DEVNULL,
                                                        stderr=subprocess.DEVNULL)
                self._mood("speaking")  # the orb pulses while Mouse Agent talks
                player.wait()
                if self.player is player or self.player is None:
                    self._mood("idle")
        except (OSError, ValueError) as e:
            log.warning("text to speech failed: %s", e)
            self._tell(session, tr("صدای خود این کامپیوتر هم کار نکرد."))

    def _mood(self, mood):
        try:
            self.shell.call("SetMood", "(s)", (mood,), timeout_ms=2000)
        except GLib.Error:
            pass  # an extension from before moods

    def stop_speaking(self):
        self.turn += 1
        player, self.player = self.player, None
        if player and player.poll() is None:
            player.terminate()

    def close(self):
        self.stop_recording()
        self.stop_speaking()
        if self.worker and self.worker.poll() is None:
            self.worker.kill()
