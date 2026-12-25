"""What a plugin is. Everything Mouse Agent can do is one file in plugins/<category>/, named like what it adds:

  audio/volume_set.json   a tool that is only a bash command (format: top of actions.py)
  mouse/scroll.py         a tool that needs code: a class named Tool
  senses/battery.py       something Mouse Agent notices by itself: a class named Sense
  ears/groq.py            a service that turns speech into text: a class named Ear
  voices/edge.py          a service that reads replies aloud: a class named Voice

What Mouse Agent looks like is made of plugins too, in JavaScript: see looks.js in the extension.

A tool:

    from plugin import Plugin

    class Tool(Plugin):
        title = "شمردن کلمه‌ها"                      # in the settings window
        description = "Count the words of a text."    # what the model reads; short
        schema = {"type": "object", "required": ["text"], "properties": {"text": {"type": "string"}}}

        def run(self, args):
            return str(len(args["text"].split()))

run works in a thread of its own and returns text or a PIL image. "Error: ..." or a ValueError tells
the model what went wrong. self.ctx has what the tools share (see Context). Your own plugins go in
~/.config/mouse-agent/plugins/<category>/; registry.py finds and loads them all.
"""

import os

import api_keys
from i18n import tr

NO_ARGS = {"type": "object", "properties": {}}
# Parts that the schemas of several tools share. POINT's text is changed for models with a 0-1000 grid.
POINT = {"type": "array", "items": {"type": "integer"}, "minItems": 2, "maxItems": 2,
         "description": "[x, y] in screenshot pixels"}
MODIFIERS = {"type": "string", "description": "Modifier keys held during the action, e.g. 'ctrl' or 'ctrl+shift'"}
CLICK = {"type": "object", "properties": {"coordinate": POINT, "text": MODIFIERS}}
ELEMENT = {"type": "integer", "description": "element id from the latest read_ui"}


class Context:
    """What plugins work with, one per session. Anything may be None where it doesn't exist."""

    def __init__(self, plugins=None, cancel=None, shell=None, desktop=None, accessibility=None, commands=None,
                 jobs=None, memory=None, life=None, upgrade=None):
        self.plugins = plugins              # registry.Registry
        self.cancel = cancel                # threading.Event, set when the user stops the task
        self.shell = shell                  # shell_bus.BoxShell: calls to the GNOME extension
        self.desktop = desktop              # desktop.Desktop: mouse, keyboard, screenshots, OCR
        self.accessibility = accessibility  # accessibility.Accessibility: windows and their widgets
        self.commands = commands            # commands.Commands: bash, stopped with the task
        self.jobs = jobs                    # commands.Jobs: bash in the background
        self.memory = memory                # notes.Memory
        self.life = life                    # life.Life: reminders and watchers
        self.upgrade = upgrade              # self_upgrade.Upgrade


class Settings:
    """A plugin's own settings, which the «پلاگین‌ها» page of the settings window shows next to it (pluginsPage.js).
    The window can't load Python, so they are data; the registry lists them. Each is a dict:

      {"kind": "group", "title": ..., "text": ...}            starts a new group of rows
      {"kind": "text" | "secret", "env": "NAME", "title": ..., "pattern": regex, "problem": "why it doesn't fit"}
      {"kind": "choice", "env": ..., "title": ..., "default": "a", "options": [["a", "Persian label"], ...]}
      {"kind": "switch", "env": ..., "title": ..., "default": "1"}
      {"kind": "number", "env": ..., "title": ..., "default": 5, "min": 1, "max": 60, "step": 1}
      {"kind": "status", "id": ..., "title": ...}             a line its setting(id) fills in when the page opens
      {"kind": "action", "id": ..., "title": ..., "input": "text" | "secret" | None, "danger": bool}
                                                              an entry, or a button without input; runs setting(id)

    Any of them may have "subtitle", and "hidden": true until a setting() result shows it. The ones with env are
    lines of ~/.config/mouse-agent/env and need the service restarted (the window's «اعمال»). Everything visible is
    Persian; env names are the plugin's own, e.g. TELEGRAM_API_ID."""

    settings = []

    @classmethod
    def setting(cls, ident, value):
        """What a status or an action of settings does, in a process of its own (plugin_settings.py). value: what was
        typed, "" for none. Returns {"say": a line for the user (tr()), "status": {id: text}, "show": [ids],
        "hide": [ids]}, any of them."""
        return {"say": tr("این پلاگین کاری برای این تنظیم ندارد")}


