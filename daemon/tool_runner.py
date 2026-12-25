"""Runs the tools a model calls: approval, whose turn it is at the mouse, batches, errors, the log."""

import asyncio
import logging
import os
import re
import subprocess

from PIL import Image
from claude_agent_sdk import create_sdk_mcp_server, tool
from gi.repository import GLib

import ocr
import runtime
import self_upgrade
from a11y import ElementError
from actions import ActionPlugin
from approvals import ASK, Refused, X11_TOOLS, approval, check_command
from commands import Commands, JOBS
from desktop import image_content
from notes import MEMORY
from plugin import Context
from prompts import SAID_NO, language_of
from settings import MAX_BATCH
from shell_bus import Cancelled
from i18n import tr

log = logging.getLogger("mouse-agent")

# Tool calls per command. Every step re-sends the conversation, so this bounds the cost.
MAX_STEPS = int(os.environ.get("MOUSE_AGENT_MAX_STEPS", "60"))


def session_tools(session):
    """Every plugin that is switched on, as name -> (description, schema, plugin)."""
    ctx = Context(plugins=runtime.PLUGINS, cancel=session.cancel, shell=session.shell, desktop=session.desktop,
                  accessibility=session.accessibility, commands=Commands(session.cancel), jobs=JOBS, memory=MEMORY,
                  life=runtime.LIFE, upgrade=runtime.UPGRADE)
    return {name: (tool.description, tool.schema, tool) for name, tool in runtime.PLUGINS.make(ctx).items()}


def chat_tools(tools, asks):
    """The tools as a models.json model sees them: it has to say whether a command's output is for
    the user, and with asks, what to ask them before a command runs."""
    changed = dict(tools)
    for name in ("run_command", *(("job_start", "watch", "wait_until") if asks else ())):
        if name not in tools:
            continue
        desc, schema, plugin = tools[name]
        properties, required = dict(schema["properties"]), list(schema.get("required", []))
        if name == "run_command":
            required.append("show")
        if asks:
            properties["ask"] = ASK
            if name != "wait_until":  # only its command needs a yes
                required.append("ask")
        schema = {**schema, "properties": properties, **({"required": required} if required else {})}
        changed[name] = (desc, schema, plugin)
    return changed


def claude_tools(tools):
    """The tools as Claude sees them. They are fixed per connection while only spoken commands
    ask, so ask is optional here and ASK_RULE says when it is needed."""
    changed = dict(tools)
    for name in ("run_command", "job_start", "watch", "wait_until"):
        if name in tools:
            desc, schema, plugin = tools[name]
            changed[name] = (desc, {**schema, "properties": {**schema["properties"], "ask": ASK}}, plugin)
    return changed


def is_action(tools, name):
    """Whether a tool is one of the ready-made actions (not find_action or run_action)."""
    return name in tools and isinstance(tools[name][2], ActionPlugin)


TOOL_ERRORS = (GLib.Error, KeyError, ValueError, TypeError, OSError, ElementError, ocr.OcrError,
               subprocess.SubprocessError)


def error_text(e):
    msg = e.message if isinstance(e, GLib.Error) else str(e)
    if msg.startswith("GDBus.Error:"):  # "GDBus.Error:<name>: <text>"
        msg = msg.split(": ", 1)[-1]
    return msg


# After a blind plugin the model has to look, with one that looks, before its last reply; small models
# otherwise say "done" about clicks that did nothing.
SENT = "Sent. Whether it had the effect you want isn't checked."
QUOTED = re.compile(r"'[^']*'|\"[^\"]*\"|«[^»]*»")


def log_tool(name, args, out):
    """Logs that a tool ran and how it went, without what was typed, read or on the screen."""
    if isinstance(out, Image.Image):
        result = "image"
    elif out.startswith("Error:"):
        result = QUOTED.sub("…", out.split(". ")[0].split("\n")[0])[:160]
    else:
        result = "ok" if out in ("OK", SENT) else f"ok, {len(out)} characters"
    where = f" {args['coordinate']}" if args.get("coordinate") else ""
    log.info("tool %s%s: %s", name if name != "run_action" else f"run_action {args.get('name')}", where, result)


