from pathlib import Path

from plugin import Sense as Base
from i18n import tr

HOT = 95  # °C
LOOKS = 3  # in a row: a minute, not a spike


class Sense(Base):
    title = "داغ شدن پردازنده"
    hot_looks = 0

    def look(self, now):
        hottest = 0
        for zone in Path("/sys/class/thermal").glob("thermal_zone*"):
            try:
                if (zone / "type").read_text().strip() in ("x86_pkg_temp", "acpitz", "TCPU", "cpu-thermal"):
                    hottest = max(hottest, int((zone / "temp").read_text()) / 1000)
            except (OSError, ValueError):
                pass
        self.hot_looks = self.hot_looks + 1 if hottest >= HOT else 0
        if self.hot_looks != LOOKS or not self.life.once("hot"):
            return []
        return [{"kind": "hot", "importance": 3, "text": f"The CPU has been at {hottest:.0f}°C for a minute.",
                 "say": tr("پردازنده {degrees} درجه‌ست و داغ مونده.", degrees=f"{hottest:.0f}")}]
