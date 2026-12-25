import clipboard
from plugin import Plugin


class Tool(Plugin):
    title = "کپی در کلیپ‌بورد"
    description = "Put text on the clipboard."
    schema = {"type": "object", "required": ["text"], "properties": {"text": {"type": "string"}}}
    icon = "📋"
    did = "کپی در کلیپ‌بورد"
    hands = True

    def run(self, args):
        clipboard.write(self.ctx.shell, str(args["text"]))
        return "OK"
