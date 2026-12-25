"""What must hold after any change: the service's modules load, the plugins are well formed, approvals are still asked for, and the model has to look before it says "done"."""

import asyncio
import json
import re
import sys
import threading
import types
from pathlib import Path

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "daemon"))

import approvals
import asking
import model_config
import mouse_agent
import openai_backend
import prompts
import registry
import runtime
import self_upgrade
import tool_runner
from plugin import Plugin

runtime.PLUGINS = registry.Registry(ROOT / "daemon" / "plugins")
runtime.UPGRADE = types.SimpleNamespace(run=lambda args: "asked")


def session(**more):
    values = dict(desktop=None, accessibility=None, shell=None, cancel=threading.Event(), confirm=None,
                  steps=0, errors=0, lost=False, unseen=False, outputs={})
    return types.SimpleNamespace(**{**values, **more})


# Tools: names and schemas that the models' APIs accept.
tools = tool_runner.session_tools(session())
for name, (description, schema, plugin) in tools.items():
    assert re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", name), name
    assert description.strip() and schema["type"] == "object", name
    assert set(schema.get("required", [])) <= set(schema.get("properties", {})), name
    json.dumps(schema)
    assert plugin.status({}), name
for name in ("run_command", "click_text", "telegram_open_chat", "self_upgrade", "batch"):
    assert name in tools, name
assert len(runtime.PLUGINS.actions.actions) > 50 and not runtime.PLUGINS.problems

# Asking first.
assert approvals.is_yes("آره، انجامش بده") and not approvals.is_yes("آره ولی تو دانلودها") and approvals.is_no("نه")
assert approvals.approval(tools, "run_command", {"command": "rm x", "ask": "پاکش کنم؟"}) is not None
for name in ("reboot", "power_off", "log_out", "trash_empty", "package_remove"):
    if name in tools:  # hidden where its program isn't installed
        for call in ((name, {"name": "x"} if "package" in name else {}), ("run_action", {"name": name, "args": {"name": "x"} if "package" in name else {}})):
            question, command = approvals.approval(tools, *call)
            assert "؟" in question and command, call
assert approvals.approval(tools, "volume_get", {}) is None
for name, (_, schema, _) in tool_runner.chat_tools(tools, True).items():
    if name in ("run_command", "job_start", "watch"):
        assert "ask" in schema["required"], name


async def refused():
    async def no(*_):
        return approvals.Refused("no", no=True)
    ran = []
    runner = type("Tool", (Plugin,), {"run": lambda self, args: ran.append(args) or "OK"})(None)
    s = session(confirm=no)
    result = await tool_runner.run_tool(s, types.SimpleNamespace(status=lambda _: None), {"run_command": ("", {}, runner)},
                              "run_command", {"command": "touch x", "ask": "بسازم؟"})
    assert not ran and result["reply"]
asyncio.run(refused())


# An answer that isn't a plain yes or no is judged by a model; unrelated ones are asked again.
def approve(answers, words):
    """(what came of it, how often it was asked, how often the model was)."""
    agent = mouse_agent.Agent.__new__(mouse_agent.Agent)
    agent.loop, asked, judged = None, [], []
    answers, words = iter(answers), iter(words)

    async def once(_session, question, _command):
        asked.append(question)
        return next(answers)

    async def complete(_config, _prompt, messages, _extra):
        judged.append(messages)
        word = next(words)
        if isinstance(word, Exception):
            raise word
        return word, None
    agent._ask_once, agent._talk_config = once, lambda name: ({}, {})
    before, asking.complete_text, model_config.CHAT_MODELS["x"] = asking.complete_text, complete, {"base_url": "https://x"}
    try:
        s = session(model="x", shell=types.SimpleNamespace(status=lambda _: None))
        refusal = asyncio.run(agent._ask_approval(s, "سیستم رو خاموش کنم؟", "systemctl poweroff"))
    finally:
        asking.complete_text = before
        del model_config.CHAT_MODELS["x"]
    return ("yes" if refusal is None else "no" if refusal.no else "said"), len(asked), len(judged)


assert approve(["آره"], []) == ("yes", 1, 0) and approve(["نه"], []) == ("no", 1, 0)  # no model for the plain ones
assert approve(["بله سیستم رو خاموش کن"], ["YES"]) == ("yes", 1, 1)
assert approve(["بی‌خیالش شو"], ["NO"]) == ("no", 1, 1)
assert approve(["هوا چطوره", "آره"], ["UNRELATED"]) == ("yes", 2, 1)
assert approve(["الف", "ب", "پ"], ["UNRELATED"] * 3) == ("no", 3, 3)
assert approve(["آره ولی یک ساعت دیگه"], ["YES"]) == ("said", 1, 1)  # a condition is never a plain yes
assert approve(["خاموش نکن"], ["YES"])[0] == "said" and approve(["چیکار می‌کنه؟"], ["YES"])[0] == "said"
for word in ("", "YES or NO", "maybe", openai_backend.ChatError("x")):  # a model that doesn't say is not a yes
    assert approve(["بله سیستم رو خاموش کن"], [word])[0] == "said", word


# Looking before "done", and the hint for a lost model.
def fake(name, says, **kind):
    return type("Tool", (Plugin,), {"name": name, "run": lambda self, args: says, **kind})(None)


def call(name, number=1):
    return {"role": "assistant", "content": "", "tool_calls": [
        {"id": str(number), "function": {"name": name, "arguments": "{}"}}]}


async def talk(script):
    s = session()
    made = [fake("left_click", "OK", hands=True, blind=True), fake("read_screen", "some text", looks=True),
            fake("run_command", "some text"), fake("bad", "Error: no"), fake("self_upgrade", "asked")]
    tools = {plugin.name: ("", {}, plugin) for plugin in made}
    results = []

    async def run(name, args):
        results.append(await tool_runner.run_tool(s, types.SimpleNamespace(status=lambda _: None), tools, name, args))
        return results[-1]
    chat = openai_backend.Chat({"model": "x", "base_url": ""}, "", [], run, lambda _: None, 50,
                  before_reply=lambda: prompts.LOOK_FIRST if s.unseen else None)
    steps = iter(script)

    async def complete(_http):
        return next(steps)
    chat._complete = complete
    reply = await chat.ask("x")
    tool_runner.HANDS_OF.free(s)
    return reply, sum(self_upgrade.LOST_HINT.strip() in str(r) for r in results)


def say(text):
    return {"role": "assistant", "content": text}


assert asyncio.run(talk([call("left_click"), call("run_command"), say("no"), call("read_screen"), say("yes")])) == ("yes", 0)
assert asyncio.run(talk([call("left_click"), call("read_screen"), say("yes")])) == ("yes", 0)
assert asyncio.run(talk([call("run_command"), say("yes")])) == ("yes", 0)
assert asyncio.run(talk([*[call("bad")] * 6, say("no")])) == ("no", 1)
assert asyncio.run(talk([*[call("read_screen")] * 30, say("ok")])) == ("ok", 1)
assert prompts.UPGRADE_LINE.sub("", "باشه\nUPGRADE: کلیک نمی‌رسد").strip() == "باشه"
print("core: ok")
