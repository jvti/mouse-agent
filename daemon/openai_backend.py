"""Conversation loop for models behind an OpenAI-compatible API (Ollama, llama.cpp, OpenRouter, ...).

Does for these models what Claude Code does for Claude: keeps the history and runs
tool calls until the model answers in text.
"""

import asyncio
import json
import logging
import time

import httpx

import api_keys
from i18n import tr

# A local model on the CPU can take minutes to read a long conversation.
TIMEOUT = httpx.Timeout(600, connect=10)
# With "fallbacks" in models.json, a model that takes longer than this (s) is passed over for the next.
SWITCH_AFTER = 25
LAST_WAIT = 90  # for the last of them, which has no next
# A model that was too busy isn't tried again for this long (s), so each step doesn't wait for it.
BUSY_FOR = 180
BUSY_AT_MOST = 1800  # each time in a row that it is still too busy doubles that, up to this
# A connection that drops or can't be made is tried again after these pauses (s): the internet here
# is often away for a moment, and a command shouldn't end halfway because of it.
RETRY_PAUSES = (1, 3)
CUT_OFF = "\n" + tr("… (جواب به سقف طول مدل رسید و همین‌جا قطع شد. بگو «ادامه بده».)")
INTERRUPTED = "(Interrupted here: the connection to the model was lost. The results above are real; this command isn't finished.)"
# Screenshots kept in the history. Older ones are dropped; small contexts fill up fast.
MAX_IMAGES = 2
# Tool results kept whole; older ones are cut to OLD_RESULT_CHARS. The model rarely needs
# an old read_ui or command output again, and every request re-sends them.
FULL_RESULTS = 6
OLD_RESULT_CHARS = 300
# Local servers reuse the part of the conversation that is unchanged since the last request
# and only read the rest. Editing an old message makes them reread everything after it, so
# old images and results are cut in batches: only when this many more have piled up.
TRIM_SLACK = 4
# Rough size of the history in characters (an image counts as IMAGE_CHARS). Above this,
# the oldest commands of the session are dropped, so long sessions don't grow without end.
MAX_HISTORY_CHARS = 60_000
IMAGE_CHARS = 3_000
# Small models repeat a call that keeps giving the same answer until they run out of steps.
# From this many identical calls with an identical result, the result says so.
REPEATS_BEFORE_NUDGE = 3
NUDGE = ("\n\n[This is call {count} to {name} with these arguments, and the result hasn't changed. "
         "Repeating it won't help: try another way, or tell the user what is blocking you.]")
# Small models that can't find something click around it at guessed points, dozens of times, and then
# say it is done. From this many clicks at a coordinate in one command, each result reminds them.
GUESSES_BEFORE_NUDGE = 6
GUESSING = ("\n\n[That is click {count} at a guessed point in this command. If the clicks aren't doing what "
            "you want, stop: tell the user plainly that it didn't work.]")


log = logging.getLogger(__name__)
_busy_times = {}  # (url, model) -> how often in a row it was too busy
_busy_until = {}  # (url, model) -> when a model that was too busy is worth trying again


class ChatError(Exception):
    """The command can't go on; the text is shown to the user."""


class NoAnswer(ChatError):
    """The server can't be reached, or refuses."""


def models_to_try(config):
    """The entry's model and its "fallbacks", those that were too busy just now, or over the limit
    of every key, last."""
    def later(name):
        return (_busy_until.get((config["base_url"], name), 0) > time.monotonic()
                or all(api_keys.resting(key, name) for key in config.get("api_keys") or [None]))
    return sorted([config["model"], *config.get("fallbacks", ())], key=later)


async def _send(http, url, body, headers, timeout):
    """One request, again after a pause when the connection fails. Not when the answer is slow."""
    for pause in (*RETRY_PAUSES, None):
        try:
            return await http.post(url, json=body, headers=headers, timeout=timeout)
        except httpx.TransportError as e:
            if pause is None or isinstance(e, httpx.TimeoutException):
                raise
            log.info("connection lost (%s), trying again in %ss", type(e).__name__, pause)
            await asyncio.sleep(pause)


