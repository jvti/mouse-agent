import os
import time

from plugin import Sense as Base
from i18n import tr

ON = os.environ.get("MOUSE_AGENT_GREET", "1") != "0"


class Sense(Base):
    title = "صبح بخیر گفتن"

    def look(self, now):
        # The first time the user is at the computer on a new day, in the morning.
        life = self.life
        if not ON or not life.active or life.state["greeted"] == life.today() or not 5 <= time.localtime().tm_hour < 14:
            return []
        life.remember("greeted", life.today())
        return [{"kind": "greeting", "importance": 2,
                 "text": "The user just sat down at the computer for the first time today.",
                 "say": tr("صبح بخیر. من این‌جام.")}]
