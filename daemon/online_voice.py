#!/usr/bin/env python3
"""Online speech, for who turns it on in the settings: the services are plugins, plugins/ears (speech
to text) and plugins/voices (text to speech); this runs them.

What is said then leaves this computer. Every failure raises OnlineError, and the daemon
offers to go on with the local models.

    online_voice.py say <voice service> <voice> <model, or -> <file> [en]   a sample of a voice (en: in English)
    online_voice.py check <ear service> [n]   whether speech to text works, with its (nth) key from env
"""

import asyncio
import logging
import os
import sys
import wave
from pathlib import Path

import httpx

import api_keys
from plugin import secrets, set_secret
from voice import LATIN, PERSIAN, SAMPLE, SAMPLE_EN, SYMBOLS

log = logging.getLogger("mouse-agent")

# Short, because someone is waiting and the local model can still do it.
TIMEOUT = httpx.Timeout(15, connect=5)
MIN_SECONDS = 0.3


class OnlineError(Exception):
    """The service didn't do it; the text says why."""

    rest = 0  # seconds until one of its keys is worth trying again, when all are over their limit


def post(url, **request):
    """For the ears: the JSON a service answers with."""
    try:
        response = httpx.post(url, timeout=TIMEOUT, **request)
    except (httpx.HTTPError, ValueError) as e:  # ValueError: a key that can't be in a header
        raise OnlineError(type(e).__name__) from None
    if response.status_code != 200:
        raise OnlineError(f"HTTP {response.status_code}: {' '.join(response.text.split())[:300]}")
    try:
        return response.json()
    except ValueError:
        raise OnlineError("the reply isn't JSON") from None


def _with_keys(service, model, work):
    """work(an instance of the plugin), again with the next key while one is refused."""
    keys = secrets(service.key) if getattr(service, "key", None) else []
    over_limit = None
    for key in api_keys.to_try(keys, model):
        one = service()
        one.using = key
        try:
            result = work(one)
        except Exception as e:  # the service's or the plugin's
            error = OnlineError(f"{service.name}: {_why(e)}")
            if not key or not api_keys.refused(error):
                raise error from None
            api_keys.rest(key, model, error)
            log.info("%s refused a key", service.name)
            if api_keys.LIMIT.search(str(error)):
                over_limit = error
        else:
            if key:
                api_keys.worked(key, model)
            return result
    error = over_limit or error
    error.rest = min(api_keys.resting(key, model) for key in keys)
    raise error


def hear(ear, path, prompt):
    """The words in a WAV file, by one of the Ear plugins."""
    with wave.open(str(path)) as w:
        if w.getnframes() / w.getframerate() < MIN_SECONDS:
            return ""
    model = os.environ.get("MOUSE_AGENT_STT_MODEL", "").strip() or ear.model
    return " ".join((_with_keys(ear, model, lambda one: one.hear(path, prompt, model)) or "").split())


def say(voice, text, path, who=None, model=None):
    """Reads text into an audio file, by one of the Voice plugins. Returns whether there was anything to read."""
    text = " ".join(SYMBOLS.sub(" ", text).split())
    if not text:
        return False

    def chosen(setting, offered):
        return os.environ.get(setting or "", "").strip() or next((value for value, _ in offered), None)
    # Long replies take longer to make; a stuck connection shouldn't.
    limit = 12 + len(text) / 50
    if not who and voice.voices_en and english(text):
        who = os.environ.get(voice.voice_setting_en or "", "").strip() or english_default(voice.voices_en)
    who = who or chosen(voice.voice_setting, voice.voices)
    model = model or chosen(voice.model_setting, voice.models)

    def make(one):
        try:
            return asyncio.run(asyncio.wait_for(one.make(text, who, model), limit))
        except TimeoutError:
            raise OnlineError(f"no speech after {limit:.0f} s") from None
    audio = _with_keys(voice, model, make)
    if not audio:
        raise OnlineError(f"{voice.name}: no audio came back")
    # Replaced whole, so a player still reading the last one isn't disturbed.
    part = Path(f"{path}.{os.getpid()}.part")
    part.write_bytes(audio)
    part.replace(path)
    return True


def english(text):
    """Whether a reply is English rather than Persian, so an English voice reads it."""
    return len(LATIN.findall(text)) > len(PERSIAN.findall(text))


def english_default(voices):
    """The first English voice of Mouse Agent's gender (settings.GENDER), else the first."""
    word = {"male": "(مرد", "female": "(زن"}.get(os.environ.get("MOUSE_AGENT_GENDER", "").strip().lower())
    return next((id for id, label in voices if word and word in label), voices[0][0])


def _why(e):
    return str(e) if isinstance(e, OnlineError) else f"{type(e).__name__}: {str(e)[:200]}"


def _read_env(config_dir, *names):
    """Takes these from the settings file as it is now, for a try before the service restarts."""
    config = config_dir / "env"
    for line in config.read_text().splitlines() if config.exists() else []:
        name, _, value = line.partition("=")
        if name in names:
            value = value.strip().strip("\"'")
            os.environ[name] = value
            set_secret(name, value)


def _check(ear, config_dir, number=None):
    """Has the service hear a recorded sample, with the key as it is in env now."""
    _read_env(config_dir, ear.key, "MOUSE_AGENT_STT_MODEL")
    if number:  # this one alone, so another key can't hide that it doesn't work
        keys = secrets(ear.key)
        if not 0 < number <= len(keys):
            raise OnlineError(f"no key number {number}")
        set_secret(ear.key, keys[number - 1])
    samples = sorted((Path(__file__).resolve().parent / "voice-models" / "piper").glob("fa_*.sample.wav"))
    if not samples:
        raise OnlineError("no voice sample to try with; run install.sh")
    return hear(ear, samples[0], "Transcribe the speech exactly, in Persian script. Output only the transcript.")


def main(args):
    import registry
    from settings import CONFIG_DIR
    plugins = registry.installed(CONFIG_DIR)
    try:
        if len(args) in (5, 6) and args[0] == "say" and args[1] in plugins.voices:
            voice = plugins.voices[args[1]]
            _read_env(CONFIG_DIR, voice.key)
            say(voice, SAMPLE_EN if args[5:] == ["en"] else SAMPLE, args[4], args[2], None if args[3] == "-" else args[3])
        elif len(args) in (2, 3) and args[0] == "check" and args[1] in plugins.ears and "".join(args[2:]).isdigit() == (len(args) == 3):
            print(_check(plugins.ears[args[1]], CONFIG_DIR, *map(int, args[2:])))
        else:
            return __doc__
    except OnlineError as e:
        print(e)
        return 1


if __name__ == "__main__":
    import online_voice  # the same module the plugins import, not this __main__ copy of it
    sys.exit(online_voice.main(sys.argv[1:]))
