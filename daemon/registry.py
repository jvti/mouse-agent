"""Finds, loads and lists the plugins (plugin.py), and knows which ones are switched off.

  plugins/<category>/<name>.py|.json next to this file   shipped with Mouse Agent
  ~/.config/mouse-agent/plugins/                         your own, in folders or not; the same name replaces a shipped one
  ~/.config/mouse-agent/actions/*.json                   your own from before plugins, several in a file
  ~/.config/mouse-agent/plugins.json                     {"off": [names]}, written by the settings window;
                                                         other than tools as "senses/battery"

A plugin that can't be loaded is left out and the settings window says why; the others go on.

From a terminal:  python3 registry.py list | find <words> | show <name> [json args] | run <name> [json args]
(show and run are for the .json ones)
"""

import importlib.util
import json
import logging
import os
import re
import sys
import threading
from pathlib import Path

import actions
from plugin import Ear, Plugin, Sense, Voice, secret

log = logging.getLogger("mouse-agent")

NAME = re.compile(r"[a-z][a-z0-9_]{1,40}")
MINE = "mine"
# These folders don't hold tools but a class of this name.
KINDS = {"senses": Sense, "ears": Ear, "voices": Voice}
# Folder -> its name in the settings window, in this order.
CATEGORIES = {
    "screen": "دیدن صفحه", "mouse": "موس", "keyboard": "کیبورد", "windows": "پنجره‌ها و دکمه‌ها",
    "apps": "برنامه‌ها و لینک‌ها", "telegram": "تلگرام", "files": "فایل‌ها", "commands": "دستورها", "memory": "یادداشت‌های دستیار",
    "later": "یادآوری و زمان", "clipboard": "کلیپ‌بورد", "audio": "صدا و پخش", "display": "نمایش و ظاهر",
    "network": "شبکه", "power": "برق و خاموشی", "system": "وضعیت سیستم", "packages": "نصب و به‌روزرسانی",
    "dev": "برنامه‌نویسی و سرویس‌ها", "senses": "چیزهایی که خودش حواسش هست", "ears": "سرویس‌های شنیدن",
    "voices": "سرویس‌های حرف زدن", "core": "هستهٔ دستیار", MINE: "پلاگین‌های خودم"}


# What the settings window also wants to know, where a plugin has it.
LISTED = ("description", "confirm", "label", "key", "host", "file", "voices", "models", "voice_setting", "model_setting",
          "voices_en", "voice_setting_en",
          "settings")
SETTING_KINDS = {"group", "text", "secret", "choice", "switch", "number", "status", "action"}


class PluginError(ValueError):
    """A plugin that can't be used; the text says why."""


