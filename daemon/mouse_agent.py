#!/usr/bin/env python3
"""Mouse Agent daemon: lets a model drive the desktop through the GNOME Shell extension.

The extension (mouse-agent@local) emits a ``Command`` signal when the user
submits a prompt and ``SessionEnded`` when they close its box. Each
session is one Claude Code conversation (Claude Agent SDK), so it runs on the
user's Claude subscription login rather than a paid API key. Claude gets a set
of computer tools whose screenshots and input actions the extension executes
over D-Bus. History is kept for the whole session, so follow-ups have context.

Models listed in models.json run through openai_backend instead, with the same tools.
"""

import asyncio
import json
import logging
import os
import re
import tempfile
import threading
import time

from gi.repository import GLib, Gio

import life
import registry
import runtime
import self_upgrade
from a11y import UiTree
from approvals import is_no, is_yes
from asking import Asking
from commands import Commands, JOBS
from conversation import Conversation
from local_models import LocalModels
from model_config import CHAT_MODELS, LAST_MODEL_PATH, add_for_keys, last_model, load_models, parse_settings
from offline import Offline
from openai_backend import models_to_try
from prompts import persona, plain
from sessions import Session, Usage
from settings import CONFIG_DIR, EFFORT, MODEL, PLUGIN_LIST, SPEAK, SWAP_IDLE, TALK_MESSAGES
from shell_bus import AGENT_BUS_NAME, INTERFACE, OBJECT_PATH, SHELL_BUS_NAME, ShellClient
from speech import Loading, Voice
from tool_runner import HANDS_OF
from i18n import tr

log = logging.getLogger("mouse-agent")

INHIBIT_SUSPEND_AND_IDLE = 4 | 8  # GsmInhibitorFlag
# What the box gets of a command's output with an extension from before it had a place for it.
OLD_BOX_LINES = 25
TERMINAL_CODES = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)|[\x00-\x08\x0b-\x1f\x7f]")


