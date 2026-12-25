"""telegram_api.py and plugins/telegram against a fake Telegram: names, replies, standing in, asking first."""
import asyncio
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "daemon"))
import telegram_api as T  # noqa: E402
import registry  # noqa: E402
from telethon.tl.types import Channel, User  # noqa: E402

T.STATE = Path(tempfile.mkdtemp()) / "telegram.json"
T.DEBOUNCE = 0

# ---- names
chats = [
    {"id": 1, "name": "Sara Moradi", "names": ["Sara Moradi", "Sara", "Moradi"], "kind": "private"},
    {"id": 2, "name": "علی رضایی", "names": ["علی رضایی", "علی", "رضایی"], "kind": "private"},
    {"id": 3, "name": "علی محمدی", "names": ["علی محمدی"], "kind": "private"},
    {"id": 4, "name": "گروه دانشگاه", "names": ["گروه دانشگاه"], "kind": "group"},
    {"id": 5, "name": "مامان", "names": ["مامان"], "kind": "private"},
]
assert T.pick(chats, ["سارا مرادی", "Sara Moradi"])["id"] == 1
assert T.pick(chats, ["علي رضايي"])["id"] == 2, "Arabic ya and kaf"
assert T.pick(chats, ["#4"])["id"] == 4
assert T.pick(chats, ["مامان"])["id"] == 5
for bad, why in ((["علی"], "several"), (["سارا"], "no Telegram chat")):
    try:
        T.pick(chats, bad)
        raise AssertionError(bad)
    except ValueError as e:
        assert why in str(e), e
print("names ok")

# ---- replies
assert T.parse_reply("SKIP") == ("", False, "")
assert T.parse_reply("سلام! الان سرم شلوغه\nTELL: علی می‌خواد زنگ بزنه") == ("سلام! الان سرم شلوغه", False, "علی می‌خواد زنگ بزنه")
assert T.parse_reply("«باشه، بعداً میام»\nVOICE") == ("باشه، بعداً میام", True, "")
assert T.parse_reply("پیام: خوبم") == ("خوبم", False, "")
print("replies ok")


# ---- a fake Telegram
def msg(i, chat, text, out=False, voice=False):
    return SimpleNamespace(id=i, chat_id=chat, message=text, out=out, voice=voice, video_note=None, sticker=None,
                           gif=None, photo=None, video=None, audio=None, document=None, geo=None, contact=None,
                           poll=None, action=None, sender=None, file=SimpleNamespace(duration=3),
                           date=datetime.now(timezone.utc))


class Action:
    async def __aenter__(self): return self
    async def __aexit__(self, *a): return False


class Client:
    def __init__(self):
        self.users = {2: User(id=2, first_name="علی", last_name="رضایی", contact=True),
                      7: User(id=7, first_name="Spam", contact=False),
                      9: User(id=9, first_name="Bot", bot=True, contact=True),
                      4: Channel(id=4, title="گروه دانشگاه", megagroup=True, photo=None, date=None)}
        self.history = {2: [msg(10, 2, "سلام کجایی؟"), msg(11, 2, "امشب میای؟")]}
        self.sent, self.read, self.next = [], [], 100

    def is_connected(self): return True
    async def get_entity(self, i): return self.users[i]
    def action(self, *a): return Action()

    async def iter_messages(self, entity, limit):
        for m in reversed(self.history.get(entity.id, [])[-limit:]):
            yield m

    async def send_message(self, chat, text, link_preview=False):
        self.next += 1
        m = msg(self.next, chat, text, out=True)
        self.history.setdefault(chat, []).append(m)
        self.sent.append((chat, text))
        return m

    async def send_read_acknowledge(self, entity, max_id):
        self.read.append((entity.id, max_id))


written = []


def write(prompt, text):
    written.append((prompt, text))
    return answer[0]


answer = ["الان سرم شلوغه، بعداً خبرت می‌کنم 🙏\nTELL: علی می‌پرسه امشب میای یا نه"]
tg = T.get(SimpleNamespace(write=write, voice=None))
tg.client, tg.me = Client(), User(id=1, first_name="Reza")
tg.ensure = lambda: True
tg.dialogs = [{**c, "unread": 0, "contact": True, "muted": False, "last_out": False, "top": 0} for c in chats]
tg.dialogs_at = time.monotonic()
tg._load_dialogs = lambda limit=300: asyncio.sleep(0, tg.dialogs)


