"""From a command to its reply: plain talk, a models.json model with tools, or Claude."""

import asyncio
import json
import logging

from claude_agent_sdk import (
    AssistantMessage, ClaudeAgentOptions, ClaudeSDKClient, ResultMessage, TextBlock, ToolUseBlock)

import runtime
from i18n import tr
from model_config import CHAT_MODELS, is_local
from notes import MEMORY
from openai_backend import Chat, ChatError, NoAnswer, complete_text
from prompts import (
    ASK_RULE, CLAIMED, CLAUDE_PROMPT, CLOCK_LINE, GRID_COORDS, LOOK_FIRST, NAME_PREFIX, NO_DEED, NO_VISION_PROMPT,
    PIXEL_COORDS,
    REMEMBER_LINE, REPLY_STYLE, SYSTEM_PROMPT, TALK_RULES, TASK_LINE, UPGRADE_LINE, VOICE_BROKEN, VOICE_RULE,
    persona, spoken_now, take_voice)
from settings import NAME, SPEAK, TALK, TALK_MESSAGES
from tool_runner import (
    MAX_STEPS, chat_tools, claude_tools, is_action, note_done, run_tool, session_tools, tool_server)

log = logging.getLogger("mouse-agent")

# Actions a local model sees for one command, picked by their keywords; find_action reaches the rest.
MAX_MATCHED_ACTIONS = 8
# Claude Code repeats each tool result in its output line, so one image counts twice
# against the SDK's 1 MiB default; going over it kills the connection.
MAX_MESSAGE_BYTES = 32 * 1024 * 1024
# Claude Code's own tools, for Claude models only. Bash stays off: run_command and the job
# tools do that with step counting and cancelling.
CLAUDE_BUILTIN_TOOLS = ["Read", "Grep", "Glob", "Edit", "Write", "WebSearch", "WebFetch", "TodoWrite"]
# Talk is answered without thinking first, in under a second. If that turns out to be real
# conversation and the message has more words than this, the reply is written again with the
# model's usual thinking: a few seconds, and clearly better Persian from a small model.
TALK_QUICK_WORDS = 2


def grid_description(value):
    """A tool description or schema with screenshot pixels replaced by the 0-1000 scale."""
    text = json.dumps(value, ensure_ascii=False)
    text = text.replace("in screenshot pixels", "on the 0-1000 scale of the screenshot")
    text = text.replace("Coordinates stay in full-screenshot space.",
                        "Coordinates stay on the 0-1000 scale of the full screenshot.")
    return json.loads(text)


def switched_off():
    """For the prompt, which names many tools: the ones the user doesn't want used."""
    off = sorted(runtime.PLUGINS.off)
    return ("\n\nThe user switched these tools off in Mouse Agent's settings. Don't use them or look for a way around "
            f"it: {', '.join(off)}.") if off else ""


