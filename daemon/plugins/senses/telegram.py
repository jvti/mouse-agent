"""New Telegram messages, and what standing in for the user wants them to know. It also keeps the connection to
Telegram up, so standing in goes on after a restart."""

import os

import telegram_api
from plugin import Sense as Base
from i18n import tr

# What a new private message does: "tell" says it (importance 2), "remember" only writes it in the journal, so
# Mouse Agent knows when asked (the default), "off" nothing.
NOTICE = os.environ.get("MOUSE_AGENT_TELEGRAM_NOTICE", "remember").strip() or "remember"


class Sense(Base):
    title = "پیام‌های تازهٔ تلگرام"
    every = 30
    seen = None  # chat id -> the newest message id seen

    @classmethod
    def missing(cls):
        return [] if telegram_api.available() else ["telethon"]

    def look(self, now):
        tg = telegram_api.get(self.life.agent)
        events = [{**n} for n in tg.notes]
        tg.notes.clear()
        if not tg.ensure():
            return events
        try:
            chats = tg.chats(fresh=True)
        except ValueError:
            return events
        tops = {c["id"]: c["top"] for c in chats}
        if self.seen is None:  # what is there now is old
            self.seen = tops
            return events
        standing = tg.state.get("stand_in")
        for c in chats:
            if c["top"] <= self.seen.get(c["id"], 0) or not c["unread"] or c["last_out"]:
                continue
            if c["kind"] != "private" or c["muted"] or NOTICE == "off":
                continue
            if standing and (standing["everyone"] and c["contact"] or any(s["id"] == c["id"] for s in standing["chats"])):
                continue  # standing in answers it, and says what matters
            events.append({"kind": "telegram_message", "importance": 2 if NOTICE == "tell" else 1,
                           "text": f"A new Telegram message from {c['name']} ({c['unread']} unread there). "
                                   "telegram_messages reads it.",
                           "say": tr("از {name} تو تلگرام پیام اومده.", name=c['name'])})
        self.seen = tops
        return events
