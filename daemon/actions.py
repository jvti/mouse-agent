"""Ready-made system actions: plugins that are only a bash command (volume, dark mode, wifi, ...).

Each is one .json file in plugins/<category>/, named like the tool, so anyone can add one without code.
plugins/audio/volume_set.json:

  {
    "title": "تنظیم صدا",                                      (in the settings window)
    "description": "Set the speaker volume to a percent.",      (what the model reads)
    "keywords": ["صدا", "ولوم", "volume", "sound"],            (picks it for a command)
    "params": {"percent": {"type": "integer", "minimum": 0, "maximum": 150}},
    "command": "wpctl set-volume @DEFAULT_AUDIO_SINK@ {percent}%",
    "requires": ["wpctl"],      (hidden when a program is missing)
    "confirm": true,            (the user approves the command first; for risky actions)
    "ask": "صدا رو {percent} درصد کنم؟",   (what they are asked then)
    "timeout": 60,              (seconds)
    "done": "Volume set to {percent}%."   (reply on success instead of the output)
  }

Param types: integer, number, boolean, string, path (~ is expanded). Optional per param:
description, minimum, maximum, enum, pattern (a regex the whole value must match),
default (makes it optional), map (value -> text put in the command as is, for enums and
booleans). {name} in the command is replaced by the value, shell-quoted for strings and
paths, so values can't inject commands. Bash's ${name} is left alone.

Small local models get only the actions whose keywords match the command (see match),
so their tool list stays short. find_action and run_action reach all the others.
"""

import logging
import os
import re
import shlex
import shutil

from plugin import Plugin
from i18n import tr

log = logging.getLogger("mouse-agent")

TYPES = ("integer", "number", "boolean", "string", "path")
PLACEHOLDER = re.compile(r"(?<!\$)\{([a-z_][a-z0-9_]*)\}")
MAX_STRING = 2000
# Persian/Arabic digits and letter variants, so «۳۰» matches 30 and «ي» matches «ی».
DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
LETTERS = str.maketrans({"ي": "ی", "ى": "ی", "ك": "ک", "ة": "ه", "أ": "ا", "إ": "ا", "‌": "", "ـ": ""})


def normalize(text):
    return " ".join(str(text).translate(DIGITS).translate(LETTERS).lower().split())


def phrase(text):
    """For matching keywords: the model writes tasks with «را» where people say «رو»."""
    return re.sub(r"(?<!\w)را(?!\w)", "رو", normalize(text))


class ActionError(ValueError):
    """A bad action file or bad arguments; the text says which."""


class Action:
    def __init__(self, name, spec, source):
        if not isinstance(spec, dict) or not isinstance(spec.get("command"), str) \
                or not isinstance(spec.get("description"), str):
            raise ActionError(f"{name}: needs a description and a command")
        self.name = name
        self.source = source
        self.title = str(spec.get("title") or "")
        self.description = spec["description"]
        self.command = spec["command"]
        self.keywords = [phrase(k) for k in spec.get("keywords", []) if str(k).strip()]
        # English keywords match whole words; Persian ones the start of a word, since
        # endings attach to it (صدا, صدای, صداش).
        self.patterns = [re.compile(r"\b" + re.escape(k) + r"\b" if k.isascii()
                                    else r"(?<!\w)" + re.escape(k)) for k in self.keywords]
        self.requires = list(spec.get("requires", []))
        self.confirm = bool(spec.get("confirm", False))
        self.timeout = float(spec.get("timeout", 60))
        self.done = spec.get("done")
        self.ask = spec.get("ask")
        self.params = spec.get("params", {})
        if not isinstance(self.params, dict):
            raise ActionError(f"{name}: params must be an object")
        for pname, p in self.params.items():
            if not isinstance(p, dict) or p.get("type") not in TYPES:
                raise ActionError(f"{name}.{pname}: type must be one of {', '.join(TYPES)}")
            if "pattern" in p:
                re.compile(p["pattern"])
        for used in PLACEHOLDER.findall(self.command):
            if used not in self.params:
                raise ActionError(f"{name}: the command uses {{{used}}}, which isn't a param")

    def missing(self):
        return [program for program in self.requires if not shutil.which(program)]

    def schema(self):
        properties, required = {}, []
        for pname, p in self.params.items():
            prop = {"type": "string" if p["type"] == "path" else p["type"]}
            for key in ("description", "minimum", "maximum", "enum"):
                if key in p:
                    prop[key] = p[key]
            if "default" in p:
                prop["description"] = (prop.get("description", "") + f" (default {p['default']})").strip()
            else:
                required.append(pname)
            properties[pname] = prop
        schema = {"type": "object", "properties": properties}
        if required:
            schema["required"] = required
        return schema

    def signature(self):
        args = ", ".join(f"{n}: {'|'.join(map(str, p['enum'])) if 'enum' in p else p['type']}"
                         + ("?" if "default" in p else "") for n, p in self.params.items())
        return f"{self.name}({args}) — {self.description}"

    def _value(self, pname, p, value):
        """The checked value, converted to its type."""
        kind = p["type"]
        if kind in ("integer", "number"):
            if isinstance(value, bool):
                raise ActionError(f"{pname} must be a number")
            if isinstance(value, str):
                value = value.translate(DIGITS).strip().rstrip("%")
            try:
                value = float(value)
            except (TypeError, ValueError):
                raise ActionError(f"{pname} must be a number") from None
            if kind == "integer":
                if value != int(value):
                    raise ActionError(f"{pname} must be a whole number")
                value = int(value)
            if "minimum" in p and value < p["minimum"] or "maximum" in p and value > p["maximum"]:
                raise ActionError(f"{pname} must be from {p.get('minimum', '…')} to {p.get('maximum', '…')}")
        elif kind == "boolean":
            if isinstance(value, str):
                lowered = value.strip().lower()
                if lowered not in ("true", "false", "on", "off", "1", "0", "yes", "no"):
                    raise ActionError(f"{pname} must be true or false")
                value = lowered in ("true", "on", "1", "yes")
            value = bool(value)
        else:
            if not isinstance(value, (str, int, float)) or isinstance(value, bool):
                raise ActionError(f"{pname} must be text")
            value = str(value)
            if not value.strip() or len(value) > MAX_STRING or "\0" in value:
                raise ActionError(f"{pname} must be non-empty text of at most {MAX_STRING} characters")
            if kind == "path":
                value = os.path.expanduser(value.strip())
        if "enum" in p and value not in p["enum"]:
            raise ActionError(f"{pname} must be one of: {', '.join(map(str, p['enum']))}")
        if "pattern" in p and not re.fullmatch(p["pattern"], str(value)):
            raise ActionError(f"{pname} has characters this action doesn't allow")
        return value

    def values(self, args):
        if not isinstance(args, dict):
            raise ActionError("arguments must be an object")
        unknown = set(args) - set(self.params)
        if unknown:
            raise ActionError(f"{self.name} has no argument {', '.join(sorted(unknown))}; "
                              f"it takes: {self.signature()}")
        values = {}
        for pname, p in self.params.items():
            if pname in args and args[pname] is not None:
                values[pname] = self._value(pname, p, args[pname])
            elif "default" in p:
                values[pname] = p["default"]
            else:
                raise ActionError(f"{self.name} needs {pname}; it takes: {self.signature()}")
        return values

    def render(self, args):
        """The bash command for these arguments, and the checked values."""
        values = self.values(args)

        def text(match):
            pname = match.group(1)
            p, value = self.params[pname], values[pname]
            mapping = p.get("map")
            if mapping is not None:
                key = str(value).lower() if isinstance(value, bool) else str(value)
                if key not in mapping:
                    raise ActionError(f"{pname}: no command text for {value}")
                return str(mapping[key])
            if p["type"] == "boolean":
                return "true" if value else "false"
            if p["type"] in ("integer", "number"):
                return f"{value:g}" if isinstance(value, float) else str(value)
            return shlex.quote(value)

        return PLACEHOLDER.sub(text, self.command), values


