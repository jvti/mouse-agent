from pathlib import Path

from plugin import Sense as Base
from i18n import tr

LOW, CRITICAL = 15, 7  # percent


def _read(path, default=""):
    try:
        return path.read_text().strip()
    except OSError:
        return default


class Sense(Base):
    title = "کم شدن باتری"
    may = {"battery_low": ["power_mode_set", "brightness_change"]}
    reflex = {"battery_critical": [("power_mode_set", {"mode": "power-saver"})]}
    warned = None  # the limit that was already brought up

    def look(self, now):
        batteries = sorted(Path("/sys/class/power_supply").glob("BAT*"))
        if not batteries:
            return []
        level = int(_read(batteries[0] / "capacity", "100") or 100)
        if _read(batteries[0] / "status") != "Discharging":
            self.warned = None
            return []
        for limit, kind, importance, say in (
                (CRITICAL, "battery_critical", 3,
                 tr("باتری {level} درصده. شارژر رو وصل کن؛ گذاشتمش روی حالت کم‌مصرف.", level=level)),
                (LOW, "battery_low", 2, tr("باتری رسیده به {level} درصد.", level=level))):
            if level <= limit and (self.warned is None or self.warned > limit):
                self.warned = limit
                return [{"kind": kind, "importance": importance,
                         "text": f"The battery is at {level}% and discharging.", "say": say}]
        return []
