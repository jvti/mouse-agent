"""Replies arrive whole: several lines of a task, long answers, a lost connection, and errors in plain words."""

import asyncio
import sys
from pathlib import Path

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "daemon"))

import httpx

import api_keys
import offline
import openai_backend as backend
import prompts

backend.RETRY_PAUSES = (0, 0)
CONFIG = {"model": "a", "base_url": "https://x"}

# A task of several steps keeps all of them.
assert prompts.TASK_LINE.search("باشه\nTASK: اول این\nبعد آن\n- و این")[1] == "اول این\nبعد آن\n- و این"
assert prompts.TASK_LINE.search("TASK: یک کار")[1] == "یک کار" and not prompts.TASK_LINE.search("سلام")
# Markdown goes, what it marks stays.
assert prompts.plain("## عنوان\n**مهم** است\n- یک\n* دو\n2 * 3 ** 2\n-5") == "عنوان\nمهم است\n• یک\n• دو\n2 * 3 ** 2\n-5"


def serve(*steps):
    """A stand-in for the server: each step is an exception, a status, or a message."""
    steps, asked = iter(steps), []

    def handle(request):
        asked.append(request)
        step = next(steps)
        if isinstance(step, Exception):
            raise step
        if isinstance(step, httpx.Response):
            return httpx.Response(step.status_code, text=step.text)
        if isinstance(step, int):
            return httpx.Response(step, text="busy")
        message, reason = step if isinstance(step, tuple) else (step, "stop")
        return httpx.Response(200, json={"choices": [{"message": message, "finish_reason": reason}], "usage": {}})
    real = httpx.AsyncClient
    backend.httpx.AsyncClient = lambda **_: real(transport=httpx.MockTransport(handle))
    return asked, lambda: setattr(backend.httpx, "AsyncClient", real)


def run(steps, work):
    backend._busy_until.clear()
    backend._busy_times.clear()
    asked, done = serve(*steps)
    try:
        return asyncio.run(work()), len(asked)
    finally:
        done()


text = {"content": "سلام"}
ask = lambda config=CONFIG, **more: lambda: backend.complete_text(config, "", [], **more)
# A connection that drops for a moment isn't the end, and doesn't make the model count as busy.
assert run([httpx.ConnectError("x"), httpx.ReadError("x"), text], ask()) == (("سلام", {}), 3) and not backend._busy_until
try:
    run([httpx.ConnectError("x")] * 3, ask())
except backend.NoAnswer as e:
    assert "وصل نشدم" in offline.in_words("gemini", e)
else:
    raise AssertionError("no connection")
# Busy: the next model, and each time in a row the first one is left alone for longer.
two = {**CONFIG, "fallbacks": ["b"]}
assert run([503, text], ask(two))[1] == 2
first = backend._busy_until["https://x", "a"]
backend._busy_until.clear()
asked, done = serve(503, text)
asyncio.run(ask(two)())
done()
assert backend._busy_until["https://x", "a"] - first > backend.BUSY_FOR * 0.9
# Several keys: the next one when one is over its limit for a model, which then rests as long as the
# service says; the next model only when no key is left. A busy model isn't asked with another key.
keys = {**two, "api_keys": ["k1", "k2"]}
used = lambda: [(__import__("json").loads(r.content)["model"], r.headers["authorization"][7:]) for r in asked]


def go(*steps, config=keys):
    global asked
    asked, done = serve(*steps)
    try:
        return asyncio.run(ask(config)())[0]
    finally:
        done()


def fresh():
    for d in (backend._busy_until, backend._busy_times, api_keys._until, api_keys._times):
        d.clear()


over = httpx.Response(429, text='{"message": "Rate limit exceeded. Please retry in 17h9m3s"}')
fresh()
assert go(over, text) == "سلام" and used() == [("a", "k1"), ("a", "k2")]
assert abs(api_keys.resting("k1", "a") - (17 * 3600 + 9 * 60 + 3)) < 5 and not api_keys.resting("k1", "b")
assert go(text) and used() == [("a", "k2")] and backend.models_to_try(keys) == ["a", "b"]
assert go(over, text) and used() == [("a", "k2"), ("b", "k1")] and backend.models_to_try(keys) == ["b", "a"]
fresh()
assert go(503, text) and used() == [("a", "k1"), ("b", "k1")]
fresh()
bad = httpx.Response(400, text="API key not valid. Please pass a valid API key.")
assert go(bad, text) and used() == [("a", "k1"), ("a", "k2")]
fresh()
try:
    go(over, bad, config={**CONFIG, "api_keys": ["k1", "k2"]})
except backend.NoAnswer as e:
    assert "سهمیه" in offline.in_words("gemini", e) and "k1" not in str(e)
else:
    raise AssertionError("no key left")
fresh()
assert api_keys.split(" k1, k2،k1\n") == ["k1", "k2"] and api_keys.split("") == []
# An answer cut at the model's limit says so, but only to the user.
assert run([(text, "length")], ask(for_user=True))[0][0].startswith("سلام\n…") and run([(text, "length")], ask())[0][0] == "سلام"


# When the connection is lost halfway, what was done stays in the conversation.
def call(number):
    return {"content": "", "tool_calls": [{"id": str(number), "type": "function", "function": {"name": "t", "arguments": "{}"}}]}


def chat():
    async def tool(_name, _args):
        return {"content": [{"type": "text", "text": "found it"}]}
    return backend.Chat(CONFIG, "", [], tool, lambda _: None, 9)


async def lost(c):
    try:
        await c.ask("کار")
    except backend.NoAnswer:
        return [m["role"] for m in c.messages]


lose = [httpx.ConnectError("x")] * 3
assert run([call(1), *lose], lambda: lost(chat()))[0] == ["user", "assistant", "tool", "assistant"]
assert run(lose, lambda: lost(chat()))[0] == []
c = chat()
c.messages = [{"role": "user", "content": "x"}, {"role": "assistant", **call(1)}, {"role": "tool", "tool_call_id": "1", "content": "r"},
              {"role": "assistant", **call(2)}]
c._keep_finished(0)  # a call without its result goes; servers refuse it
assert [m["role"] for m in c.messages] == ["user", "assistant", "tool", "assistant"] and "tool_calls" not in c.messages[-1]

# Errors as the user can use them.
for error, word in (("a: HTTP 403", "VPN"), ("a: HTTP 429: {}", "سهمیه"), ("a: HTTP 503: x", "شلوغ"),
                    ("API Error: Unable to connect to API: SSL certificate has expired", "وصل نشدم")):
    assert word in offline.in_words("x", error) and "HTTP" not in offline.in_words("x", error), error
assert offline.in_words("x", "something else") == "something else"
print("replies: ok")
