from plugin import Sense as Base
from i18n import tr

LONG_STREAK = 3 * 3600


class Sense(Base):
    title = "کار طولانی بدون استراحت"
    warned = None  # the streak that was already brought up

    def look(self, now):
        started = self.life.streak_start
        if not self.life.active or now - started < LONG_STREAK or self.warned == started:
            return []
        self.warned = started
        hours = (now - started) / 3600
        return [{"kind": "long_work", "importance": 2,
                 "text": f"The user has been working for {hours:.1f} hours without a break.",
                 "say": tr("{hours} ساعته یه‌سره پای سیستمی. یه چند دقیقه پاشو.", hours=f"{hours:.0f}")}]
