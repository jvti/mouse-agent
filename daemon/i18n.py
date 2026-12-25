"""What Mouse Agent shows and says by itself, in the user's language (settings.UI_LANGUAGE).

The Persian text is the key: tr("کپی شد") is the same text in Persian, and its English in i18n/en.json, which
the extension (i18n.js) reads too. Placeholders are {name}s filled in by tr's keywords, so a translation can put
them where its own language wants them. A text with no English yet is shown in Persian;
tests/test_i18n.py finds those.
"""

import json
from pathlib import Path

from settings import UI_LANGUAGE

_here = Path(__file__).resolve().parent
# Installed: next to this file; in the project: in i18n/ beside daemon/.
FILES = [_here / "i18n" / "en.json", _here.parent / "i18n" / "en.json"]


def _load():
    for path in FILES:
        try:
            return {k: v for k, v in json.loads(path.read_text()).items() if not k.startswith("//")}
        except (OSError, ValueError):
            continue
    return {}


EN = _load() if UI_LANGUAGE == "en" else {}


def tr(text, **values):
    """text in the user's language, with {name}s filled in."""
    text = EN.get(text, text) if EN else text
    return text.format(**values) if values else text