class Plugin(Settings):
    # Filled in by the registry, from the file's place.
    name = ""
    category = ""
    source = None

    title = ""        # Persian, a few words, for the settings window
    description = ""
    schema = NO_ARGS
    icon = "🖱"       # before the line the box shows while it runs
    did = None        # Persian, what it did («کلیک»), if that is worth telling when the model drops out (tr())
    confirm = False   # the user has to say yes before it runs
    ask = ""          # the question then, in Persian (tr(); i18n/en.json has its English)
    always_ask = False  # asks also where tools usually run unasked (a typed command to Claude): it speaks for
                        # the user to other people, e.g. sends a message in their name
    core = False      # part of how the others are called: can't be switched off or replaced
    hands = False     # uses the one mouse, keyboard and focused window: one task at a time
    blind = False     # its result only says that input was sent, so the model has to look afterwards
    looks = False     # shows the model what is there now
    image = False     # returns an image, so it is left out for models that can't see
    needs = ()        # names in Context without which it is left out

    def __init__(self, ctx):
        self.ctx = ctx

    @classmethod
    def missing(cls):
        """The programs it needs that aren't installed."""
        return []

    def status(self, args):
        """The line the box shows while it runs."""
        if "element" in args:
            return f"{self.icon} {self.name} #{args['element']}"
        return f"{self.icon} {self.name} {args.get('coordinate') or ''}".rstrip()

    def approval(self, args):
        """(question, what runs) for the user to approve first, or None. A self-upgrade can't change or
        override this; a plugin that should ask sets confirm."""
        return (tr(self.ask), self.status(args)) if self.confirm else None

    def run(self, args):
        raise NotImplementedError


class Sense(Settings):
    """Something Mouse Agent notices on the computer by itself; life.py asks it every few seconds. What it
    finds becomes an event: {"kind": ..., "importance": 0-3 (see life.py), "text": for the model and
    the journal, "say": the plain Persian sentence}."""

    name = category = ""
    source = None
    title = ""
    core = False
    every = 0    # seconds between looks; 0: each time
    may = {}     # kind -> names of tools the model may run on its own then
    reflex = {}  # kind -> [(tool, arguments)] run at once, with no one asked

    def __init__(self, life):
        self.life = life  # life.Life: focus, idle, streak_start, once(key), today(), state, agent

    @classmethod
    def missing(cls):
        return []

    def look(self, now):
        """The events since the last look, as a list."""
        raise NotImplementedError


class Service(Settings):
    """What an Ear and a Voice have in common."""

    name = category = ""
    source = None
    core = False
    title = ""
    label = ""   # the service's name
    key = None   # the variable in ~/.config/mouse-agent/env with its API key, if it needs one
    host = ""    # where it is, to tell its own failure from having no internet
    model = None
    using = None  # the key for this try, when there are several; online_voice.py goes through them

    @classmethod
    def missing(cls):
        return []

    def secret(self):
        value = self.using or secret(self.key)
        if not value:
            raise ValueError(f"no API key ({self.key})")
        return value


class Ear(Service):
    def hear(self, path, prompt, model):
        """The words in a WAV file. prompt is for services that are a chat model. Use online_voice.post."""
        raise NotImplementedError


class Voice(Service):
    file = "mp3"           # the kind of audio it makes
    voices = []            # [(id, Persian name)], the default first
    models = []            # [(id, name)], the default first; may be empty
    voice_setting = None   # the variables in env with the user's choice
    # The voices for English replies, when Mouse Agent talks English (settings.LANGUAGE), with "(مرد)" or "(زن)" in the
    # name: the default is the first of Mouse Agent's gender. Empty: its voices read English too.
    voices_en = []
    voice_setting_en = None
    model_setting = None

    async def make(self, text, voice, model):
        """The speech as bytes."""
        raise NotImplementedError


_secrets = {}


def secrets(variable):
    """The API keys in a variable of the environment (api_keys.py). They are taken out of there the first
    time, or run_command would hand them to the model."""
    if variable and not _secrets.get(variable):
        _secrets[variable] = os.environ.pop(variable, "").strip()
    return api_keys.split(_secrets.get(variable))


def secret(variable):
    """The first of them, or ""."""
    return next(iter(secrets(variable)), "")


def set_secret(variable, value):
    _secrets[variable] = value
