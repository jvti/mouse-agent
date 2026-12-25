from plugin import POINT, Plugin


class Tool(Plugin):
    title = "بردن نشانگر موس"
    description = "Move the pointer."
    schema = {"type": "object", "required": ["coordinate"], "properties": {"coordinate": POINT}}
    hands = True

    def run(self, args):
        self.ctx.desktop.move(args["coordinate"])
        return self.ctx.desktop.settled()
