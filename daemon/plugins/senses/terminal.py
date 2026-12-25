"""Commands that end in a terminal, from the log that shell/mouse-agent-terminal.bash writes."""

import os
import re
from pathlib import Path

from plugin import Sense as Base
from i18n import tr

LONG, FAILED = 120, 30  # seconds a command ran to be worth a word
TERMINALS = re.compile(r"terminal|ptyxis|console|kitty|alacritty|wezterm|foot|konsole|tilix|terminator", re.IGNORECASE)


class Sense(Base):
    title = "تمام شدن دستورهای طولانی ترمینال"

    def __init__(self, life):
        super().__init__(life)
        self.log = Path(os.environ.get("XDG_RUNTIME_DIR", "/tmp")) / "mouse-agent" / "terminal.log"
        self.read_to = self.log.stat().st_size if self.log.exists() else 0

    def look(self, now):
        try:
            size = self.log.stat().st_size
        except OSError:
            return []
        if size < self.read_to:
            self.read_to = 0
        if size == self.read_to:
            return []
        with self.log.open() as f:
            f.seek(self.read_to)
            lines = f.read().splitlines()
            self.read_to = f.tell()
        focus = self.life.focus or {}
        watching = self.life.idle < 30 and TERMINALS.search(f"{focus.get('app', '')} {focus.get('wm_class', '')}")
        events = []
        for line in lines:
            parts = line.split("\t", 3)
            if len(parts) != 4:
                continue
            _, code, took, command = parts
            try:
                code, took = int(code), int(took)
            except ValueError:
                continue
            failed = code not in (0, 130)  # 130: stopped with ctrl+c
            importance = 0 if watching else 2 if took >= LONG or (failed and took >= FAILED) else 1
            result = f"failed with exit code {code}" if failed else "finished"
            events.append({"kind": "terminal", "importance": importance,
                           "text": f"A terminal command {result} after {took / 60:.1f} minutes: {command[:120]}",
                           "say": tr("دستور «{command}» خطا داد." if failed else "دستور «{command}» تموم شد.", command=command[:40])})
        return events