class Hands:
    """Who has the mouse and keyboard: one task at a time, from its first use of them to its end,
    or two tasks would click into each other's windows. Only used on the agent's loop."""

    def __init__(self):
        self.owner = None

    async def take(self, session):
        if self.owner not in (None, session):
            session.shell.status(tr("⏳ منتظر کار دیگرم که موس و کیبورد دستش است"))
            while self.owner not in (None, session):
                if session.cancel.is_set():
                    raise Cancelled()
                await asyncio.sleep(0.2)
        self.owner = session

    def free(self, session):
        if self.owner is session:
            self.owner = None


HANDS_OF = Hands()


async def execute(session, shell, tools, name, args):
    """Runs one tool call (not batch). Raises Refused, Cancelled or one of TOOL_ERRORS."""
    if name == "run_action" and args.get("name") in tools and not is_action(tools, args["name"]):
        # Small models call the other tools this way too.
        name, args = args["name"], args.get("args") if isinstance(args.get("args"), dict) else {}
    if name not in tools or name == "batch":  # run_batch does that one
        raise ValueError(f"no tool named {name}")
    plugin = tools[name][2]
    if name in ("run_command", "job_start") and X11_TOOLS.search(str(args.get("command", ""))):
        raise ValueError("wmctrl and xdotool don't work on this desktop; nothing ran. Use list_windows, "
                         "close_all_windows, window_action, click_text, type and key instead.")
    confirm = session.confirm or (session.asker if plugin.always_ask else None)
    asked = approval(tools, name, args) if confirm else None
    if asked is not None:
        refusal = await confirm(session, *asked)
        if refusal:
            if not refusal.said:
                shell.status(tr("✋ انجام نشد"))
            raise refusal
    if plugin.hands:
        await HANDS_OF.take(session)
    elif name == "wait_until":  # that can be half an hour; the next click takes them again
        HANDS_OF.free(session)
    shell.status(tr(plugin.status(args)))
    try:
        out = await asyncio.to_thread(plugin.run, args)
    except (Cancelled, Refused):
        raise
    except TOOL_ERRORS as e:
        log_tool(name, args, f"Error: {type(e).__name__}")
        raise
    except Exception as e:  # a plugin of the user's can fail in any way
        log.exception("plugin %s failed", name)
        raise ValueError(f"the plugin {name} is broken ({type(e).__name__}: {e})") from e
    if not isinstance(out, (str, Image.Image)):
        out = "OK" if out is None else str(out)
    if plugin.looks and not args.get("command"):  # a command doesn't see what a click did
        session.unseen = False
    elif plugin.blind and not (isinstance(out, str) and out.startswith("Error:")):
        session.unseen = True
        if out == "OK":
            out = SENT
    log_tool(name, args, out)
    if name == "run_command" and args.get("show") is True:
        session.outputs.pop(args["command"], None)  # run again: the new one counts, in its place
        session.outputs[args["command"]] = out
        if out != "OK":
            return out + "\n\n[The user will see this output under your reply.]"
    return out


async def run_batch(session, shell, tools, actions):
    """Runs batch's actions in order up to the first failure. Returns (MCP content, failed)."""
    if not isinstance(actions, list) or not actions:
        raise ValueError("actions must be a non-empty list")
    if len(actions) > MAX_BATCH:
        raise ValueError(f"at most {MAX_BATCH} actions per batch")
    lines, image, failed = [], None, False
    for i, item in enumerate(actions, 1):
        if not isinstance(item, dict):
            lines.append(f"{i}. Error: an action must be an object with a tool name.")
            failed = True
            break
        # Small models also write {"name": ..., "args": {...}}.
        name = item.get("tool") or item.get("name")
        args = {k: v for k, v in item.items() if k != ("tool" if item.get("tool") else "name")}
        if name in tools and name != "run_action" and isinstance(args.get("args"), dict):
            args = args["args"]
        try:
            check_command(name, args)
            out = await execute(session, shell, tools, name, args)
        except Refused as e:
            if e.said:  # with what ran before it, so it isn't done twice
                done = ["\n\nAlready done in this batch:", *lines] if lines else []
                raise Refused("\n".join([str(e), *done]), said=True) from None
            if e.no:
                raise
            out, failed = str(e), True
        except TOOL_ERRORS as e:
            log.warning("%s failed: %s", name, error_text(e))
            out, failed = f"Error: {error_text(e)}", True
        if isinstance(out, Image.Image):
            image, out = out, "image attached"
        elif out.startswith("Error:"):  # click_text reports misses as text
            failed = True
        lines.append(f"{i}. {name}: {out}")
        if failed:
            break
    if failed and len(lines) < len(actions):
        lines.append(f"Stopped here; the other {len(actions) - len(lines)} actions did not run.")
    content = [{"type": "text", "text": "\n".join(lines)}]
    if image is not None:
        content.append(image_content(image))
    return content, failed