class Conversation:
    """One command from its text to the reply: talk, a models.json model with tools, or Claude."""

    def _options(self, session):
        tools = claude_tools(session_tools(session))
        return ClaudeAgentOptions(
            # Memory is read again on each new session.
            system_prompt=SYSTEM_PROMPT + CLAUDE_PROMPT + switched_off() + MEMORY.prompt(),
            mcp_servers={"computer": tool_server(session, session.shell, tools)},
            tools=CLAUDE_BUILTIN_TOOLS,
            allowed_tools=[*(f"mcp__computer__{name}" for name in tools), *CLAUDE_BUILTIN_TOOLS],
            # Claude Code itself asks nothing; after a spoken command, execute does (session.confirm).
            permission_mode="bypassPermissions",
            setting_sources=[],  # ignore the user's CLAUDE.md, hooks and settings
            model=session.model,
            effort=session.effort,
            resume=session.session_id,
            # Claude Code's own tools aren't counted in session.steps; this bounds them too.
            max_turns=MAX_STEPS * 2,
            max_buffer_size=MAX_MESSAGE_BYTES,
            cwd=self.workdir,
        )

    def _voice_rule(self, session):
        """Asks the model whether to read its reply aloud, with what it can't know itself."""
        trouble = self.voice.trouble
        broken = VOICE_BROKEN.format(why=trouble) if trouble and SPEAK != "never" else ""
        if SPEAK != "auto":
            return broken
        quiet = " Do Not Disturb is on." if runtime.LIFE and runtime.LIFE._dnd() else ""
        return VOICE_RULE.format(how="spoke" if session.by_voice else "typed",
                                 usual="on" if session.by_voice else "off", quiet=quiet) + broken

    def _take_voice(self, session, reply):
        reply, aloud = take_voice(reply)
        if aloud is not None:
            session.aloud = aloud
        return reply

    def _chat(self, session):
        chat = session.chats.get(session.model)
        if chat is None:
            config = CHAT_MODELS[session.model]
            vision = config.get("vision", True)
            tools = {name: tool for name, tool in session_tools(session).items()
                     if vision or not tool[2].image}
            tools = chat_tools(tools, config.get("confirm_commands", True))
            prompt = SYSTEM_PROMPT + ("" if vision else NO_VISION_PROMPT)
            if config.get("coordinates") == "0-1000":
                prompt = prompt.replace(PIXEL_COORDS, GRID_COORDS)
                tools = {name: (grid_description(desc), grid_description(schema), plugin)
                         for name, (desc, schema, plugin) in tools.items()}
            prompt += switched_off() + MEMORY.prompt()

            async def call_tool(name, args):
                if name not in tools:
                    return {"content": [{"type": "text", "text": f"Error: no tool named {name}."}], "is_error": True}
                result = await run_tool(session, session.shell, tools, name, args)
                note_done(session, name, result)
                return result

            # The actions go in per command (see _ask_chat): all of them would be too many
            # for a small model's context.
            chat = session.chats[session.model] = Chat(
                config, prompt,
                [(name, desc, schema) for name, (desc, schema, _) in tools.items()
                 if not is_action(tools, name)],
                call_tool, lambda text: session.shell.status("💭 " + take_voice(text)[0]), MAX_STEPS + 1,
                before_reply=lambda: LOOK_FIRST if session.unseen else None)
            # The ones this conversation can run; plugins that came later are for the next box.
            chat.actions = {name for name in tools if is_action(tools, name)}
        return chat

    async def _ask_chat(self, session, text):
        chat = self._chat(session)
        matched = [name for name in runtime.PLUGINS.actions.match(text, MAX_MATCHED_ACTIONS) if name in chat.actions]
        chat.extra_tools = runtime.PLUGINS.actions.tools(matched)
        if matched:
            log.info("actions offered: %s", ", ".join(matched))
        config = CHAT_MODELS[session.model]
        session.confirm = self._confirm if config.get("confirm_commands", True) else None
        session.desktop.grid = config.get("coordinates") == "0-1000"
        session.task = asyncio.current_task()
        try:
            reply = self._take_voice(session, await chat.ask(text + REPLY_STYLE + self._voice_rule(session)))
        except NoAnswer as e:
            if not is_local(config):
                raise  # _ask_main offers a local model
            return f"⚠ {e}"
        except ChatError as e:
            log.warning("%s: %s", session.model, e)
            return f"⚠ {e}"
        finally:
            session.task = None
            session.confirm = None
            session.desktop.grid = False
        log.info("done in %d turns, %d tool calls, usage %s", chat.turns, session.steps, chat.usage)
        log.info("task reply: %s", reply.replace("\n", " ⏎ ")[:300])
        return NAME_PREFIX.sub("", reply.strip()) or reply

    async def _talk(self, session, text):
        """Answers conversation itself; hands work on the computer to the agent."""
        config, extra = self._talk_config(session.model)
        prompt = f"{persona()}{TALK_RULES}\n\nThe clock: {spoken_now()}.{MEMORY.prompt()}{runtime.LIFE.journal_prompt() if runtime.LIFE else ''}"
        if runtime.UPGRADE and runtime.UPGRADE.task:  # or it answers "how far are you?" with a guess
            prompt += f"\n\nYour self-upgrade is under way now: {runtime.UPGRADE.stage or 'it waits for the user to say yes'}"
        messages = [*session.talk, {"role": "user", "content": text + self._voice_rule(session)}]
        session.task = asyncio.current_task()
        try:
            reply, usage = await complete_text(config, prompt, messages, extra, for_user=True)
            usual = config.get("extra", {})
            if ("talk_extra" not in config and usual != extra and len(text.split()) > TALK_QUICK_WORDS
                    and not TASK_LINE.search(reply)):
                try:
                    better, better_usage = await complete_text(config, prompt, messages, usual, for_user=True)
                    if better.strip():
                        reply, usage = better, better_usage
                except ChatError as e:  # the quick reply is still good
                    log.warning("%s: second try at the reply failed: %s", session.model, e)
            if not TASK_LINE.search(reply) and CLAIMED.search(take_voice(reply)[0]):
                log.info("talk says it did something without a TASK; asked again")
                again = [*messages[:-1], {"role": "user", "content": messages[-1]["content"] + NO_DEED}]
                try:
                    better, better_usage = await complete_text(config, prompt, again, usual, for_user=True)
                    if better.strip():
                        reply, usage = better, better_usage
                except ChatError as e:
                    log.warning("%s: asking again failed: %s", session.model, e)
        except NoAnswer as e:
            if not is_local(config):
                raise
            return f"⚠ {e}"
        except ChatError as e:
            log.warning("%s: %s", session.model, e)
            return f"⚠ {e}"
        finally:
            session.task = None
        log.info("talk reply (%s tokens): %s", (usage or {}).get("completion_tokens"), reply.replace("\n", " ⏎ ")[:300])
        reply = self._take_voice(session, reply)
        for note in REMEMBER_LINE.findall(reply):
            try:
                MEMORY.remember(note)
                session.shell.status("🧠 " + note.strip())
            except ValueError as e:
                log.info("not remembered: %s", e)
        lost = UPGRADE_LINE.search(reply)
        if lost and runtime.UPGRADE:
            log.info("the model says it is lost; %s", (await asyncio.to_thread(runtime.UPGRADE.lost, lost.group(1)))[:60])
        reply = CLOCK_LINE.sub("", REMEMBER_LINE.sub("", UPGRADE_LINE.sub("", reply))).strip()
        if lost and not reply:
            reply = tr("انگار گیج شدم. اجازه بدی، لاگم رو بررسی می‌کنم و خودم رو درست می‌کنم.")
        task = TASK_LINE.search(reply)
        if task:
            task = task.group(1).strip()
            log.info("talk -> task: %s", task.replace("\n", " ⏎ "))
            session.shell.status("🔧 " + task)
            reply = await self._ask_chat(session, f"{task}\n\n(The user's own words: {text})")
        reply = NAME_PREFIX.sub("", reply.strip()) or reply
        if not reply.startswith("⚠"):
            # In this conversation, and for the boxes opened later.
            for talk in (session.talk, self.talk):
                talk += [{"role": "user", "content": text}, {"role": "assistant", "content": reply}]
                del talk[:-TALK_MESSAGES]
        return reply

    async def _ask(self, session, text):
        if session.model in CHAT_MODELS:
            if TALK:
                return await self._talk(session, text)
            return await self._ask_chat(session, self._after_said(session, text))
        # Claude asks before a command only when it was told by voice; typed ones run at once.
        session.confirm = self._confirm if session.by_voice else None
        try:
            return await self._ask_claude(session, text)
        except (NoAnswer, asyncio.CancelledError):
            raise
        except Exception as e:
            if session.cancel.is_set():
                raise
            log.exception("Claude failed")
            session.session_id = None
            await self._reset_client(session)  # it can't be reused; the next command reconnects
            raise NoAnswer(str(e) or type(e).__name__) from None
        finally:
            session.confirm = None

    def _after_said(self, session, text):
        """The first message of a box opened to answer Mouse Agent, with what it answers."""
        said, session.said = session.said, ""
        return f"(You, {NAME}, just said on your own: «{said}» The user is answering that.)\n\n{text}" if said else text

    async def _ask_claude(self, session, text):
        reply = ""
        finished = False
        if session.client is None:
            session.client = ClaudeSDKClient(self._options(session))
            await session.client.connect()
        await session.client.query(self._after_said(session, text) + (ASK_RULE if session.by_voice else "")
                                   + self._voice_rule(session))
        async for message in session.client.receive_response():
            if isinstance(message, AssistantMessage):
                for block in message.content:  # ours report through run_tool
                    if isinstance(block, ToolUseBlock) and not block.name.startswith("mcp__"):
                        session.shell.status(f"🔧 {block.name}")
                texts = [b.text for b in message.content if isinstance(b, TextBlock) and b.text.strip()]
                if texts:
                    reply = "\n\n".join(texts)
                    session.shell.status("💭 " + take_voice(reply)[0])
            elif isinstance(message, ResultMessage):
                finished = True
                session.session_id = message.session_id
                if message.is_error:
                    detail = message.result or "; ".join(message.errors or []) or message.subtype
                    if not message.subtype.startswith("error_max"):  # not a limit of ours
                        raise NoAnswer(detail)
                    reply = f"⚠ {detail}"
                elif message.result and message.result.strip() not in reply:  # else it is the last part of it
                    reply = message.result
                log.info("done in %d turns, %d tool calls, cost $%s, usage %s", message.num_turns,
                         session.steps, message.total_cost_usd, message.usage)
        if not finished:
            raise RuntimeError("Claude Code stopped before finishing the task.")
        return self._take_voice(session, reply)

    async def _reset_client(self, session):
        client, session.client = session.client, None
        if client is None:
            return
        try:
            await client.disconnect()
        except Exception:
            log.exception("closing the failed client failed")

    async def _close(self, session):
        if session.task is not None:
            session.task.cancel()
        if session.client is None:
            return
        try:
            if session.busy:
                await session.client.interrupt()
            await session.client.disconnect()
        except Exception:
            log.exception("closing the session failed")