def run(coro):
    return asyncio.run_coroutine_threadsafe(coro, tg.loop).result(10)


ali = tg.find("علی رضایی")
print(tg.stand_in_start([ali], False, [], "as_me", "بگو سر کارم", 0, "never"))
run(tg._answer(2))
prompt, text = written[-1]
assert "Write as Reza themself" in prompt and "بگو سر کارم" in prompt and "don't deny it" in prompt, prompt
assert "امشب میای؟" in text and "Reza's next message" in text
assert tg.client.sent == [(2, "الان سرم شلوغه، بعداً خبرت می‌کنم 🙏")], tg.client.sent
assert tg.client.read == [(2, 11)]
assert any(n["importance"] == 3 and "امشب" in n["say"] for n in tg.notes), tg.notes
assert "الان سرم شلوغه" in tg.stand_in_status()
print("stands in as the user ok")

# Answered already: nothing more.
n = len(tg.client.sent)
run(tg._answer(2))
assert len(tg.client.sent) == n
# A new message, but the user wrote in the chat themselves: Mouse Agent stays out.
tg.client.history[2].append(msg(12, 2, "پس چی شد؟"))
mine = msg(13, 2, "دارم میام", out=True)
mine.get_chat = lambda: asyncio.sleep(0, tg.client.users[2])
tg.client.history[2].append(mine)
run(tg._maybe_taken_over(tg.state["stand_in"], mine))
assert "2" in tg.state["stand_in"]["paused"]
tg.client.history[2].append(msg(14, 2, "اوکی"))
assert not tg._covers(tg.state["stand_in"], 2, tg.client.users[2])
print("the user takes over ok")

# Introducing, and everyone: strangers and bots are left alone.
tg.client.history[2].append(msg(15, 2, "سلام"))
tg.state["stand_in"]["paused"] = {}
print(tg.stand_in_start([], True, [], "introduce", "", 1, "auto"))
s = tg.state["stand_in"]
assert tg._covers(s, 2, tg.client.users[2]) and not tg._covers(s, 7, tg.client.users[7])
answer[0] = "سلام! من یارا هستم، دستیار رضا. الان نمی‌تونه جواب بده."
run(tg._answer(2))
assert "begin by saying" in written[-1][0] and 2 in s["introduced"], written[-1][0]
tg.client.history[2].append(msg(30, 2, "باشه ممنون"))
answer[0] = "SKIP"
n = len(tg.client.sent)
run(tg._answer(2))
assert "already said who you are" in written[-1][0] and len(tg.client.sent) == n
print("introduces itself once ok")

# Too many replies in an hour: it stops there and says so.
s["replies"] = [(2, time.time())] * T.PER_CHAT_HOUR
tg.client.history[2].append(msg(31, 2, "؟"))
answer[0] = "چی؟"
run(tg._answer(2))
assert len(tg.client.sent) == n and s["paused"].get("2", 0) > time.time()
print("rate limit ok")
print(tg.stand_in_stop())
assert tg.state["stand_in"] is None

# Over time, it ends by itself.
tg.stand_in_start([ali], False, [], "as_me", "", 0.1, "never")
tg.state["stand_in"]["until"] = time.time() - 1
assert tg._active() is None and any("تموم شد" in n["say"] for n in tg.notes)
print("ends at its time ok")

# ---- the plugins
plugins = registry.Registry(Path(__file__).resolve().parents[1] / "daemon" / "plugins")
for name in ("telegram_messages", "telegram_send", "telegram_send_voice", "telegram_stand_in"):
    assert name in plugins.tools, name
ctx = SimpleNamespace(life=SimpleNamespace(agent=tg.agent))
send = plugins.tools["telegram_send"](ctx)
assert send.always_ask and send.confirm
q, detail = send.approval({"chat": "Ali Rezaei", "spellings": ["علی رضایی"], "text": "سلام، ساعت ۸ میام"})
assert q == "این پیام رو تو تلگرام برای «علی رضایی» بفرستم؟" and detail == "سلام، ساعت ۸ میام", q
print(send.run({"chat": "Ali Rezaei", "spellings": ["علی رضایی"], "text": "سلام، ساعت ۸ میام"}))
assert tg.client.sent[-1] == (2, "سلام، ساعت ۸ میام")
# Approved for one name, found as another (the list changed meanwhile): not sent.
send.approval({"chat": "مامان", "text": "x"})
tg.dialogs[4]["name"] = "مامان جون"
try:
    send.run({"chat": "مامان", "text": "x"})
    raise AssertionError("sent to another name")
