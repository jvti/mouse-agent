"""Mouse Agent's life: an invisible presence that notices what happens on the computer and,
rarely, says something about it or does something safe.

Every TICK seconds it asks its senses (plugins/senses: battery, temperature, disk space,
downloads, terminal commands, ...) and looks at the reminders and watchers the user asked
for. Changes become events with an importance:

  0, 1  only written in the journal; Mouse Agent knows about them when you talk to it
  2     important: said, within a daily budget, never while you are fullscreen, in
        Do Not Disturb or locked (it waits up to an hour for a better moment)
  3     urgent, or asked for (reminders, watchers): said at once, with no budget, cooldown
        or quiet rule, and aloud even in Do Not Disturb or on the lock screen (the orb waits
        for the unlock). No model is asked: the plain sentence goes out as it is, and the
        event's reflex (power saver on a dying battery) runs right away.

Saying something shows the orb (the extension's Appear) with the sentence next to it,
and reads it aloud. The wording, and whether an important event is worth bringing up
at all, is the model's call; each event also carries a plain sentence for when there
is no model. For a few events the model may also run a safe ready-made action on its
own (power saver on low battery, ...); everything else still needs the user.
"""

import collections
import json
import logging
import os
import re
import subprocess
import threading
import time
from pathlib import Path

from gi.repository import Gio, GLib

import actions
from settings import OWN_LANGUAGE
from i18n import tr

log = logging.getLogger("mouse-agent")

TICK = 20  # seconds between looks around
ON = os.environ.get("MOUSE_AGENT_LIFE", "1") != "0"
BUDGET = int(os.environ.get("MOUSE_AGENT_LIFE_BUDGET", "4"))  # importance-2 sayings per day
VOICE = os.environ.get("MOUSE_AGENT_LIFE_VOICE", "1") != "0"
NAME = " ".join(os.environ.get("MOUSE_AGENT_NAME", "").split()) or "دستیار"
COOLDOWN = 20 * 60  # seconds between two importance-2 sayings
DEFER_LIMIT = 60 * 60  # an importance-2 event waiting for a good moment is dropped after this
ORB_SECONDS = 14

ACTIVE_IDLE = 5 * 60  # idle less than this: the user is at the computer
BREAK_IDLE = 10 * 60  # idle at least this: a break, the work streak starts over
BROKEN_WAIT = 30 * 60  # seconds a sense that failed is left alone

SAY_LINE = re.compile(r"^\W*SAY\s*:\s*(.+)$", re.MULTILINE | re.IGNORECASE)
ACT_LINE = re.compile(r"^\W*ACT\s*:\s*([a-z_0-9]+)\s*(\{.*\})?\s*$", re.MULTILINE | re.IGNORECASE)
SILENT = re.compile(r"^\W*SILENT\b", re.MULTILINE | re.IGNORECASE)

COMPOSE_PROMPT = """\
{persona}

Right now nobody is talking to you. Something happened on the computer and you decide \
whether and how to bring it up. You interrupt the user rarely, so make it count: one \
short sentence (two at most), in informal {language}, said the way you would say it, not \
like a system notification. No greeting formulas unless it is a greeting.

The plain version of what to say is given with the event. Say that in your own voice: \
keep its meaning and every fact in it (numbers, names, what finished or failed), don't \
add advice or questions it doesn't have, and if you can't improve it, use it as it is.

Reply in this format and nothing else:
SAY: <the sentence>
{silent}{acts}"""
SILENT_RULE = ("or, if it really isn't worth interrupting them for, only:\nSILENT\n")
ACTS_RULE = ("\nYou may also do one of these on your own, if it clearly helps; add a line\n"
             "ACT: <name> <JSON arguments>\nand say in your sentence what you did:\n{list}\n")


def _suspended():
    """Seconds this computer has spent suspended since it booted."""
    return time.clock_gettime(time.CLOCK_BOOTTIME) - time.clock_gettime(time.CLOCK_MONOTONIC)


