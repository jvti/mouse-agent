"""sudo is refused before the user is asked, the prompt names the package manager, and a chat model
that keeps clicking at guessed points is told to stop and say so."""

import asyncio
import sys
import threading
import types
from pathlib import Path

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "daemon"))

import approvals
import mouse_agent
import openai_backend
import prompts
import registry
import runtime
import tool_runner
from plugin import Plugin

runtime.PLUGINS = registry.Registry(ROOT / "daemon" / "plugins")
runtime.UPGRADE = None


def session(**more):
    values = dict(desktop=None, accessibility=None, shell=None, cancel=threading.Event(), confirm=None,
                  steps=0, errors=0, lost=False, unseen=False, outputs={})
    return types.SimpleNamespace(**{**values, **more})


# Which commands count as sudo.
for command in ("sudo apt-get clean && rm -rf ~/.cache/thumbnails/*", "rm x; sudo dnf clean all",
                "bash -c 'sudo rm /x'", "echo $(sudo cat /etc/shadow)"):
    try:
        approvals.check_command("run_command", {"command": command})
    except ValueError as e:
        assert "nothing ran" in str(e) and "pkexec" in str(e)
    else:
        raise AssertionError(command)
for command in ("pkexec dnf clean all", "grep sudo /var/log/secure", "rm -rf ~/.cache/thumbnails/*"):
    approvals.check_command("run_command", {"command": command})
approvals.check_command("click_text", {"text": "sudo"})
try:
    approvals.check_command("run_action", {"name": "job_start", "args": {"command": "sudo dnf upgrade -y"}})
except ValueError:
    pass
else:
    raise AssertionError("run_action")


async def asked_about(name, args):
    """(whether the user was asked, whether the command ran, the result)."""
    asked, ran = [], []

    async def confirm(*a):
        asked.append(a)
        return None
    runner = type("Tool", (Plugin,), {"run": lambda self, args: ran.append(args) or "OK"})(None)
    tools = {"run_command": ("", {}, runner), "batch": ("", {}, None)}
    result = await tool_runner.run_tool(session(confirm=confirm), types.SimpleNamespace(status=lambda _: None),
                              tools, name, args)
    return bool(asked), bool(ran), result


asked, ran, result = asyncio.run(asked_about("run_command", {"command": "sudo apt-get clean", "ask": "پاک کنم؟"}))
assert not asked and not ran and result["is_error"] and "pkexec" in result["content"][0]["text"]
asked, ran, result = asyncio.run(asked_about("batch", {"actions": [
    {"tool": "run_command", "command": "sudo dnf clean all", "ask": "پاک کنم؟"}]}))
assert not asked and not ran and result["is_error"] and "pkexec" in result["content"][0]["text"]
asked, ran, result = asyncio.run(asked_about("run_command", {"command": "rm -rf ~/.cache/thumbnails/*", "ask": "پاک کنم؟"}))
assert asked and ran and not result.get("is_error")

# The prompt says which package manager there is.
assert "dnf" in prompts.SYSTEM_PROMPT and "no apt" in prompts.SYSTEM_PROMPT


# Clicks at guessed points.
def call(name, args, number):
    return {"role": "assistant", "content": "", "tool_calls": [
        {"id": str(number), "function": {"name": name, "arguments": args}}]}


async def clicks(script):
    async def run(name, args):
        return {"content": [{"type": "text", "text": "OK"}]}
    chat = openai_backend.Chat({"model": "x", "base_url": ""}, "", [], run, lambda _: None, 50)
    steps = iter(script)

    async def complete(_http):
        return next(steps)
    chat._complete = complete
    await chat.ask("x")
    return [msg["content"] for msg in chat.messages if msg["role"] == "tool"]


marker = "at a guessed point"
results = asyncio.run(clicks([call("left_click", '{"coordinate": [280, %d]}' % (300 + i), i) for i in range(7)]
                             + [{"role": "assistant", "content": "نشد"}]))
assert [marker in r for r in results] == [False] * 5 + [True] * 2, results
# click_text and clicks without a coordinate aren't guesses.
results = asyncio.run(clicks([call("click_text", '{"text": "x%d"}' % i, i) for i in range(4)]
                             + [call("left_click", "{}", 10 + i) for i in range(4)]
                             + [{"role": "assistant", "content": "شد"}]))
assert not any(marker in r for r in results), results


# When the model stops answering after some tools worked, the warning says which ones.
async def cut_off(accept):
    s = session(model="gemini", done=[], cancel=threading.Event())

    async def ask(session, text):
        for name, text in (("find_files", "found"), ("click_text", "Error: no such text"), ("open_path", "OK")):
            result = {"content": [{"type": "text", "text": text}]}
            tool_runner.note_done(session, name, result)
            session.steps += 1
        raise openai_backend.NoAnswer("Can't reach the server")

    async def offer(*_):
        return accept
    agent = mouse_agent.Agent.__new__(mouse_agent.Agent)
    agent.answered_at = mouse_agent.time.monotonic()
    agent._online_parts = lambda _: {"main": ("gemini", None, "https://x")}
    agent._ask, agent._ask_to_go_offline = ask, offer
    return await agent._ask_main(s, "open it")


reply = asyncio.run(cut_off(False))
assert reply.startswith("⚠ به gemini وصل نشدم") and "باز کردن فایل" in reply and "کلیک" not in reply and "open_path" not in reply, reply
reply = asyncio.run(cut_off(True))
assert "نیمه‌کاره" in reply and "باز کردن فایل" in reply, reply
assert tool_runner.done_note(session(done=[])) == ""


# An HTML error page isn't shown, only its status.
async def refused(body):
    import httpx
    transport = httpx.MockTransport(lambda request: httpx.Response(403, text=body))
    async with httpx.AsyncClient(transport=transport) as http:
        try:
            await openai_backend._post(http, {"model": "x", "base_url": "https://x"}, {})
        except openai_backend.NoAnswer as e:
            return str(e)


assert asyncio.run(refused("<!DOCTYPE html>\n<html><title>Error 403</title>")) == "x: HTTP 403"
assert asyncio.run(refused('{"error": "no key"}')) == 'x: HTTP 403: {"error": "no key"}'
print("commands: ok")
