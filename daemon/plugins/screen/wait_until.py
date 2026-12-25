import subprocess
import time
from pathlib import Path

import ocr
from commands import format_seconds
from plugin import Plugin

COMMAND_TIMEOUT = 30  # per check of the command


class Tool(Plugin):
    title = "صبر تا اتفاق افتادن چیزی"
    description = (
        "Wait until something happens, checking every few seconds without using steps: text appears on the "
        "screen, a window whose title contains window opens, or a bash command exits with 0 (e.g. test -f file, "
        "or pgrep). With gone=true, wait for it to go away instead. Give exactly one of text, window or command.")
    schema = {
        "type": "object",
        "properties": {
            "text": {"type": "string"},
            "window": {"type": "string"},
            "command": {"type": "string"},
            "gone": {"type": "boolean"},
            "timeout": {"type": "number", "maximum": 1800, "description": "seconds, default 60"},
            "interval": {"type": "number", "minimum": 0.5, "maximum": 60, "description": "seconds between checks, default 2"},
        },
    }
    looks = True

    def status(self, args):
        what = args.get("text") or args.get("window") or args.get("command") or ""
        return f"⏳ {'gone: ' if args.get('gone') else ''}{str(what)[:60]}"

    def run(self, args):
        kinds = [k for k in ("text", "window", "command") if args.get(k)]
        if len(kinds) != 1:
            raise ValueError("give exactly one of text, window or command")
        kind, target = kinds[0], str(args[kinds[0]])
        gone = bool(args.get("gone"))
        timeout = min(float(args.get("timeout") or 60), 1800)
        interval = min(max(float(args.get("interval") or 2), 0.5), 60)
        start = time.monotonic()
        while True:
            found, detail = self._check(kind, target)
            elapsed = time.monotonic() - start
            if found != gone:
                return f"Done after {format_seconds(elapsed)}.{detail}"
            if elapsed + interval > timeout:
                what = {"text": "the text", "window": "the window", "command": "the command"}[kind]
                state = {("command", False): "still fails", ("command", True): "still succeeds"}.get(
                    (kind, gone), "is still there" if gone else "did not show up")
                return f"Timed out after {format_seconds(elapsed)}: {what} {state}.{detail}"
            self.ctx.desktop.sleep(interval)

    def _check(self, kind, target):
        """(whether target is there now, a detail for the model)."""
        if kind == "text":
            desktop = self.ctx.desktop
            lines = desktop.read_text()
            matches = ocr.find(desktop.full, target, lines)
            return (True, f" {matches[0][1]!r} is at {desktop.center(matches[0][2])}.") if matches else (False, "")
        if kind == "window":
            wanted = target.casefold()
            titles = [w["title"] for w in self.ctx.accessibility.windows() if wanted in w["title"].casefold()]
            return bool(titles), f" Window: {titles[0]!r}." if titles else ""
        try:
            done = subprocess.run(["bash", "-c", target], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                  stderr=subprocess.STDOUT, cwd=Path.home(), timeout=COMMAND_TIMEOUT)
        except subprocess.TimeoutExpired:
            return False, ""
        output = done.stdout.decode(errors="replace").strip()[-500:]
        return done.returncode == 0, f"\n{output}" if output else ""
