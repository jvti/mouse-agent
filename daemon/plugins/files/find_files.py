import subprocess
from pathlib import Path

from plugin import Plugin

MAX_RESULTS = 20


class Tool(Plugin):
    title = "پیدا کردن فایل با اسم"
    description = (
        "Find files and folders in the home directory whose name contains query (case-insensitive). Skips hidden "
        "folders. Lists the shortest paths first.")
    schema = {"type": "object", "required": ["query"], "properties": {"query": {"type": "string"}}}

    def status(self, args):
        return f"👁 {self.name}" + (f": {args['query']}" if args.get("query") else "")

    def run(self, args):
        try:
            found = subprocess.run(
                ["find", str(Path.home()), "-maxdepth", "7",
                 "(", "-name", ".*", "-o", "-name", "node_modules", ")", "-prune",
                 "-o", "-iname", f"*{args['query']}*", "-print"],
                capture_output=True, text=True, errors="replace", timeout=15).stdout.splitlines()
        except subprocess.TimeoutExpired:
            return "The search timed out; try a more specific name."
        paths = sorted(found, key=len)
        extra = len(paths) - MAX_RESULTS
        return "\n".join(paths[:MAX_RESULTS]) + (f"\n… {extra} more" if extra > 0 else "") if paths else "Nothing found."
