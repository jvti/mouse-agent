from pathlib import Path

from gi.repository import GLib

from plugin import Sense as Base
from i18n import tr

BIG = 200 * 1024 * 1024
PARTIAL = (".part", ".crdownload", ".download", ".tmp", ".partial", ".!qB")


class Sense(Base):
    title = "تمام شدن دانلودها"
    seen = None  # path -> (size, looks it stayed the same), None before the first look

    def __init__(self, life):
        super().__init__(life)
        self.folder = Path(GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_DOWNLOAD) or Path.home() / "Downloads")

    def look(self, now):
        try:
            entries = {p: p.stat().st_size for p in self.folder.iterdir() if p.is_file() and not p.name.startswith(".")}
        except OSError:
            return []
        if self.seen is None:  # everything there is old
            self.seen = {p: (size, 99) for p, size in entries.items()}
            return []
        events, seen = [], {}
        for path, size in entries.items():
            if path.name.endswith(PARTIAL):
                continue
            old_size, stable = self.seen.get(path, (None, 0))
            stable = stable + 1 if size == old_size else 0
            seen[path] = (size, stable)
            if stable == 1:  # unchanged since the last look: finished
                events.append({"kind": "download", "importance": 2 if size >= BIG else 1,
                               "text": f"A download finished: {path.name} ({size / 1024 ** 2:.0f} MB).",
                               "say": tr("دانلود {name} تموم شد.", name=path.name)})
        self.seen = seen
        return events
