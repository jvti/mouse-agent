"""Sending a Telegram message in the user's name. The box shows the words and asks first, always."""

import telegram_api
from plugin import Plugin
from i18n import tr


class Tool(Plugin):
    title = "فرستادن پیام تلگرام"
    description = (
        "Send a text message in Telegram from the user's own account, to a chat by name. The user sees the exact text "
        "and approves it before it goes, so write the final words, in the user's voice unless they said otherwise, "
        "and don't ask them yourself first.")
    schema = {"type": "object", "required": ["chat", "text"], "properties": {
        "chat": telegram_api.CHAT, "spellings": telegram_api.SPELLINGS,
        "text": {"type": "string", "description": "the message, exactly as it will be sent"},
    }}
    icon = "📨"
    needs = ("life",)
    confirm = True
    always_ask = True
    did = "فرستادن پیام در تلگرام"

    @classmethod
    def missing(cls):
        return ([] if telegram_api.available() else ["telethon"]) + \
            ([] if telegram_api.asks_first() else ["a restart of the service"])

    def status(self, args):
        return f"📨 {args.get('chat', '')}"

    def approval(self, args):
        name = telegram_api.get().title(args.get("chat", ""), args.get("spellings"))
        self.shown = getattr(self, "shown", {})
        self.shown[(str(args.get("chat")), str(args.get("text")))] = name
        return tr("این پیام رو تو تلگرام برای «{name}» بفرستم؟", name=name), str(args.get("text", ""))

    def run(self, args):
        text = str(args.get("text", "")).strip()
        if not text:
            raise ValueError("text is empty")
        tg = telegram_api.get(self.ctx.life.agent)
        chat = tg.find(args["chat"], args.get("spellings"))
        tg.check_approved(chat, getattr(self, "shown", {}).pop((str(args.get("chat")), str(args.get("text"))), None))
        return tg.send_text(chat, text)