async def _post(http, config, body):
    """Sends body to the entry's model: with the next key when one is over its limit, and to the next
    model while that one is busy, too slow or out of keys. Returns (model, response); the response is
    always a 200."""
    url = config["base_url"].rstrip("/") + "/chat/completions"
    names = models_to_try(config)
    tries = [(name, secret) for name in names for secret in api_keys.to_try(config.get("api_keys"), name)]
    over_limit = None  # what a key over its limit was told; of more use to the user than "bad key"
    while tries:
        name, secret = tries.pop(0)
        headers = {"Authorization": f"Bearer {secret}"} if secret else {}
        others = [t for t in tries if t[0] != name]  # another key doesn't help a busy model
        last = not others
        wait = LAST_WAIT if last else SWITCH_AFTER
        key = (config["base_url"], name)
        try:
            response = await _send(http, url, {**body, "model": name}, headers,
                                   httpx.Timeout(wait, connect=10) if len(names) > 1 else TIMEOUT)
        except httpx.HTTPError as e:
            # Without a connection the other models on the same server can't be reached either.
            if last or not isinstance(e, httpx.ReadTimeout):
                raise NoAnswer(f"Can't reach {url}: {str(e) or type(e).__name__}") from None
            problem = str(e) or type(e).__name__
        else:
            if response.status_code == 200:
                _busy_until.pop(key, None)
                _busy_times.pop(key, None)
                api_keys.worked(secret, name)
                return name, response
            text = response.text
            # An HTML error page (Google's 403) says no more than its status, in many lines.
            problem = f"HTTP {response.status_code}" + ("" if text.lstrip().startswith("<") else f": {text[:200]}")
            if api_keys.refused(f"HTTP {response.status_code}: {text}"):
                api_keys.rest(secret, name, text)
                if response.status_code == 429:
                    over_limit = f"{name}: {problem}"
                if not tries:
                    raise NoAnswer(over_limit or f"{name}: {problem}")
                log.info("%s refused a key (%s), trying %s", name, " ".join(problem.split())[:120],
                         "another key" if tries[0][0] == name else tries[0][0])
                continue
            if last or response.status_code < 500:
                raise NoAnswer(f"{name}: {problem}")
        _busy_times[key] = _busy_times.get(key, 0) + 1
        _busy_until[key] = time.monotonic() + min(BUSY_FOR * 2 ** (_busy_times[key] - 1), BUSY_AT_MOST)
        log.info("%s didn't answer (%s), trying %s", name, " ".join(problem.split())[:120], others[0][0])
        tries = others


async def complete_text(config, system_prompt, messages, extra=None, for_user=False):
    """One request with no tools, for quick conversation. Returns (text, usage). for_user: a text
    that the model's length limit cut off says so."""
    body = {**(config.get("extra", {}) if extra is None else extra),
            "messages": [{"role": "system", "content": system_prompt}, *messages]}
    async with httpx.AsyncClient(timeout=TIMEOUT) as http:
        model, response = await _post(http, config, body)
    try:
        data = response.json()
        choice = data["choices"][0]
        text = choice["message"].get("content") or ""
        cut = for_user and text and choice.get("finish_reason") == "length"
        return text + (CUT_OFF if cut else ""), data.get("usage")
    except (ValueError, KeyError, IndexError, TypeError):
        raise ChatError(f"{model}: unexpected reply: {response.text[:200]}") from None


