import subprocess
from pathlib import Path

from plugin import Plugin


class Tool(Plugin):
    title = "باز کردن فایل یا پوشه"
    description = "Open a file or folder in its default app."
    schema = {"type": "object", "required": ["path"], "properties": {"path": {"type": "string"}}}
    did = "باز کردن فایل یا پوشه"
    hands = True

    def status(self, args):
        return f"📂 {args.get('path', '')}"

    def run(self, args):
        path = Path(args["path"]).expanduser()
        if not path.exists():
            raise ValueError(f"No such path: {path}")
        subprocess.run(["gio", "open", str(path)], check=True, capture_output=True, timeout=10)
        return "OK"