except ValueError as e:
    assert "nothing was sent" in str(e)
stand = plugins.tools["telegram_stand_in"](ctx)
q, detail = stand.approval({"action": "start", "chats": [{"name": "Sara Moradi"}], "mode": "introduce",
                            "instructions": "بگو فردا جواب میدم"})
assert "«Sara Moradi»" in q and "دستیار" in q and "بگو فردا جواب میدم" in detail, (q, detail)
assert stand.approval({"action": "stop"}) is None
print("plugins ok")

# ---- asking first, also for a typed command to Claude
import tool_runner  # noqa: E402
asked = []


async def asker(session, question, command):
    asked.append((question, command))
    from approvals import Refused
    return Refused("no", no=True)

session = SimpleNamespace(confirm=None, asker=asker, steps=0, cancel=SimpleNamespace(is_set=lambda: False))
shell = SimpleNamespace(status=lambda text: None)
tools = {"telegram_send": ("", {}, send)}
try:
    asyncio.run(tool_runner.execute(session, shell, tools, "telegram_send", {"chat": "علی رضایی", "text": "تست"}))
    raise AssertionError("ran without asking")
except Exception as e:
    assert type(e).__name__ == "Refused", e
assert asked and asked[0][1] == "تست" and tg.client.sent[-1] != (2, "تست")
print("asks first ok")
print("ALL OK")

# ---- settings a plugin declares itself
assert any(item.get("env") == "TELEGRAM_API_ID" for item in plugins.tools["telegram_messages"].settings)
for bad in ([{"kind": "text", "title": "x"}], [{"kind": "colour"}], "x"):
    try:
        registry._check_settings(bad)
        raise AssertionError(bad)
    except registry.PluginError:
        pass
assert T.account("nothing")["say"]
print("settings ok")

# ---- whose keys: the login's, else Telegram Desktop's public ones
T.SESSION_APP = Path(tempfile.mkdtemp()) / "app"
assert T.login_app(("", "")) == T.PUBLIC_APP and T.login_app(("123", "h")) == ("123", "h")
T.SESSION_APP.write_text("public")
assert T.login_app(("123", "h")) == T.PUBLIC_APP, "a login made with the public keys stays with them"
T.SESSION_APP.write_text("123")
assert T.login_app(("", "")) == (None, None), "made with the user's keys, which are gone"
print("keys ok")

# ---- voice messages: one fixed voice, a waveform, heard before they go, never sent twice
import math, struct, subprocess, wave  # noqa: E401,E402
asked_voice = []


