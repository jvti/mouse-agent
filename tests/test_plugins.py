"""The plugins: the shipped ones load and are complete; the user's own are found, replace shipped
ones, can be switched off, and a broken one harms nobody. Then what each kind is used for: tools,
senses, and the speech services."""

import asyncio
import json
import logging
import os
import re
import sys
import tempfile
import threading
import types
from pathlib import Path

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "daemon"))

import life
import online_voice
import plugin
import prompts
import registry
import runtime
import tool_runner

logging.disable(logging.CRITICAL)
SHIPPED = ROOT / "daemon" / "plugins"
TMP = Path(tempfile.mkdtemp())
CONFIG, LIST = TMP / "config", TMP / "state" / "plugins.json"


def listed():
    return {entry["id"]: entry for entry in json.loads(LIST.read_text())["plugins"]}


def put(rel, text):
    path = CONFIG / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    os.utime(path, ns=(put.time, put.time))  # later than the last, however fast the test is
    put.time += 1_000_000


put.time = 10**18

# The shipped ones.
plugins = registry.Registry(SHIPPED, CONFIG, LIST)
files = [path for path in SHIPPED.glob("*/*") if path.suffix in (".py", ".json")]
assert not plugins.problems, plugins.problems
shipped = listed()
tool_files = [path.stem for path in files if path.parent.name not in registry.KINDS]
assert len(files) == len(shipped) and len(tool_files) == len(set(tool_files)), "one per file, one file per name"
for name, entry in shipped.items():
    assert re.search(r"[\u0600-\u06ff]", entry["title"]), f"{name} has no Persian title"
    assert entry["category"] in registry.CATEGORIES, name
assert {name for name, entry in shipped.items() if entry["core"]} == {"batch", "find_action", "run_action"}
# Tools that other code and the prompt call by name.
for sense in plugins.senses.values():
    for name in (*(name for names in sense.may.values() for name in names),
                 *(name for steps in sense.reflex.values() for name, _ in steps)):
        assert not shipped[name]["confirm"], f"{sense.name} runs {name} by itself"
for name in re.findall(r"\b(?:open|click|read|wait|list|job|window|run|find|close|set|clipboard)_[a-z_]+\b", prompts.SYSTEM_PROMPT):
    assert name in shipped or name == "list_windows", f"the prompt names {name}"

# The user's own.
WORDS = """
from plugin import Plugin


class Tool(Plugin):
    title = "شمردن"
    description = "Count words."
    schema = {"type": "object", "required": ["text"], "properties": {"text": {"type": "string"}}}

    def run(self, args):
        return len(args["text"].split())
"""
assert not plugins.refresh(), "nothing changed"
put("plugins/count_words.py", WORDS)
put("plugins/fun/coin.json", json.dumps({"title": "شیر یا خط", "description": "Flip a coin.", "command": "echo heads", "keywords": ["سکه"]}))
put("plugins/audio/volume_get.json", json.dumps({"description": "My volume.", "command": "echo 5"}))
put("plugins/broken.py", "this is not python")
put("plugins/no_tool.py", "X = 1")
put("plugins/exits.py", "import sys; sys.exit(3)")
put("plugins/Bad-Name.py", WORDS)
put("plugins/batch.py", WORDS)
put("plugins/list.json", "[]")
put("plugins/fun/face.js", "// an appearance plugin, not for the service")
put("actions/mine.json", json.dumps({"_comment": "x", "old_one": {"description": "From before.", "command": "echo old"}}))
assert plugins.refresh()
assert plugins.tools["count_words"].category == registry.MINE and plugins.tools["coin"].category == "fun"
assert plugins.tools["volume_get"].description == "My volume." and listed()["volume_get"]["own"]
assert "old_one" in plugins.tools and plugins.tools["batch"].core and plugins.actions.match("سکه بنداز") == ["coin"]
assert {path.name for path, _ in plugins.problems} == {"broken.py", "no_tool.py", "exits.py", "Bad-Name.py", "batch.py", "list.json"}
assert len(json.loads(LIST.read_text())["problems"]) == 6

# Switched off, and on again; the core stays.
put("plugins.json", json.dumps({"off": ["coin", "left_click", "batch", "gone"], "looks": {"face": "clouds"}}))
assert plugins.refresh() and plugins.off == {"coin", "left_click"} and not {"coin", "left_click"} & set(plugins.tools)
assert "coin" not in plugins.actions and "batch" in plugins.tools and listed()["coin"]["off"] and not listed()["batch"]["off"]
put("plugins.json", "not json")
assert plugins.refresh() and "coin" in plugins.tools, "a damaged file switches nothing off"

# Run by a model.
BOOM = WORDS.replace('return len(args["text"].split())', 'raise RuntimeError("boom")')
ASKS = WORDS.replace('    title = "شمردن"', '    title = "شمردن"\n    confirm = True\n    ask = "بشمارم؟"')
put("plugins/boom.py", BOOM)
put("plugins/asks.py", ASKS)
plugins.refresh()
runtime.PLUGINS = plugins
asked = []


async def confirm(_session, question, what):
    asked.append((question, what))


session = types.SimpleNamespace(desktop=None, accessibility=None, shell=None, cancel=threading.Event(), confirm=confirm, steps=0,
                                errors=0, lost=False, unseen=False, outputs={}, done=[])
tools = tool_runner.session_tools(session)
assert not {"remind", "self_upgrade"} & set(tools), "without what they need they are left out"