def _load_python(path, category):
    spec = importlib.util.spec_from_file_location(f"agent_plugins.{category}.{path.stem}", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    base = KINDS.get(category, Plugin)
    name = "Tool" if base is Plugin else base.__name__
    made = getattr(module, name, None)
    if not isinstance(made, type) or not issubclass(made, base):
        raise PluginError(f"it has no class {name}({base.__name__})")
    return made


def _checked(tool, name, category, path):
    """The class with its place filled in, if a model can be offered it."""
    if not NAME.fullmatch(name):
        raise PluginError("the file's name is the tool's: lowercase letters, digits and _")
    tool.name, tool.category, tool.source = name, category, path
    _check_settings(tool.settings)
    if category in KINDS:
        if getattr(tool, "key", None):
            secret(tool.key)  # out of the environment now, whether it is used or not
        return tool
    if not isinstance(tool.description, str) or not tool.description.strip():
        raise PluginError("it needs a description")
    schema = tool.schema
    if not isinstance(schema, dict) or schema.get("type") != "object" or not isinstance(schema.get("properties"), dict) \
            or not set(schema.get("required", [])) <= set(schema["properties"]):
        raise PluginError('its schema must be {"type": "object", "properties": {...}}')
    json.dumps(schema)
    return tool


def _check_settings(settings):
    if not isinstance(settings, list) or not all(isinstance(item, dict) for item in settings):
        raise PluginError("its settings must be a list of {...} (plugin.py, Settings)")
    for item in settings:
        if item.get("kind") not in SETTING_KINDS:
            raise PluginError(f"a setting of an unknown kind: {item.get('kind')}")
        if item["kind"] in ("text", "secret", "choice", "switch", "number") and not item.get("env"):
            raise PluginError(f"the {item['kind']} setting «{item.get('title', '')}» needs env")
        if item["kind"] in ("status", "action") and not item.get("id"):
            raise PluginError(f"the {item['kind']} setting «{item.get('title', '')}» needs id")
    json.dumps(settings)


def key_of(tool):
    """Its name in plugins.json: a tool's own, "senses/battery" for the rest."""
    return f"{tool.category}/{tool.name}" if tool.category in KINDS else tool.name


class Registry:
    def __init__(self, shipped=None, config_dir=None, list_path=None):
        """shipped: the folder that comes with Mouse Agent; list_path: where the list for the settings window goes."""
        self.shipped, self.config_dir, self.list_path = shipped, config_dir, list_path
        self.lock = threading.Lock()
        self.stamp = None  # the files of the last load, to see a change
        self.tools = {}  # name -> its Plugin class: what can be used now
        self.senses, self.ears, self.voices = {}, {}, {}  # the same for the other kinds
        self.actions = actions.Catalog()  # the .json ones among them
        self.off = set()  # names the user switched off
        self.problems = []  # (file, why)
        self.refresh()

    def _files(self):
        """(path, category, whether it is the user's own), the user's last."""
        found = []
        for root, mine in ((self.shipped, False), (self.config_dir and Path(self.config_dir) / "plugins", True)):
            if root is None:
                continue
            for path in sorted([*Path(root).glob("*/*"), *Path(root).glob("*")]):
                if path.suffix in (".py", ".json") and not path.name.startswith((".", "_")) and path.is_file():
                    folder = path.parent.name if path.parent != Path(root) else MINE
                    if not folder.startswith((".", "_")):
                        found.append((path, folder, mine))
        if self.config_dir:
            found += [(path, None, True) for path in sorted((Path(self.config_dir) / "actions").glob("*.json"))]
        return found

    def _off(self):
        if not self.config_dir:
            return set()
        try:
            off = json.loads((Path(self.config_dir) / "plugins.json").read_text())["off"]
            return {str(name) for name in off}
        except FileNotFoundError:
            return set()
        except (OSError, ValueError, KeyError, TypeError) as e:
            log.warning("plugins.json can't be read, nothing is switched off: %s", e)
            return set()

    def refresh(self):
        """Loads the plugins again if a file changed. Open sessions keep the ones they have. Returns
        whether there was a change."""
        with self.lock:
            files = self._files()
            stamp = []
            for path in [path for path, _, _ in files] + ([Path(self.config_dir) / "plugins.json"] if self.config_dir else []):
                try:
                    stat = path.stat()
                    stamp.append((path, stat.st_mtime_ns, stat.st_size))
                except OSError:
                    stamp.append((path, 0, 0))
            if stamp == self.stamp:
                return False
            self.stamp = stamp
            self._load(files)
            return True

    def _load(self, files):
        found, problems, own = {}, [], set()

        def add(name, path, mine, make):
            try:
                tool = make()
                key = key_of(tool)
                before = found.get(key)
                if before and (before.core or not mine):
                    raise PluginError("another plugin has this name" if not before.core else
                                      "this name belongs to Mouse Agent's core and can't be replaced")
                found[key] = tool
                if mine:
                    own.add(key)
            except (Exception, SystemExit) as e:  # its code can fail in any way
                why = f"{name}: {e or type(e).__name__}"
                log.error("plugin left out, %s: %s", path, why)
                problems.append((path, why))

        def action(name, entry, folder, path):
            return _checked(actions.plugin(actions.Action(name, entry, path)), name, folder, path)

        for path, folder, mine in files:
            if path.suffix == ".py":
                add(path.stem, path, mine, lambda: _checked(_load_python(path, folder), path.stem, folder, path))
                continue
            try:
                entries = json.loads(path.read_text())
                if not isinstance(entries, dict):
                    raise PluginError("the file must hold one object")
            except (OSError, ValueError) as e:
                log.error("plugin left out, %s: %s", path, e)
                problems.append((path, f"{path.stem}: {e}"))
                continue
            for name, entry in ({path.stem: entries} if folder else entries).items():
                if folder or not name.startswith("_"):  # "_comment" and the like
                    add(name, path, mine, lambda: action(name, entry, folder or MINE, path))
        off = {name for name in self._off() if name in found and not found[name].core}
        order = list(CATEGORIES)
        # Mouse Agent's own order of folders; folders of the user's come after them.
        everything = sorted(found.values(), key=lambda t: (order.index(t.category) if t.category in order else len(order),
                                                           t.category, t.name))
        missing = {key_of(tool): tool.missing() for tool in everything}
        usable = [tool for tool in everything if key_of(tool) not in off and not missing[key_of(tool)]]
        tools = {tool.name: tool for tool in usable if tool.category not in KINDS}
        for kind in KINDS:
            setattr(self, kind, {tool.name: tool for tool in usable if tool.category == kind})
        self.actions = actions.Catalog({name: tool.action for name, tool in tools.items()
                                        if issubclass(tool, actions.ActionPlugin)})
        self.tools, self.off, self.problems = tools, off, problems
        log.info("%d plugins (%d switched off, %d need a program that isn't installed, %d can't be loaded)",
                 len(usable), len(off), sum(map(bool, missing.values())), len(problems))
        self._write_list(everything, off, missing, own)

    def _write_list(self, everything, off, missing, own):
        """For the settings window, which can't load Python."""
        if self.list_path is None:
            return
        listed = {"categories": CATEGORIES, "problems": [{"file": str(path), "why": why} for path, why in self.problems],
                  "plugins": [{"id": key_of(t), "name": t.name, "title": t.title or t.name, "category": t.category,
                               "off": key_of(t) in off, "core": t.core, "own": key_of(t) in own, "missing": missing[key_of(t)],
                               "path": str(t.source),
                               **{field: getattr(t, field) for field in LISTED if hasattr(t, field)}} for t in everything]}
        try:
            self.list_path.parent.mkdir(parents=True, exist_ok=True)
            new = self.list_path.with_name(self.list_path.name + ".new")
            new.write_text(json.dumps(listed, ensure_ascii=False, indent=1))
            new.replace(self.list_path)
        except OSError as e:
            log.warning("can't write the list of plugins: %s", e)

    def make(self, ctx):
        """The plugins for one session: name -> Plugin."""
        return {name: tool(ctx) for name, tool in self.tools.items()
                if all(getattr(ctx, need, None) is not None for need in tool.needs)}


def installed(config_dir, list_path=None):
    """The registry of this installation."""
    return Registry(Path(__file__).resolve().parent / "plugins", config_dir, list_path)


def _cli(argv):
    """python3 registry.py list | find <words> | show <name> [json] | run <name> [json]"""
    import subprocess
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(message)s")
    plugins = installed(Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "mouse-agent")
    if not argv or argv[0] == "list":
        found = [tool for kind in (plugins.tools, plugins.senses, plugins.ears, plugins.voices) for tool in kind.values()]
        for tool in found:
            print(f"{tool.category}/{tool.name}: {tool.title or tool.name}")
        print(f"\n{len(found)} plugins")
        return 0
    if argv[0] == "find":
        for name in plugins.actions.find(" ".join(argv[1:])):
            print(plugins.actions[name].signature())
        return 0
    if argv[0] in ("show", "run") and len(argv) >= 2:
        if argv[1] not in plugins.actions:
            print(f"no .json plugin named {argv[1]}")
            return 1
        action = plugins.actions[argv[1]]
        command, values = action.render(json.loads(argv[2]) if len(argv) > 2 else {})
        print(command)
        if argv[0] == "run":
            done = subprocess.run(["bash", "-c", command], cwd=Path.home(), timeout=action.timeout)
            if action.done and done.returncode == 0:
                print(action.done.format(**values))
            return done.returncode
        return 0
    print(_cli.__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(_cli(sys.argv[1:]))