class Agent(Asking, Offline, LocalModels, Conversation):
    """The service: the boxes' signals come in here, and each box's command is run."""

    def __init__(self):
        self.bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        self.shell = ShellClient(self.bus)
        self.tree = UiTree()
        self.model = last_model()  # the last one chosen: a new box starts with it
        self.effort = EFFORT
        self.talk = []  # talk-mode messages; outlives sessions, like a friend's memory of today
        self.jobs = JOBS
        self.persona = persona
        self.sessions = {}  # box number -> Session
        self.loading = Loading(self.shell)
        self.voice = Voice(self.shell, self.loading)
        self.voice.pick_stt = self._pick_stt
        self.voice.offer_offline = self._offer_offline
        self.voice.needs_whisper = self._needs_whisper
        # What goes on locally until the last box is closed, because the user said so when its online
        # service didn't answer: "main", "stt", "tts". And what they declined.
        self.offline = self.voice.offline
        self.declined = set()
        self.answered_at = 0.0  # when the online main model last answered
        self.last_used = time.monotonic() - SWAP_IDLE
        self.sync_timer = None
        self.sync_lock = threading.Lock()  # one change of the models in memory at a time
        self.workdir = tempfile.mkdtemp(prefix="mouse-agent-")
        self.usage = Usage(self.workdir)
        self.loop = asyncio.new_event_loop()
        threading.Thread(target=self.loop.run_forever, daemon=True).start()

    def remember_said(self, text):
        """Something Mouse Agent said on its own becomes part of the talk, so a reply makes sense."""
        self.talk.append({"role": "assistant", "content": text})
        del self.talk[:-TALK_MESSAGES]

    def life(self):
        return runtime.LIFE

    def busy(self):
        return any(session.busy for session in list(self.sessions.values()))

    def _session(self, box, said=""):
        """The session of a box; a new one for a box not heard of yet."""
        session = self.sessions.get(box)
        if session is None:
            runtime.PLUGINS.refresh()  # a plugin added, changed or switched since the last box
            talk = list(self.talk)
            if said and not (talk and talk[-1] == {"role": "assistant", "content": said}):
                talk.append({"role": "assistant", "content": said})
            session = self.sessions[box] = Session(self.bus, self.tree, box, self.model, self.effort, talk, said)
            session.asker = self._confirm
        return session

    def _save_last_model(self, session):
        if session.online_model:  # only standing in
            return
        try:
            LAST_MODEL_PATH.write_text(json.dumps({"model": session.model, "default": MODEL}) + "\n")
        except OSError as e:
            log.warning("can't save the last model: %s", e)

    def start(self):
        runtime.LIFE = life.Life(self, CONFIG_DIR, runtime.PLUGINS, Commands(threading.Event()), self._compose)
        runtime.LIFE.start()
        runtime.UPGRADE = self_upgrade.Upgrade(self, is_yes, is_no)
        runtime.UPGRADE.start()
        Gio.bus_own_name_on_connection(self.bus, AGENT_BUS_NAME, Gio.BusNameOwnerFlags.NONE,
                                       None, lambda *_: log.error("lost bus name %s", AGENT_BUS_NAME))
        self.bus.signal_subscribe(None, INTERFACE, None, OBJECT_PATH, None,
                                  Gio.DBusSignalFlags.NONE, self._on_signal)
        log.info("ready (model %s, effort %s)", self.model, self.effort)
        self.sync_models(1.5)  # once the extension knows this service by its name
        threading.Thread(target=self._models_for_keys, daemon=True, name="auto-models").start()
        GLib.MainLoop().run()

    def _models_for_keys(self):
        """A model in Tab for each API key the user put in (model_config.add_for_keys); asks the services, so not
        before the service is ready."""
        try:
            if not add_for_keys(CONFIG_DIR / "models.json"):
                return
        except Exception:
            log.exception("auto models failed")
            return
        CHAT_MODELS.update(load_models(CONFIG_DIR / "models.json"))
        for session in list(self.sessions.values()):
            self._push_models(session)

    def _inhibit_idle(self):
        """Keeps the screen from locking and the system from suspending on idle. Returns a cookie."""
        try:
            return self.bus.call_sync(
                "org.gnome.SessionManager", "/org/gnome/SessionManager", "org.gnome.SessionManager",
                "Inhibit", GLib.Variant("(susu)", ("mouse-agent", 0, "Running a task", INHIBIT_SUSPEND_AND_IDLE)),
                GLib.VariantType("(u)"), Gio.DBusCallFlags.NONE, 5000, None).unpack()[0]
        except GLib.Error as e:
            log.warning("could not inhibit idle: %s", e.message)
            return None

    def _uninhibit_idle(self, cookie):
        if cookie is None:
            return
        try:
            self.bus.call_sync(
                "org.gnome.SessionManager", "/org/gnome/SessionManager", "org.gnome.SessionManager",
                "Uninhibit", GLib.Variant("(u)", (cookie,)), None, Gio.DBusCallFlags.NONE, 5000, None)
        except GLib.Error as e:
            log.warning("could not release the idle inhibitor: %s", e.message)

    def _shell_owner(self):
        try:
            return self.bus.call_sync(
                "org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus",
                "GetNameOwner", GLib.Variant("(s)", (SHELL_BUS_NAME,)),
                GLib.VariantType("(s)"), Gio.DBusCallFlags.NONE, 5000, None).unpack()[0]
        except GLib.Error:
            return None

    def _on_signal(self, _conn, sender, _path, _iface, signal, params):
        # Anyone on the session bus can emit signals; only trust gnome-shell.
        if sender != self._shell_owner():
            log.warning("ignoring %s from %s", signal, sender)
            return
        values = params.unpack() if params is not None else ()
        # The box comes first. An extension from before there were several doesn't say it.
        box = None
        if len(values) == self.SIGNALS.get(signal, 0) and values:
            box, *values = values
        if signal in ("Command", "SessionStarted", "VoiceStart"):
            self.last_used = time.monotonic()
        if signal == "OfferAnswer":
            session = self.sessions.get(box)
            if session and session.offer is not None:
                self.loop.call_soon_threadsafe(self._answer, session.offer, values[0])
        elif signal == "Command":
            session = self._session(box)
            session.last_used = time.monotonic()
            if session.confirmation is not None:
                session.spoken = False  # a spoken yes or no isn't the next command
                self.loop.call_soon_threadsafe(self._answer, session.confirmation, values[0])
                return
            if session.busy:
                return
            session.busy = True
            asyncio.run_coroutine_threadsafe(self._run_task(session, values[0]), self.loop)
        elif signal == "VoiceStart":
            self.voice.start(self._session(box))
        elif signal == "VoiceStop":
            session = self.voice.session
            if session is None:
                return

            def finish():
                # Set before the text goes out: with VOICE_SEND its command arrives at once.
                before, session.spoken = session.spoken, True
                if not self.voice.finish():
                    session.spoken = before
            threading.Thread(target=finish, daemon=True).start()
        elif signal == "SessionStarted":
            if box in self.sessions:  # the shell started over and counts from one again
                self._end(box)
            session = self._session(box, values[0] if values else "")
            log.info("box %s opened%s", box, " to answer what I said" if session.said else "")
            self._push_models(session)
            if runtime.UPGRADE:
                runtime.UPGRADE.opened(session, values[0] if values else "")
            # Ollama drops the model after a while without use; have it back by the first message.
            if self._local_model():
                self.sync_models()
        elif signal == "SetModel":
            # Tab in the box. Not while a task runs or a command waits for approval.
            session = self._session(box)
            if session.busy or values[0] not in self._model_names():
                self._push_models(session)
                return
            asyncio.run_coroutine_threadsafe(self._switch_model(session, values[0]), self.loop)
        elif signal == "SessionEnded":
            self._end(box)

    # How many values each signal has, with the box's number.
    SIGNALS = {"Command": 2, "SetModel": 2, "OfferAnswer": 2, "VoiceStart": 1, "SessionStarted": 2, "SessionEnded": 1}

    def _end(self, box):
        """The box was closed: its session is over, and the task in it. The others go on."""
        session = self.sessions.pop(box, None)
        if session is None:
            return
        log.info("session ended (box %s, %d left)", box, len(self.sessions))
        session.cancel.set()
        if session.confirmation is not None:
            self.loop.call_soon_threadsafe(self._answer, session.confirmation, "نه")
        if session.offer is not None:
            self.loop.call_soon_threadsafe(self._answer, session.offer, False)
        if self.voice.session is session:
            self.voice.stop_recording()
        if self.voice.speaking_for is session or not self.sessions:
            self.voice.stop_speaking()
        asyncio.run_coroutine_threadsafe(self._close(session), self.loop)
        if not self.sessions:
            self._back_online()
        self.sync_models()

    async def _run_task(self, session, text):
        log.info("command (box %s): %s", session.box, text.replace("\n", " ⏎ "))
        self.voice.stop_speaking()
        session.by_voice, session.spoken = session.spoken, False
        session.aloud = None
        reply = ""
        session.steps = session.errors = 0
        session.done = []
        session.unseen = session.lost = False
        session.outputs = {}
        inhibitor = self._inhibit_idle()
        try:
            model, effort, text = parse_settings(text)
            await self._apply_settings(session, model or session.model, effort or session.effort)
            reply = await self._ask_main(session, text) if text else await self._status(session)
            if text and not reply.startswith("⚠"):
                self._save_last_model(session)
        except Exception as e:  # keep the daemon alive and tell the user
            if session.cancel.is_set():
                return
            log.exception("task failed")
            reply = f"⚠ {e}"
            session.session_id = None
            await self._reset_client(session)  # it can't be reused; the next command reconnects
        finally:
            session.busy = False
            HANDS_OF.free(session)
            self.last_used = session.last_used = time.monotonic()
            self._uninhibit_idle(inhibitor)
        if session.cancel.is_set():
            return
        self._push_models(session)  # a switch in the command may have changed it
        try:
            self._finish(session, plain(reply).strip() or tr("✓ انجام شد"))
        except GLib.Error as e:
            log.warning("Finish failed: %s", e.message)
        aloud = session.by_voice if session.aloud is None or SPEAK != "auto" else session.aloud
        if SPEAK == "auto":
            log.info("read aloud: %s (model: %s, spoken command: %s)", aloud, session.aloud, session.by_voice)
        if reply.strip() and SPEAK != "never" and (SPEAK == "always" or aloud):
            threading.Thread(target=self.voice.speak, args=(reply.strip(), False, session), daemon=True).start()
        if runtime.UPGRADE:
            await runtime.UPGRADE.after_task(session, reply.strip())

    def _finish(self, session, reply):
        """Puts the reply in the box, with the output of the commands the user wants to see."""
        shown = [(command, TERMINAL_CODES.sub("", out).strip("\n")) for command, out in session.outputs.items()
                 if out != "OK"]
        if not shown:
            session.shell.call("Finish", "(s)", (reply,))
            return
        # Which output is whose only matters when there are several.
        output = shown[0][1] if len(shown) == 1 else "\n\n".join(f"$ {command}\n{out}" for command, out in shown)
        try:
            session.shell.call("FinishWithOutput", "(ss)", (reply, output))
        except GLib.Error as e:  # an extension from before it
            log.info("FinishWithOutput failed: %s", e.message)
            lines = output.splitlines()
            rest = "\n" + tr("… و {count} خط دیگر", count=len(lines) - OLD_BOX_LINES) if len(lines) > OLD_BOX_LINES else ""
            session.shell.call("Finish", "(s)", (f"{reply}\n\n" + "\n".join(lines[:OLD_BOX_LINES]) + rest,))

    async def _apply_settings(self, session, model, effort):
        if (model, effort) == (session.model, session.effort):
            return
        if model != session.model:
            session.online_model = None  # the user's own choice now
        session.model, session.effort = model, effort
        if not session.online_model:
            self.model = model  # and what the next box starts with
        self.effort = effort
        log.info("now using model %s, effort %s", model, effort)
        self.sync_models(2)
        # Effort is fixed per connection; the next command reconnects and resumes the conversation.
        await self._reset_client(session)

    def _model_names(self):
        """In the order Tab goes through them."""
        return ["sonnet", "haiku", "opus", *CHAT_MODELS]

    def _push_models(self, session):
        """Tells the box which models Tab goes through and which one is on."""
        try:
            session.shell.call("SetModels", "(ass)", (self._model_names(), session.model))
        except GLib.Error as e:
            log.warning("SetModels failed: %s", e.message)
            return
        self._push_usage(session)
        if session.model not in CHAT_MODELS:
            asyncio.run_coroutine_threadsafe(self._refresh_usage(session), self.loop)

    def _push_usage(self, session):
        """Shows what is known of the Claude plan's use, or with another model nothing."""
        text, high = ("", False) if session.model in CHAT_MODELS else self.usage.text(session.model)
        try:
            session.shell.call("SetUsage", "(sb)", (text, high))
        except GLib.Error as e:  # the session is over, or an extension from before this
            log.debug("SetUsage failed: %s", e.message)

    async def _refresh_usage(self, session):
        await self.usage.refresh()
        self._push_usage(session)

    async def _switch_model(self, session, name):
        await self._apply_settings(session, name, session.effort)
        self._push_models(session)

    async def _status(self, session):
        if session.model in CHAT_MODELS:
            return f"⚙ {session.model} ({models_to_try(CHAT_MODELS[session.model])[0]})"
        await self.usage.refresh()
        usage, _ = self.usage.text(session.model)
        return f"⚙ {session.model} · effort {session.effort}" + (f"\n{usage}" if usage else "")


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    # An API key in the environment would make Claude Code bill the API instead of the plan.
    for var in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN"):
        os.environ.pop(var, None)
    CHAT_MODELS.update(load_models(CONFIG_DIR / "models.json"))
    runtime.PLUGINS = registry.installed(CONFIG_DIR, PLUGIN_LIST)
    Agent().start()


if __name__ == "__main__":
    main()
