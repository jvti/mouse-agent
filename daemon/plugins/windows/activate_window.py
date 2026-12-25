from plugin import Plugin


class Tool(Plugin):
    title = "آوردن پنجره به جلو"
    description = "Bring a window to the front and focus it."
    schema = {"type": "object", "required": ["id"], "properties": {"id": {"type": "string"}}}
    did = "آوردن پنجره به جلو"
    hands = True

    def run(self, args):
        self.ctx.accessibility.activate(args["id"])
        return "OK"
