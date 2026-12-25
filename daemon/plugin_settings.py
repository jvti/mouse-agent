#!/usr/bin/env python3
"""For the settings window: runs a status or an action of a plugin's own settings (plugin.py, Settings).

    plugin_settings.py <plugin file> <category> <id>      what was typed on stdin; prints the result as JSON

The plugin is loaded from its file, also when it is switched off or misses a program, so it can be set up first.
"""

import json
import logging
import sys
from pathlib import Path

import registry
from i18n import tr


def main(argv):
    logging.basicConfig(level=logging.WARNING)
    if len(argv) != 3:
        print(json.dumps({"say": __doc__.strip().splitlines()[0]}))
        return 2
    path, category, ident = argv
    value = "" if sys.stdin.isatty() else sys.stdin.read().strip()
    try:
        made = registry._load_python(Path(path), category)
        result = made.setting(ident, value) or {}
    except Exception as e:  # a plugin's code can fail in any way
        result = {"say": tr("کار نکرد: {error}", error=f"{type(e).__name__}: {e}")[:300]}
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
