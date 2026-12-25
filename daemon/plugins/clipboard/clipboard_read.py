import clipboard
from plugin import Plugin

MAX_CHARS = 10_000


class Tool(Plugin):
    title = "خواندن کلیپ‌بورد"
    description = "Return the text on the clipboard."
    icon = "📋"

    def run(self, args):
        text = clipboard.read(self.ctx.shell)
        if len(text) > MAX_CHARS:
            text = text[:MAX_CHARS] + f"\n… ({len(text)} characters, cut)"
        return text or "The clipboard holds no text."
