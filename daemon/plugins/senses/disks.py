import shutil
from pathlib import Path

from plugin import Sense as Base
from i18n import tr

FULL = 97  # percent


class Sense(Base):
    title = "پر شدن دیسک"

    def look(self, now):
        events = []
        for mount in ("/", str(Path.home())):
            try:
                usage = shutil.disk_usage(mount)
            except OSError:
                continue
            percent = usage.used * 100 / usage.total
            if percent >= FULL and self.life.once(f"disk:{mount}"):
                free = usage.free / 1024 ** 3
                events.append({"kind": "disk_full", "importance": 2,
                               "text": f"The disk holding {mount} is {percent:.0f}% full ({free:.1f} GB free).",
                               "say": tr("دیسک {mount} داره پر می‌شه، فقط {free} گیگ جا مونده.", mount=mount, free=f"{free:.1f}")})
        return events