class Catalog:
    """The actions that can be used, by name."""

    def __init__(self, found=None):
        self.actions = found or {}

    def __contains__(self, name):
        return name in self.actions

    def __getitem__(self, name):
        return self.actions[name]

    @staticmethod
    def _score(action, text):
        """Longer keywords weigh more: «حالت پرواز» says more than «حالت»."""
        return sum(2 + len(k) // 6 for k, pattern in zip(action.keywords, action.patterns)
                   if pattern.search(text))

    def match(self, text, limit=8):
        """Names of the actions whose keywords are in a command, most likely first."""
        text = phrase(text)
        scored = [(self._score(a, text), i, a.name) for i, a in enumerate(self.actions.values())]
        return [name for score, _, name in sorted(scored, key=lambda s: (-s[0], s[1])) if score > 0][:limit]

    def find(self, query, limit=10):
        names = self.match(query, limit)
        if not names:  # fall back to the descriptions
            words = [w for w in re.findall(r"\w+", normalize(query)) if len(w) > 2]
            names = [a.name for a in self.actions.values()
                     if any(w in normalize(a.description) for w in words)][:limit]
        return names

    def tools(self, names=None):
        """(name, description, schema) for these actions, or all of them."""
        return [(n, self.actions[n].description, self.actions[n].schema())
                for n in (self.actions if names is None else names)]


class ActionPlugin(Plugin):
    """The tool of one action; plugin() makes a class of it for each."""

    action = None

    @classmethod
    def missing(cls):
        return cls.action.missing()

    def status(self, args):
        shown = " ".join(str(v) for v in args.values()) if isinstance(args, dict) else ""
        return f"⚡ {self.name} {shown}"[:70].rstrip()

    def approval(self, args):
        if not self.action.confirm:
            return None
        try:
            command, values = self.action.render(args)
        except ActionError:
            return None  # run reports the problem without running anything
        return PLACEHOLDER.sub(lambda m: str(values.get(m[1], m[0])), tr(self.action.ask or "")), command

    def run(self, args):
        return run(self.action, args, self.ctx.commands)


def plugin(action):
    return type("Tool", (ActionPlugin,), {
        "action": action, "title": action.title, "description": action.description, "schema": action.schema(),
        "confirm": action.confirm, "ask": action.ask or "", "did": action.name})


def run(action, args, commands):
    """Runs an action with these arguments through commands (commands.Commands)."""
    command, values = action.render(args)
    log.info("action %s: %s", action.name, command)
    out = commands.run(command, action.timeout)
    if action.done and not out.startswith(("Exit code", "Killed after")):
        return action.done.format(**values)
    return out