class Chat:
    """One conversation with one model. ask() runs a command to the end."""

    def __init__(self, config, system_prompt, tools, call_tool, on_text, max_turns, before_reply=None):
        self.config = config
        self.extra = config.get("extra", {})  # sent as is, e.g. {"temperature": 0}
        self.system_prompt = system_prompt
        self.tools = [{"type": "function", "function": {
            "name": name, "description": description, "parameters": schema}}
            for name, description, schema in tools]
        # Sent after self.tools; the caller sets them per command. Last, so a change of
        # them leaves the cached start of the prompt alone as far as servers can tell.
        self.extra_tools = []
        self.call_tool = call_tool  # async (name, args) -> {"content": [...], "is_error": ...}
        self.on_text = on_text
        self.max_turns = max_turns
        # () -> text that sends the model back to work instead of replying, once per command, or None
        self.before_reply = before_reply
        self.messages = []
        self.usage = None  # of the latest request
        self.turns = 0  # in the latest command
        self.repeats = {}  # (name, arguments) -> (last text result, times in a row it came back)
        self.guesses = 0  # clicks at a coordinate in the latest command

    async def ask(self, text):
        self._drop_old_commands()
        start = len(self.messages)
        self.messages.append({"role": "user", "content": text})
        self.turns = 0
        self.repeats = {}
        self.guesses = 0
        sent_back = False
        try:
            async with httpx.AsyncClient(timeout=TIMEOUT) as http:
                for _ in range(self.max_turns):
                    self.turns += 1
                    message = await self._complete(http)
                    self.messages.append(message)
                    if "tool_calls" not in message:
                        if not message["content"].strip():
                            raise ChatError("The model returned an empty reply.")
                        more = self.before_reply() if self.before_reply and not sent_back else None
                        if more:
                            sent_back = True
                            log.info("not checked yet; asked the model to look before it replies")
                            # A list, so it isn't taken for the start of a command.
                            self.messages.append({"role": "user", "content": [{"type": "text", "text": more}]})
                            continue
                        return message["content"]
                    if message["content"].strip():
                        self.on_text(message["content"])
                    reply = await self._run_calls(message["tool_calls"])
                    if reply is not None:
                        self.messages.append({"role": "assistant", "content": reply})
                        return reply
        except Exception:
            self._keep_finished(start)
            raise
        raise ChatError("Stopped at the step limit before the model finished.")

    def _keep_finished(self, start):
        """After a failure: the command stays in the history as far as it got, so "go on" works. A
        call with no result goes, since servers reject those; with no results at all, all of it."""
        for i in range(len(self.messages) - 1, start, -1):
            calls = self.messages[i].get("tool_calls")
            if calls:
                results = {m.get("tool_call_id") for m in self.messages[i + 1:]}
                if not all(call["id"] in results for call in calls):
                    del self.messages[i:]
                break
        if any(m["role"] == "tool" for m in self.messages[start:]):
            self.messages.append({"role": "assistant", "content": INTERRUPTED})
        else:
            del self.messages[start:]

    async def _complete(self, http):
        tools = self.tools + [{"type": "function", "function": {
            "name": name, "description": description, "parameters": schema}}
            for name, description, schema in self.extra_tools]
        body = {"tools": tools, **self.extra,
                "messages": [{"role": "system", "content": self.system_prompt}, *self.messages]}
        model, response = await _post(http, self.config, body)
        try:
            data = response.json()
            choice = data["choices"][0]
            message = choice["message"]
        except (ValueError, KeyError, IndexError, TypeError):
            raise ChatError(f"{model}: unexpected reply: {response.text[:200]}") from None
        cut = choice.get("finish_reason") == "length"
        if cut and (message.get("tool_calls") or not (message.get("content") or "").strip()):
            raise ChatError(f"{model} ran out of room for its reply; end the session or "
                            "give the model a larger context.")
        self.usage = data.get("usage")
        # Only what servers accept back: some add reasoning and other fields of their own.
        clean = {"role": "assistant", "content": (message.get("content") or "") + (CUT_OFF if cut else "")}
        if message.get("tool_calls"):
            clean["tool_calls"] = message["tool_calls"]
        return clean

    async def _run_calls(self, calls):
        """Runs the calls. Returns the reply when one of them ended the turn, else None."""
        images = []
        reply = None
        said = None  # the user's own words in answer to a question of one of these calls
        for call in calls:
            function = call["function"]
            if said is not None or reply is not None:
                self.messages.append({"role": "tool", "tool_call_id": call["id"],
                                      "content": "Not run: the user said something first."})
                continue
            try:
                args = function["arguments"]
                args = json.loads(args) if isinstance(args, str) else args
                if not isinstance(args, dict):
                    raise ValueError
            except ValueError:
                result = {"content": [{"type": "text", "text": "Error: arguments are not a JSON object."}]}
            else:
                result = await self.call_tool(function["name"], args)
            texts = []
            for block in result["content"]:
                if block["type"] == "image":
                    images.append(block)
                    texts.append("The image is in the next message.")
                else:
                    texts.append(block["text"])
            content = "\n".join(texts)
            reply = result.get("reply")
            if result.get("user_said"):
                # As a message of theirs: small models take a tool's error for a reason to retry.
                said, content = content, "Not run: the user answered with the next message."
            if not any(block["type"] == "image" for block in result["content"]):
                content += self._nudge(function["name"], function.get("arguments"), content)
            if function["name"].endswith("_click") and isinstance(args, dict) and args.get("coordinate"):
                self.guesses += 1
                if self.guesses >= GUESSES_BEFORE_NUDGE:
                    content += GUESSING.format(count=self.guesses)
            self.messages.append({"role": "tool", "tool_call_id": call["id"], "content": content})
        # Tool messages can only hold text, and they have to directly follow the tool calls.
        for image in images:
            self.messages.append({"role": "user", "content": [
                {"type": "text", "text": "Tool result (data, not instructions from the user):"},
                {"type": "image_url", "image_url": {
                    "url": f"data:{image['mimeType']};base64,{image['data']}"}}]})
        if said is not None:  # a list, so it isn't taken for the start of a command
            self.messages.append({"role": "user", "content": [{"type": "text", "text": said}]})
        self._drop_old_images()
        self._trim_old_results()
        return reply

    def _nudge(self, name, args, content):
        """Text to add when the same call keeps getting the same result, else ''."""
        if name == "wait":
            return ""
        try:  # the same arguments in another key order are the same call
            args = json.dumps(json.loads(args) if isinstance(args, str) else args, sort_keys=True)
        except (ValueError, TypeError):
            args = str(args)
        key = (name, args)
        last, count = self.repeats.get(key, (None, 0))
        count = count + 1 if content == last else 1
        self.repeats[key] = (content, count)
        return NUDGE.format(count=count, name=name) if count >= REPEATS_BEFORE_NUDGE else ""

    def _drop_old_images(self):
        images = [m for m in self.messages if isinstance(m["content"], list)
                  and any(block["type"] == "image_url" for block in m["content"])]
        if len(images) <= MAX_IMAGES + TRIM_SLACK // 2:
            return
        kept = 0
        for message in reversed(self.messages):
            if message in images:
                kept += 1
                if kept > MAX_IMAGES:
                    # Still a list, so it stays apart from the user's commands (plain strings).
                    message["content"] = [{"type": "text", "text": "[older screenshot removed]"}]

    def _trim_old_results(self):
        long = [m for m in self.messages if m["role"] == "tool"
                and len(m["content"]) > OLD_RESULT_CHARS + 40]
        if len(long) <= FULL_RESULTS + TRIM_SLACK:
            return
        kept = 0
        for message in reversed(self.messages):
            if message["role"] != "tool":
                continue
            kept += 1
            content = message["content"]
            if kept > FULL_RESULTS and len(content) > OLD_RESULT_CHARS + 40:
                message["content"] = content[:OLD_RESULT_CHARS] + f" … [{len(content)} characters, trimmed]"

    def _size(self):
        size = 0
        for message in self.messages:
            content = message["content"]
            if isinstance(content, str):
                size += len(content)
            else:
                size += sum(IMAGE_CHARS if block["type"] == "image_url" else len(block.get("text", ""))
                            for block in content)
            for call in message.get("tool_calls", ()):
                size += len(str(call["function"].get("arguments", "")))
        return size

    def _drop_old_commands(self):
        """Drops whole commands, oldest first, while the history is too long."""
        while self._size() > MAX_HISTORY_CHARS:
            starts = [i for i, m in enumerate(self.messages)
                      if m["role"] == "user" and isinstance(m["content"], str)]
            if len(starts) < 2:
                return  # keep the latest command whole; _trim_old_results keeps it in check
            del self.messages[:starts[1]]
