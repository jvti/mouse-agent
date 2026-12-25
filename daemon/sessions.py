"""One box is one session; and how much of the Claude plan is used."""

import asyncio
import contextlib
import logging
import threading
import time
from datetime import datetime, timedelta

from claude_agent_sdk import ClaudeAgentOptions, ClaudeSDKClient

from accessibility import Accessibility
from desktop import Desktop
from prompts import WEEKDAYS
from shell_bus import BoxShell
from i18n import tr
from settings import UI_LANGUAGE

log = logging.getLogger("mouse-agent")

# What is used of the Claude plan's limits is asked again when the last answer is older than this (s).
USAGE_FRESH = 20
USAGE_HIGH = 80  # percent; from here on it stands out in the box


class Session:
    """One box: a conversation, its model and a cancel switch. Several can be open and at work."""

    def __init__(self, bus, tree, box, model, effort, talk, said=""):
        self.cancel = threading.Event()
        self.box = box  # its number in the extension
        self.shell = shell = BoxShell(bus, box, self.cancel)
        self.model = model
        self.effort = effort
        self.online_model = None  # the one to go back to, while a local one stands in for it
        self.talk = talk  # talk-mode messages of this conversation, after what came before it
        self.said = said  # Mouse Agent's own words that the user opened it to answer, until they do
        self.last_used = time.monotonic()
        self.desktop = Desktop(shell, self.cancel)
        self.accessibility = Accessibility(tree, shell, self.desktop)
        self.client = None  # ClaudeSDKClient, connected on the first command
        self.session_id = None  # the conversation to resume when reconnecting
        self.busy = False
        self.steps = 0  # tool calls in the current command
        self.errors = 0  # failed ones among them
        self.done = []  # names of the tools that worked in it
        self.lost = False  # the model was told that it may be lost
        self.unseen = False  # it clicked or typed and hasn't looked at the screen since
        self.chats = {}  # switch name -> Chat; each models.json model has its own history
        self.task = None  # the running Chat command, cancelled when the session ends
        self.outputs = {}  # command -> its output, of the ones the user wants to see, for the reply
        self.confirm = None  # async (session, question, command) -> refusal text or None
        self.asker = None  # the same, for plugins that always ask (always_ask), also when confirm is None
        self.confirmation = None  # Future for the user's answer while the box is asking
        self.asking = asyncio.Lock()  # one question at a time: Claude can call several tools at once
        self.offer = None  # Future for yes or no to going on offline
        self.spoken = False  # the box holds text from speech
        self.by_voice = False  # the command being answered was spoken
        self.aloud = None  # whether the model wants its reply read aloud; None: it didn't say


class Usage:
    """How much of the Claude plan's limits is used, as /usage in Claude Code shows it. Claude Code
    itself is asked, with no message to a model, so asking uses none of it."""

    def __init__(self, workdir):
        self.workdir = workdir
        self.limits = {}  # rate_limits of the last answer
        self.asked_at = None
        self.lock = asyncio.Lock()

    async def refresh(self):
        async with self.lock:
            if self.asked_at is not None and time.monotonic() - self.asked_at < USAGE_FRESH:
                return
            self.asked_at = time.monotonic()  # also when it fails, not to ask again at once
            client = ClaudeSDKClient(ClaudeAgentOptions(tools=[], setting_sources=[], cwd=self.workdir))
            try:
                async with asyncio.timeout(30):
                    await client.connect()
                    # The SDK has no public call for this yet.
                    answer = await client._query._send_control_request(
                        {"subtype": "get_usage", "skip_behaviors": True})
                self.limits = answer.get("rate_limits") or {}
            except Exception as e:  # only a line in the box; nothing depends on it
                log.warning("asking for the Claude usage failed: %s", e or type(e).__name__)
            finally:
                with contextlib.suppress(Exception):
                    await client.disconnect()

    def _windows(self, model):
        """The limits that count for this model: (name, percent, when it starts over)."""
        weekly = tr("هفتگی {model}", model=model)
        found = [(tr("۵ساعته"), self.limits.get("five_hour")), (tr("هفتگی"), self.limits.get("seven_day")),
                 (weekly, self.limits.get(f"seven_day_{model}"))]
        found += [(weekly, window) for window in self.limits.get("model_scoped") or []
                  if model in str(window.get("display_name")).lower()]
        windows = {}
        for name, window in found:
            if not window or window.get("utilization") is None:
                continue
            resets = window.get("resets_at")
            resets = datetime.fromisoformat(resets).astimezone() if resets else None
            if resets is None or resets > datetime.now().astimezone():  # else the number is old
                windows[name] = (name, round(window["utilization"]), resets)
        return list(windows.values())

    def text(self, model):
        """One short line for the box, and whether a limit is near. Empty when nothing is known."""
        windows = self._windows(model)
        parts = []
        for name, percent, resets in windows:
            until = ""
            if resets:
                # The server's times are a moment before or after the full minute.
                resets += timedelta(seconds=30)
                soon = resets - datetime.now().astimezone() < timedelta(hours=20)
                until = " " + tr("(تا {when})", when=f"{resets:%H:%M}" if soon else tr(WEEKDAYS[resets.weekday()]))
            parts.append(f"{name} {percent}{tr('٪')}{until}")
        line = " · ".join(parts)
        if UI_LANGUAGE == "fa":
            line = line.translate(str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹"))
        return line, any(percent >= USAGE_HIGH for _, percent, _ in windows)
