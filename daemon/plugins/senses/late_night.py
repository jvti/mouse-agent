import time

from plugin import Sense as Base
from i18n import tr


class Sense(Base):
    title = "بیداری تا دیروقت"
    may = {"late_night": ["night_light"]}

    def look(self, now):
        if not self.life.active or not 1 <= time.localtime().tm_hour < 5 or not self.life.once("late_night"):
            return []
        return [{"kind": "late_night", "importance": 2,
                 "text": f"It is {time.strftime('%H:%M')} at night and the user is still working.",
                 "say": tr("ساعت {time}ـه. فردا هم روزه‌ها.", time=time.strftime('%H:%M'))}]