async def run_tool(session, shell, tools, name, args):
    """Runs one tool call and returns its result in MCP form. Once per command, when it looks like
    the model is lost, the result also says that there is the self-upgrade."""
    result = await _run_tool(session, shell, tools, name, args)
    session.errors += bool(result.get("is_error")) or result["content"][0].get("text", "").startswith("Error:")
    if ("self_upgrade" in tools and not session.lost and not result.get("user_said") and "reply" not in result
            and (session.steps >= self_upgrade.LOST_STEPS or session.errors >= self_upgrade.LOST_ERRORS)):
        session.lost = True
        log.info("the model may be lost (%d steps, %d errors)", session.steps, session.errors)
        result["content"].append({"type": "text", "text": self_upgrade.LOST_HINT.strip()})
    return result


def note_done(session, name, result):
    """Keeps the names of the tools that worked, to say what was done if the model stops answering."""
    if not result.get("is_error") and not result["content"][0].get("text", "").startswith("Error:") \
            and name not in session.done:
        session.done.append(name)


def done_note(session):
    """What the tools did before the model stopped answering, in the user's words, or ""."""
    tools = runtime.PLUGINS.tools  # one that only looked has no did
    did = [tools[name].did for name in session.done if name in tools]
    did = list(dict.fromkeys(tr(label) for label in did if label))
    return tr(" ولی قبل از قطع شدن این‌ها انجام شده بود: {done}.", done=tr("، ").join(did)) if did else ""


async def _run_tool(session, shell, tools, name, args):
    session.steps += 1
    if session.steps > MAX_STEPS:
        return {"content": [{"type": "text", "text": "Step limit reached. Stop now and tell "
                             "the user what is done and what is left."}], "is_error": True}
    try:
        if name == "batch":
            content, failed = await run_batch(session, shell, tools, args.get("actions"))
            return {"content": content, "is_error": True} if failed else {"content": content}
        check_command(name, args)
        out = await execute(session, shell, tools, name, args)
    except Cancelled:
        return {"content": [{"type": "text", "text": "Cancelled by the user."}], "is_error": True}
    except Refused as e:
        result = {"content": [{"type": "text", "text": str(e)}], "is_error": True}
        if e.said:
            result["user_said"] = True
        if e.no:  # ends the turn of a models.json model; some say they will do it all the same
            result["reply"] = SAID_NO[language_of(e.answer)]
        return result
    except TOOL_ERRORS as e:
        msg = error_text(e)
        log.warning("%s failed: %s", name, msg)
        shell.status(f"⚠ {msg}")
        return {"content": [{"type": "text", "text": f"Error: {msg}"}], "is_error": True}
    if isinstance(out, Image.Image):
        return {"content": [image_content(out)]}
    return {"content": [{"type": "text", "text": out}]}


def tool_server(session, shell, tools):
    def make(name, description, schema):
        @tool(name, description, schema)
        async def handler(args):
            result = await run_tool(session, shell, tools, name, args)
            note_done(session, name, result)
            return {key: value for key, value in result.items() if key in ("content", "is_error")}
        return handler

    return create_sdk_mcp_server("computer", tools=[make(name, desc, schema)
                                                    for name, (desc, schema, _) in tools.items()])
