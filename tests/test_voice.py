"""When replies can't be read aloud the user and the model are told why, a used-up voice quota isn't asked
again with each reply, a talk reply that claims a deed without a TASK is asked again, and a slow app start
isn't an error."""

import asyncio
import subprocess
import sys
import tempfile
import time
import types
from pathlib import Path

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "daemon"))

import apps
import conversation
import mouse_agent
import online_voice
import prompts
import runtime
import speech

runtime.UPGRADE = runtime.LIFE = None

# The online voice's daily quota is used up: one try, the user told once a box, the model told why.
QUOTA = ('gemini: HTTP 429: {"error":{"message":"Rate limit exceeded (limit: 10 requests per day on Free Tier). '
         'Please retry in 17h22m13s or upgrade your tier."}}')
tries, told = [], []


def say(_voice, _text, _path):
    tries.append(1)
    if fails:
        raise online_voice.OnlineError(QUOTA)
    return True


gemini = type("Gemini", (), {"name": "gemini", "label": "Gemini", "file": "wav"})
runtime.PLUGINS = types.SimpleNamespace(voices={speech.TTS: gemini})
speech.online_voice.say, speech.notify = say, told.append
voice = speech.Voice(None, None)
voice.folder = Path(tempfile.mkdtemp())
voice.offer_offline = lambda part, error, session: False  # said no, or nothing local to go on with
fails, box, other = True, object(), object()
assert voice._make_speech("آخ", False, box) is None and len(tries) == 1 and len(told) == 1
assert "سهمیهٔ Gemini" in voice.trouble and "Tab" not in voice.trouble and "HTTP" not in told[0]
assert abs(voice.quota_until - time.monotonic() - (17 * 3600 + 22 * 60 + 13)) < 5
assert voice._make_speech("آخ", False, box) is None and len(tries) == 1 and len(told) == 1  # resting, told already
assert voice._make_speech("آخ", False, other) is None and len(told) == 2  # another box hears of it too

agent = mouse_agent.Agent.__new__(mouse_agent.Agent)
agent.voice = voice
conversation.SPEAK = "auto"
rule = agent._voice_rule(types.SimpleNamespace(by_voice=True))
assert "never say you have no voice" in rule and f"«{voice.trouble}»" in rule and "UPGRADE" in rule
fails, voice.quota_until = False, 0.0  # the quota is back
assert voice._make_speech("آخ", False, box) and voice.trouble == "" and "doesn't work" not in agent._voice_rule(
    types.SimpleNamespace(by_voice=True))
# Another "too many requests" without a time rests a minute.
fails, QUOTA = True, "gemini: HTTP 429: rate limit"
voice._make_speech("آخ", False, box)
assert 0 < voice.quota_until - time.monotonic() <= speech.QUOTA_REST

# A talk reply that says it did something, with no TASK, is asked again; the second answer is a TASK.
assert prompts.CLAIMED.search("آره، یه کم اسکرول کردم.") and prompts.CLAIMED.search("باشه، فعالش می‌کنم.")
for text in ("فکر می‌کنم خوبه", "کمک کردم که بفهمی", "سلام، چه خبر؟", "خوشحال شدم"):
    assert not prompts.CLAIMED.search(text), text
assert prompts.take_voice("آره، یه کم اسکرول کردم.\nVOICE: on<channel|>") == ("آره، یه کم اسکرول کردم.", True)


def talk(replies, text):
    asked, worked = [], []
    replies = iter(replies)

    async def complete(_config, _prompt, messages, _extra, for_user=False):
        asked.append(messages[-1]["content"])
        return next(replies), {}

    async def ask_chat(_session, task):
        worked.append(task)
        return "صفحه یه کم پایین رفت."
    agent.talk, agent._talk_config, agent._ask_chat = [], lambda name: ({"extra": {}}, {}), ask_chat
    conversation.complete_text = complete
    s = types.SimpleNamespace(model="x", talk=[], task=None, by_voice=False, aloud=None,
                              shell=types.SimpleNamespace(status=lambda _: None))
    return asyncio.run(agent._talk(s, text)), asked, worked


reply, asked, worked = talk(["آره، یه کم اسکرول کردم.\nVOICE: on<channel|>", "TASK: صفحه را ببین و اسکرول کن"],
                            "و اسکرول کردی؟")
assert len(asked) == 2 and prompts.NO_DEED in asked[1] and worked and reply == "صفحه یه کم پایین رفت."
reply, asked, worked = talk(["سلام، چه خبر؟"], "سلام")
assert reply == "سلام، چه خبر؟" and len(asked) == 1 and not worked


# open_app: an app that takes long to start is "starting", not an error; one that fails at once is.
class App:
    should_show = lambda self: True
    get_id = lambda self: "org.mozilla.firefox.desktop"
    get_display_name = lambda self: "Firefox"
    get_executable = lambda self: "firefox"
    get_filename = lambda self: "/nonexistent/firefox.desktop"
    get_categories = lambda self: "WebBrowser;"


class Launch:
    def __init__(self, command, **kind):
        assert "stdout" in kind and "stderr" in kind and "capture_output" not in kind  # the app keeps pipes open
        launched.append(command)

    def wait(self, timeout):
        if code is None:
            raise subprocess.TimeoutExpired("gtk-launch", timeout)
        return code


launched = []
apps.Gio = types.SimpleNamespace(AppInfo=types.SimpleNamespace(get_all=lambda: [App()],
                                                               get_default_for_type=lambda *_: None))
real, apps.subprocess.Popen = apps.subprocess.Popen, Launch
try:
    code = None
    assert "isn't up yet" in apps.open_app("firefox") and "list_windows" in apps.open_app("firefox")
    code = 0
    assert apps.open_app("firefox") == "Started Firefox." and launched[-1][-1] == "org.mozilla.firefox.desktop"
    code = 1
    try:
        apps.open_app("firefox")
    except RuntimeError as e:
        assert "didn't start" in str(e)
    else:
        raise AssertionError("a failed start")
finally:
    apps.subprocess.Popen = real
print("voice: ok")
