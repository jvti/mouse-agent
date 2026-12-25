from plugin import ELEMENT, Plugin


class Tool(Plugin):
    title = "رفتن روی یک فیلد"
    description = "Give keyboard focus to an element."
    schema = {"type": "object", "required": ["element"], "properties": {"element": ELEMENT}}
    hands = True

    def run(self, args):
        return "OK" if self.ctx.accessibility.tree.focus(args["element"]) else "The app did not accept focus."