class Life:
    def __init__(self, agent, config_dir, plugins, commands, compose):
        """agent: the daemon's Agent (shell, voice, talk, session); plugins: registry.Registry and
        commands: commands.Commands, for safe actions; compose: async (prompt, text) -> str."""
        self.agent = agent
        self.bus = agent.bus
        self.plugins = plugins
        self.commands = commands
        self.compose_fn = compose
        self.path = config_dir / "life.json"
        self.lock = threading.RLock()
        self.journal = collections.deque(maxlen=40)  # (time, text, importance)
        self.pending = []  # importance >= 2 events waiting for a good moment
        self.state = self._load()
        self.focus = None  # {"app", "title", "fullscreen"} or None when the extension can't say
        self.focus_known = True
        self.idle = 0  # seconds since the user's last key or pointer movement
        self.active = False  # they are at the computer
        self.streak_start = time.time()  # working without a break since then
        self.suspended = _suspended()  # at the last look
        self.last_spoken = 0.0
        self.warned = {}  # key -> day it was last brought up, for once-a-day events
        self.senses = {}  # name -> its Sense
        self.looks_at = {}  # name -> when it looks next

    @property
    def catalog(self):
        """The actions that are switched on right now."""
        return self.plugins.actions

    # ---- state ---------------------------------------------------------------

    def _load(self):
        try:
            state = json.loads(self.path.read_text())
        except (OSError, ValueError):
            state = {}
        state.setdefault("reminders", [])
        state.setdefault("watchers", [])
        state.setdefault("next_id", 1)
        state.setdefault("day", "")
        state.setdefault("spoken", 0)
        state.setdefault("greeted", "")
        return state

    def _save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_name(self.path.name + ".tmp")
        tmp.write_text(json.dumps(self.state, ensure_ascii=False, indent=1))
        tmp.chmod(0o600)
        tmp.replace(self.path)

    def today(self):
        return time.strftime("%Y-%m-%d")

    # ---- the loop ------------------------------------------------------------

    def start(self):
        if not ON:
            log.info("life is off (MOUSE_AGENT_LIFE=0)")
            return
        threading.Thread(target=self._run, daemon=True, name="life").start()
        log.info("life started: budget %d a day, voice %s", BUDGET, "on" if VOICE else "off")

    def _run(self):
        time.sleep(5)
        while True:
            try:
                self.tick()
            except Exception:
                log.exception("life tick failed")
            time.sleep(TICK)

    def tick(self):
        now = time.time()
        with self.lock:
            if self.state["day"] != self.today():
                self.state["day"], self.state["spoken"] = self.today(), 0
                self._save()
        self.focus = self._get_focus()
        self._follow_user(now)
        events = self._ask_senses(now)
        events += self._due_reminders(now)
        events += self._run_watchers(now)
        for event in events:
            self.note(event)
        self._speak_pending(now)

    # ---- senses ---------------------------------------------------------------

    def _follow_user(self, now):
        self.idle = self._idle_seconds()
        self.active = self.idle < ACTIVE_IDLE
        # Asleep, the computer counts no idle time, and waking it is already activity.
        asleep, self.suspended = _suspended() - self.suspended, _suspended()
        if self.idle >= BREAK_IDLE or asleep >= BREAK_IDLE:
            self.streak_start = now

    def _ask_senses(self, now):
        events = []
        classes = self.plugins.senses
        for name in [name for name, sense in self.senses.items() if classes.get(name) is not type(sense)]:
            del self.senses[name]  # switched off, or changed
            self.looks_at.pop(name, None)
        for name, made in classes.items():
            if now < self.looks_at.get(name, 0):
                continue
            self.looks_at[name] = now + made.every
            try:
                if name not in self.senses:
                    self.senses[name] = made(self)
                for event in self.senses[name].look(now):
                    events.append({"may": made.may.get(event["kind"], []), "reflex": made.reflex.get(event["kind"], []), **event})
            except Exception:  # one that fails doesn't stop the others
                log.exception("the sense %s failed", name)
                self.looks_at[name] = now + BROKEN_WAIT
        return events

    def _idle_seconds(self):
        try:
            ms = self.bus.call_sync(
                "org.gnome.Mutter.IdleMonitor", "/org/gnome/Mutter/IdleMonitor/Core",
                "org.gnome.Mutter.IdleMonitor", "GetIdletime", None, GLib.VariantType("(t)"),
                Gio.DBusCallFlags.NONE, 2000, None).unpack()[0]
            return ms / 1000
        except GLib.Error:
            return 0

    def locked(self):
        try:
            return self.bus.call_sync(
                "org.gnome.ScreenSaver", "/org/gnome/ScreenSaver", "org.gnome.ScreenSaver",
                "GetActive", None, GLib.VariantType("(b)"), Gio.DBusCallFlags.NONE, 2000,
                None).unpack()[0]
        except GLib.Error:
            return False

    def _dnd(self):
        try:
            out = subprocess.run(["gsettings", "get", "org.gnome.desktop.notifications", "show-banners"],
                                 capture_output=True, text=True, timeout=5).stdout
            return out.strip() == "false"
        except (OSError, subprocess.SubprocessError):
            return False

    def _get_focus(self):
        try:
            (text,) = self.agent.shell.call("GetFocus", None, (), "(s)", timeout_ms=2000)
            self.focus_known = True
            return json.loads(text) or None
        except (GLib.Error, ValueError):
            self.focus_known = False  # an extension from before GetFocus; log out and in
            return None

    def once(self, key):
        """True the first time a key comes up today."""
        if self.warned.get(key) == self.today():
            return False
        self.warned[key] = self.today()
        return True

    def remember(self, key, value):
        """Keeps something in self.state, also over a restart."""
        with self.lock:
            self.state[key] = value
            self._save()

    # ---- reminders and watchers --------------------------------------------------

    def _new_id(self):
        new = self.state["next_id"]
        self.state["next_id"] += 1
        return new

    def remind(self, args):
        with self.lock:
            text = " ".join(str(args.get("text", "")).split())
            if not text:
                raise ValueError("text is empty")
            if args.get("at"):
                hour, minute = (int(x) for x in str(args["at"]).split(":"))
                if hour > 23:
                    raise ValueError("at must be HH:MM")
                t = time.localtime()
                when = time.mktime((t.tm_year, t.tm_mon, t.tm_mday, hour, minute, 0, 0, 0, -1))
                if when <= time.time():
                    when += 86400
            elif args.get("minutes"):
                when = time.time() + float(args["minutes"]) * 60
            else:
                raise ValueError("give minutes or at")
            reminder_id = self._new_id()
            self.state["reminders"].append({"id": reminder_id, "at": when, "text": text})
            self._save()
            return f"Reminder {reminder_id} set for {time.strftime('%a %H:%M', time.localtime(when))}."

    def watch(self, args):
        with self.lock:
            command = str(args.get("command", "")).strip()
            if not command:
                raise ValueError("command is empty")
            if len(self.state["watchers"]) >= 10:
                raise ValueError("10 watchers are already running; cancel one first")
            watcher_id = self._new_id()
            hours = float(args.get("hours") or 6)
            self.state["watchers"].append({
                "id": watcher_id, "command": command, "until": args.get("until", "success"),
                "say": str(args.get("say", "")), "every": int(args.get("every_seconds") or 30),
                "deadline": time.time() + hours * 3600, "next": 0, "last": None})
            self._save()
            return f"Watcher {watcher_id} started; checks every {int(args.get('every_seconds') or 30)}s for up to {hours:g} h."

    def waiting(self):
        with self.lock:
            lines = [f"reminder {r['id']}: {time.strftime('%a %H:%M', time.localtime(r['at']))} — {r['text']}"
                     for r in self.state["reminders"]]
            lines += [f"watcher {w['id']}: until {w['until']}, every {w['every']}s — {w['command'][:100]}"
                      for w in self.state["watchers"]]
            return "\n".join(lines) or "Nothing is waiting."

    def cancel(self, item_id):
        with self.lock:
            for key in ("reminders", "watchers"):
                items = self.state[key]
                for item in items:
                    if item["id"] == item_id:
                        items.remove(item)
                        self._save()
                        return f"Cancelled {key[:-1]} {item_id}."
            raise ValueError(f"nothing has id {item_id}")

    def _due_reminders(self, now):
        with self.lock:
            due = [r for r in self.state["reminders"] if r["at"] <= now]
            if not due:
                return []
            self.state["reminders"] = [r for r in self.state["reminders"] if r["at"] > now]
            self._save()
        return [{"kind": "reminder", "importance": 3,
                 "text": f"A reminder the user asked for is due now: {r['text']}",
                 "say": tr("یادت باشه: {text}", text=r['text'])} for r in due]

    def _run_watchers(self, now):
        with self.lock:
            due = [w for w in self.state["watchers"] if w["next"] <= now]
        events = []
        for w in due:
            try:
                proc = subprocess.run(["bash", "-c", w["command"]], capture_output=True, text=True,
                                      timeout=60, cwd=Path.home(), stdin=subprocess.DEVNULL)
                code, out = proc.returncode, (proc.stdout + proc.stderr).strip()[-500:]
            except subprocess.TimeoutExpired:
                code, out = 124, "timed out"
            except OSError as e:
                code, out = 127, str(e)
            fired = (w["until"] == "success" and code == 0) or (w["until"] == "failure" and code != 0) \
                or (w["until"] == "change" and w["last"] is not None and out != w["last"])
            with self.lock:
                if w not in self.state["watchers"]:
                    continue  # cancelled meanwhile
                w["last"], w["next"] = out, now + w["every"]
                if fired or now > w["deadline"]:
                    self.state["watchers"].remove(w)
                self._save()
            if fired:
                events.append({"kind": "watcher", "importance": 3,
                               "text": f"Something you were watching for the user happened ({w['until']} of "
                                       f"`{w['command'][:100]}`). Output: {out[-200:]}. Tell them: {w['say']}",
                               "say": w["say"] or tr("اون چیزی که منتظرش بودی اتفاق افتاد.")})
            elif now > w["deadline"]:
                events.append({"kind": "watcher_gave_up", "importance": 2,
                               "text": f"You gave up watching `{w['command'][:100]}`; it didn't happen in time.",
                               "say": tr("منتظر اون چیزی که گفته بودی بودم، ولی اتفاق نیفتاد.")})
        return events

    # ---- the mind -------------------------------------------------------------------

    def note(self, event):
        self.journal.append((time.time(), event["text"], event["importance"]))
        log.info("noticed (%d): %s", event["importance"], event["text"])
        if event["importance"] >= 2:
            event["since"] = time.time()
            self.pending.append(event)

    def journal_prompt(self):
        """What Mouse Agent noticed lately, for the talk prompt."""
        cutoff = time.time() - 12 * 3600
        lines = [f"- {time.strftime('%H:%M', time.localtime(t))} {text}"
                 for t, text, _ in list(self.journal)[-12:] if t >= cutoff]
        if not lines:
            return ""
        return ("\n\nThings you noticed on the computer lately (bring them up only if it fits):\n"
                + "\n".join(lines))

    def _speak_pending(self, now):
        if not self.pending:
            return
        locked = self.locked()
        quiet = locked or self._dnd() or bool((self.focus or {}).get("fullscreen"))
        keep = []
        for event in self.pending:
            if event["importance"] >= 3:
                if not locked:
                    self._urgent(event, voiced=event.get("voiced", False))
                    continue
                if not event.get("voiced"):  # heard now, even on the lock screen
                    event["voiced"] = True
                    self._urgent(event, show=False)
                keep.append(event)  # the orb once they can see it
                continue
            if now - event["since"] > DEFER_LIMIT:
                log.info("dropped, the moment passed: %s", event["text"])
                continue
            if quiet or now - self.last_spoken < COOLDOWN:
                keep.append(event)
                continue
            if self.state["spoken"] >= BUDGET:
                log.info("not said, today's budget is used: %s", event["text"])
                continue
            if self._express(event):
                with self.lock:
                    self.state["spoken"] += 1
                    self._save()
                self.last_spoken = now
        self.pending = keep

    def _context(self):
        f = self.focus or {}
        doing = f"in {f.get('app') or '?'}: {f.get('title', '')[:80]}" if f else "unknown"
        worked = (time.time() - self.streak_start) / 3600
        talk = "\n".join(f"{m['role']}: {m['content'][:150]}" for m in self.agent.talk[-4:]) or "none"
        return (f"Now: {time.strftime('%A %H:%M')}. The user is {doing}. Working for {worked:.1f} h "
                f"without a break.\nYour latest talk with them:\n{talk}")

    def _urgent(self, event, show=True, voiced=False):
        """Says an urgent event at once: its plain sentence, no model, the reflexes run."""
        if not event.get("reflexed"):
            event["reflexed"] = True
            for name, args in event.get("reflex", []):
                if name not in self.catalog or self.catalog[name].confirm:
                    continue
                try:
                    out = actions.run(self.catalog[name], args, self.commands)
                    log.info("reflex: %s %s -> %s", name, args, out[:200])
                    self.journal.append((time.time(), f"You ran {name} {args} yourself.", 0))
                except Exception as e:
                    log.warning("reflex %s failed: %s", name, e)
        text = event["say"]
        if show:
            self.say(text, "alert", voice=not voiced, force_voice=True)
        elif VOICE:
            threading.Thread(target=self.agent.voice.speak, args=(text, True), daemon=True).start()
        log.info("said at once (%s): %s", event["kind"], text)

    def _express(self, event):
        """Decides the words (and maybe a safe action) and says them. Returns whether it spoke."""
        allowed = [n for n in event.get("may", [])
                   if n in self.catalog and not self.catalog[n].confirm]
        text, action = event["say"], None
        try:
            reply = self.compose_fn(self._prompt(event, allowed),
                                    f"What happened: {event['text']}\nPlain version: {event['say']}\n\n{self._context()}")
        except Exception as e:
            log.warning("compose failed, using the plain sentence: %s", e)
            reply = None
        if reply:
            if SILENT.search(reply) and event["importance"] < 3 and not SAY_LINE.search(reply):
                log.info("decided to stay silent about: %s", event["text"])
                return False
            said = SAY_LINE.search(reply)
            if said:
                text = said.group(1).strip()
            act = ACT_LINE.search(reply)
            if act and act.group(1) in allowed:
                try:
                    args = json.loads(act.group(2) or "{}")
                    out = actions.run(self.catalog[act.group(1)], args, self.commands)
                    log.info("acted on its own: %s %s -> %s", act.group(1), args, out[:200])
                    self.journal.append((time.time(), f"You ran {act.group(1)} {args} yourself.", 0))
                    action = act.group(1)
                except Exception as e:
                    log.warning("own action %s failed: %s", act.group(1), e)
        self.say(text, "alert" if event["importance"] >= 3 else "calm")
        log.info("said (%s%s): %s", event["kind"], f", did {action}" if action else "", text)
        return True

    def _prompt(self, event, allowed):
        acts = ""
        if allowed:
            acts = ACTS_RULE.format(list="\n".join(self.catalog[n].signature() for n in allowed))
        return COMPOSE_PROMPT.format(persona=self.agent.persona(),
                                     silent="" if event["importance"] >= 3 else SILENT_RULE,
                                     acts=acts, language=OWN_LANGUAGE)

    def aloud(self, text):
        """Only the voice, when the user wants to hear what Mouse Agent says on its own."""
        if VOICE:
            threading.Thread(target=self.agent.voice.speak, args=(text, False), daemon=True).start()

    def say(self, text, mood="calm", voice=True, force_voice=False):
        """Shows the orb with the sentence, reads it aloud, and keeps it in the talk.
        force_voice: aloud even in Do Not Disturb, for urgent things."""
        try:
            self.agent.shell.call("Appear", "(ssi)", (text, mood, ORB_SECONDS), timeout_ms=3000)
        except GLib.Error as e:  # an extension from before the orb; log out and in
            log.info("no orb (%s); using a notification", e.message)
            subprocess.run(["notify-send", "-a", NAME, NAME, text], timeout=5, check=False)
        if voice and VOICE and (force_voice or not self._dnd()):
            threading.Thread(target=self.agent.voice.speak, args=(text, force_voice), daemon=True).start()
        self.agent.remember_said(text)