def speak_request(op, text, path, voice=None):
    asked_voice.append(voice)
    with wave.open(path, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(22050)
        w.writeframes(b"".join(struct.pack("<h", int(9000 * math.sin(i / 9) * (i % 22050) / 22050)) for i in range(22050 * 2)))
    return {"ok": True}


played = []
real_popen = subprocess.Popen


def popen(argv, *a, **k):  # nothing is played on this computer's speakers
    if argv[0] == "pw-play":
        played.append(argv[1])
        return SimpleNamespace(poll=lambda: 0, terminate=lambda: None)
    return real_popen(argv, *a, **k)


T.subprocess.Popen = popen
tg.agent = SimpleNamespace(write=write, voice=SimpleNamespace(installed=lambda: True, _request=speak_request,
                                                              stop_speaking=lambda: None))
# By default Mouse Agent's own voice of the moment: this computer's (no Telegram voice asked for) or the online one.
T.speech_file(tg.agent, "سلام")
assert asked_voice[-1] is None, asked_voice
import online_voice  # noqa: E402
same_asked, real_say = [], online_voice.say
online_voice.say = lambda service, text, path, who=None, model=None: (same_asked.append((service, who)),
                                                                     speak_request("speak", text, str(path))["ok"])[1]
current = SimpleNamespace(file="wav", name="edge", label="Edge")
same_agent = SimpleNamespace(voice=SimpleNamespace(installed=lambda: True, _request=speak_request, online_tts=current))
T.speech_file(same_agent, "سلام")
assert same_asked == [(current, None)], same_asked
T.speech_file(same_agent, "سلام", local=True)
assert asked_voice[-1] is None and len(same_asked) == 1, "allowed: this computer's voice Mouse Agent reads with"
online_voice.say = real_say
print("Mouse Agent's current voice ok")
T.os.environ["MOUSE_AGENT_TELEGRAM_ENGINE"] = "local"
path, seconds, wave_bytes = T.speech_file(tg.agent, "سلام")
assert asked_voice[-1] == T.VOICE_DEFAULT and seconds == 2 and len(wave_bytes) == 63, (asked_voice, seconds, len(wave_bytes))
Path(path).unlink()
T.os.environ["MOUSE_AGENT_TELEGRAM_VOICE"] = "fa_IR-amir-medium"
T.speech_file(tg.agent, "سلام")
assert asked_voice[-1] == "fa_IR-amir-medium"
T.os.environ["MOUSE_AGENT_TELEGRAM_VOICE"] = "nonsense"
assert T.voice_name() == T.VOICE_DEFAULT
print("fixed voice and waveform ok")

ctx.life.agent = tg.agent
voice_tool = plugins.tools["telegram_send_voice"](ctx)
q, detail = voice_tool.approval({"chat": "علی رضایی", "text": "سلام  علی"})
assert "گوش کن" in q and detail == "سلام علی"
tg.previews[("سلام علی", False)]["done"].wait(30)
assert played, "heard before it is asked"
sent_voice = []


async def fake_send(chat_id, text=None, voice=None, stand_in=False):
    sent_voice.append(voice)
    return SimpleNamespace(id=1)

real_send, tg._send = tg._send, fake_send
heard = tg.previews[("سلام علی", False)]["made"]
voice_tool.run({"chat": "علی رضایی", "text": "سلام  علی"})
assert sent_voice[-1] == heard and not Path(heard[0]).exists(), "what was heard is what went, and the file is gone"
try:
    voice_tool.approval({"chat": "علی رضایی", "text": "ا" * (T.VOICE_TEXT_MAX + 1)})
    raise AssertionError("too long was asked")
except ValueError as e:
    assert "Split" in str(e)
print("heard first ok")

# Gemini chosen: its fixed voice; when it can't, nothing in another voice unless allowed.
import online_voice, runtime  # noqa: E401,E402
runtime.PLUGINS = SimpleNamespace(voices={"gemini": SimpleNamespace(file="wav")})
T.os.environ["MOUSE_AGENT_TELEGRAM_ENGINE"] = "gemini"
gemini_asked = []


def gemini_say(service, text, path, who=None, model=None):
    gemini_asked.append(who)
    if fail[0]:
        raise online_voice.OnlineError("HTTP 429: rate limit")
    return speak_request("speak", text, str(path))["ok"]

fail = [False]
online_voice.say = gemini_say
n = len(asked_voice)
T.speech_file(tg.agent, "سلام")
assert gemini_asked == [T.GEMINI_DEFAULT] and len(asked_voice) == n + 1 and asked_voice[-1] is None, "Gemini, not Piper"
fail[0] = True
try:
    T.speech_file(tg.agent, "سلام")
    raise AssertionError("another voice behind the user's back")
except T.NoOnlineVoice as e:
    assert "local=true" in str(e)
T.speech_file(tg.agent, "سلام", local=True)
assert asked_voice[-1] == T.VOICE_DEFAULT
voice_tool.approval({"chat": "علی رضایی", "text": "تست جمینی"})
tg.previews[("تست جمینی", False)]["done"].wait(30)
try:
    voice_tool.run({"chat": "علی رضایی", "text": "تست جمینی"})
    raise AssertionError("sent")
except T.NoOnlineVoice:
    pass
T.os.environ["MOUSE_AGENT_TELEGRAM_ENGINE"] = "local"
print("gemini or local ok")

# Too slow: asked whether it arrived, instead of sending again.
T.SEND_WAIT = 0.5
T.time.sleep = lambda s: None


async def stuck(*a, **k):
    await asyncio.sleep(60)

tg._send = stuck
arrivals = [SimpleNamespace(id=5)]


async def arrived(*a):
    return arrivals[0]

tg._arrived = arrived
assert "Sent" in tg.send_text(ali, "سلام")
arrivals[0] = False
try:
    tg.send_text(ali, "سلام")
    raise AssertionError("said sent")
except T.NotSent as e:
    assert "nothing was sent" in str(e)
print("not sent twice ok")
print("ALL OK")