def run(name, args):
    result = asyncio.run(tool_runner.run_tool(session, types.SimpleNamespace(status=lambda _: None), tools, name, args))
    return result["content"][0]["text"]


assert run("count_words", {"text": "a b c"}) == "3" and not asked
assert run("coin", {}) == "heads" == run("run_action", {"name": "coin"}) and "coin" in run("find_action", {"query": "سکه"})
assert "broken" in run("boom", {"text": "x"}) and "boom" in run("boom", {"text": "x"})
assert run("asks", {"text": "x"}) == "1" and [question for question, _ in asked] == ["بشمارم؟"]
assert run("run_action", {"name": "count_words", "args": {"text": "a b"}}) == "2"  # small models call any tool this way
put("plugins.json", json.dumps({"off": ["coin"]}))
plugins.refresh()
assert "no action named" in run("run_action", {"name": "coin"}), "switched off in a conversation that is open"


# Senses: what they find becomes events; one that fails is left alone for a while and the rest go on.
put("plugins/senses/moon.py", """
from plugin import Sense as Base


class Sense(Base):
    title = "ماه"
    every = 60
    may = {"full": ["night_light"]}
    reflex = {"full": [("coin", {}), ("power_off", {})]}

    def look(self, now):
        return [{"kind": "full", "importance": 1, "text": "Full moon.", "say": "ماه کامله."}]
""")
put("plugins/senses/stone.py", "from plugin import Sense as Base\n\n\nclass Sense(Base):\n    def look(self, now):\n        boom\n")
put("plugins.json", json.dumps({"off": ["senses/downloads"]}))
plugins.refresh()
assert "downloads" not in plugins.senses and "moon" in plugins.senses and "moon" not in plugins.tools
ran = []
alive = life.Life(types.SimpleNamespace(bus=None, talk=[], busy=lambda: False), TMP / "life", plugins,
                  types.SimpleNamespace(run=lambda command, timeout: ran.append(command) or "OK"), None)
alive.active, alive.idle = False, 900
alive.plugins = types.SimpleNamespace(senses={name: plugins.senses[name] for name in ("moon", "stone")}, actions=plugins.actions)
events = alive._ask_senses(1000)
assert [event["text"] for event in events] == ["Full moon."] and events[0]["may"] == ["night_light"]
assert not alive._ask_senses(1030) and len(alive._ask_senses(1061)) == 1 and alive.looks_at["stone"] > 2000
alive.say = lambda *_, **__: None
alive._urgent(events[0])
assert ran == ["echo heads"], "what asks first never runs by itself"
alive.plugins.senses = {}
assert not alive._ask_senses(5000) and not alive.senses

# Speech services. Their key leaves the environment, where commands of a model would see it.
os.environ["PARROT_KEY"] = "s3cret"
put("plugins/ears/parrot.py", """
from plugin import Ear as Base


class Ear(Base):
    label, key, model = "Parrot", "PARROT_KEY", "p1"

    def hear(self, path, prompt, model):
        return f"  {self.secret()}   {model} "
""")
put("plugins/voices/hum.py", """
from plugin import Voice as Base


class Voice(Base):
    voices = [("low", "بم")]

    async def make(self, text, voice, model):
        if text == "fail":
            raise RuntimeError("no air")
        return f"{voice}:{text}".encode()
""")
plugins.refresh()
assert "PARROT_KEY" not in os.environ and {"gemini", "elevenlabs", "groq", "parrot"} == set(plugins.ears)
assert listed()["ears/parrot"]["key"] == "PARROT_KEY" and "s3cret" not in LIST.read_text()
import wave
with wave.open(str(TMP / "in.wav"), "wb") as w:
    w.setnchannels(1), w.setsampwidth(2), w.setframerate(16000), w.writeframes(bytes(32000))
assert online_voice.hear(plugins.ears["parrot"], TMP / "in.wav", "") == "s3cret p1"
assert online_voice.say(plugins.voices["hum"], "la", TMP / "out") and (TMP / "out").read_bytes() == b"low:la"
for call in (lambda: online_voice.say(plugins.voices["hum"], "fail", TMP / "out"),
             lambda: online_voice.hear(plugins.ears["groq"], TMP / "in.wav", "")):
    try:
        call()
    except online_voice.OnlineError as e:
        assert "no air" in str(e) or "API key" in str(e), e
    else:
        raise AssertionError("a failure has to be an OnlineError")
assert plugin.secret("PARROT_KEY") == "s3cret"
# Several keys: the next one takes over, and the error of the last says when the first is back.
import api_keys
plugin.set_secret("PARROT_KEY", "k1,k2")
heard, limits = [], {"k1": "2h0m0s"}


def hear(self, path, prompt, model):
    heard.append(self.secret())
    if heard[-1] in limits:
        raise online_voice.OnlineError(f"HTTP 429: retry in {limits[heard[-1]]}")
    return "ok"


plugins.ears["parrot"].hear = hear
listen = lambda: online_voice.hear(plugins.ears["parrot"], TMP / "in.wav", "")
assert listen() == "ok" and listen() == "ok" and heard == ["k1", "k2", "k2"]
limits["k2"] = "5h0m0s"
try:
    listen()
except online_voice.OnlineError as e:
    assert abs(e.rest - 2 * 3600) < 5 and "HTTP 429" in str(e)
else:
    raise AssertionError("no key left")
print("plugins: ok")
