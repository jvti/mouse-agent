"""Sending a Telegram voice message from the user's account, by default in Mouse Agent's own voice of the moment (the plugin's settings).
While the box asks, the user hears it; what they heard is what is sent."""

import shutil

import telegram_api
from plugin import Plugin
from i18n import tr
from settings import OWN_LANGUAGE


class Tool(Plugin):
    title = "فرستادن ویس تلگرام"
    description = (
        "Send a voice message in Telegram from the user's own account: the text is read aloud in the voice chosen for "
        "Telegram, by default Mouse Agent's own current voice (not the user's), and sent as a voice message. The user hears "
        "it and approves it first. When an online voice is chosen and can't, nothing is sent: ask the user, and only if they agree call it again with "
        "local=true for this computer's voice. Write it "
        f"as it should be said, in {OWN_LANGUAGE} unless told otherwise or the chat is in another language, without emoji or symbols, at most "
        f"{telegram_api.VOICE_TEXT_MAX} characters; for more, send several, one call each.")
    schema = {"type": "object", "required": ["chat", "text"], "properties": {
        "chat": telegram_api.CHAT, "spellings": telegram_api.SPELLINGS,
        "text": {"type": "string", "maxLength": telegram_api.VOICE_TEXT_MAX, "description": "what the voice message says"},
        "local": {"type": "boolean", "description": "this computer's voice instead of the online one; only after the user agreed"},
    }}
    icon = "🎤"
    needs = ("life",)
    confirm = True
    always_ask = True
    did = "فرستادن ویس در تلگرام"

    @classmethod
    def missing(cls):
        return ([] if telegram_api.available() else ["telethon"]) + ([] if shutil.which("ffmpeg") else ["ffmpeg"]) + \
            ([] if telegram_api.asks_first() else ["a restart of the service"])

    def status(self, args):
        return f"🎤 {args.get('chat', '')}"

    def _text(self, args):
        text = " ".join(str(args.get("text", "")).split())
        if not text:
            raise ValueError("text is empty")
        if len(text) > telegram_api.VOICE_TEXT_MAX:
            raise ValueError(f"nothing was sent: the text is longer than {telegram_api.VOICE_TEXT_MAX} characters. Split "
                             "it into several voice messages, one call each.")
        return text

    def approval(self, args):
        text = self._text(args)  # too long: refused before anyone is asked
        tg = telegram_api.get(self.ctx.life.agent)
        name = tg.title(args.get("chat", ""), args.get("spellings"))
        self.shown = getattr(self, "shown", {})
        self.shown[(str(args.get("chat")), text)] = name
        tg.preview(text, bool(args.get("local")))
        return tr("🔊 گوش کن؛ همین ویس رو تو تلگرام برای «{name}» بفرستم؟", name=name), text

    def run(self, args):
        text = self._text(args)
        tg = telegram_api.get(self.ctx.life.agent)
        chat = tg.find(args["chat"], args.get("spellings"))
        tg.check_approved(chat, getattr(self, "shown", {}).pop((str(args.get("chat")), text), None))
        return tg.send_voice(chat, text, bool(args.get("local")))
