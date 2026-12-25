"""Every text Mouse Agent shows has its English in i18n/en.json, with the same {placeholders}.

What is shown: the keys of tr() in the service and _() in the extension, and what the plugins declare for the
settings window and the box (title, did, ask, label, voice names, their settings, the categories)."""

import ast
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FA = re.compile(r"[\u0600-\u06ff]")
PLACEHOLDER = re.compile(r"\{(\w+)\}")
SHOWN = {"title", "did", "ask", "label", "text", "subtitle", "problem"}  # plugin attributes and settings keys
EN = json.loads((ROOT / "i18n" / "en.json").read_text())


def strings(node):
    """The Persian strings of a literal: a string, or the strings in lists, tuples and dicts of them."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return [node.value] if FA.search(node.value) else []
    if isinstance(node, (ast.List, ast.Tuple)):
        return [s for item in node.elts for s in strings(item)]
    if isinstance(node, ast.Dict):
        return [s for value in node.values for s in strings(value)]
    return []


def python_texts(path):
    tree = ast.parse(path.read_text())
    found = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and getattr(node.func, "id", None) == "tr" and node.args:
            found += strings(node.args[0])
        elif isinstance(node, ast.Assign) and len(node.targets) == 1:
            name = getattr(node.targets[0], "id", None)
            if name in SHOWN or name in ("voices", "voices_en", "models", "CATEGORIES", "PIPER_VOICES",
                                         "GEMINI_VOICES", "MODES", "REASONS", "PARTS", "WEEKDAYS"):
                found += strings(node.value)
            if name in ("SETTINGS",):
                for item in getattr(node.value, "elts", []):
                    for key, value in zip(getattr(item, "keys", []), getattr(item, "values", [])):
                        if getattr(key, "value", None) in SHOWN | {"options"}:
                            found += strings(value)
                            if isinstance(value, ast.ListComp):
                                pass
        elif isinstance(node, ast.FunctionDef) and node.name == "status":
            for ret in ast.walk(node):
                if isinstance(ret, ast.Return) and ret.value is not None:
                    found += [s for s in strings(ret.value)] + [s for d in ast.walk(ret.value)
                                                                  if isinstance(d, ast.Dict) for s in strings(d)]
    return found


def js_texts(path):
    text = path.read_text()
    found = re.findall(r"_\('((?:[^'\\\n]|\\.)*)'", text)
    found += re.findall(r"\btitle: '((?:[^'\\\n]|\\.)*)'", text)  # a look's title
    found += re.findall(r"\[\s*'\w*',\s*'((?:[^'\\\n]|\\.)*)'\s*\]", text)  # [value, label] options
    return [s.replace("\\n", "\n").replace("\\'", "'") for s in found if FA.search(s)]


def json_texts(path):
    spec = json.loads(path.read_text())
    return [spec[k] for k in ("title", "ask") if FA.search(str(spec.get(k) or ""))]


def all_texts():
    found = {}
    for path in sorted((ROOT / "daemon").rglob("*.py")):
        if "__pycache__" not in path.parts:
            for s in python_texts(path):
                found.setdefault(s, path.relative_to(ROOT))
    for path in sorted((ROOT / "daemon" / "plugins").rglob("*.json")):
        for s in json_texts(path):
            found.setdefault(s, path.relative_to(ROOT))
    for path in sorted((ROOT / "extension").rglob("*.js")):
        for s in js_texts(path):
            found.setdefault(s, path.relative_to(ROOT))
    return found


def main():
    found = all_texts()
    missing = {s: where for s, where in found.items() if s not in EN}
    if "--list" in sys.argv:
        print(json.dumps({s: "" for s in missing}, ensure_ascii=False, indent=1))
        return
    assert not missing, f"{len(missing)} texts have no English, e.g.:\n" + "\n".join(
        f"  {where}: {s!r}" for s, where in list(missing.items())[:30])
    wrong = [fa for fa, en in EN.items() if set(PLACEHOLDER.findall(fa)) != set(PLACEHOLDER.findall(en))]
    assert not wrong, f"placeholders differ: {wrong[:10]}"
    english = [fa for fa, en in EN.items() if FA.search(en) and "فارسی" not in en]
    assert not english, f"still Persian in English: {english[:10]}"
    print(f"i18n: ok ({len(found)} texts)")


if __name__ == "__main__":
    main()
