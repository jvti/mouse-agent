from plugin import ELEMENT, Plugin


class Tool(Plugin):
    title = "زدن یک دکمهٔ پنجره"
    description = (
        "Activate an element by id (its accessible action, e.g. press a button). "
        "button='left'|'right'|'middle'|'double' clicks it with the real pointer instead.")
    schema = {
        "type": "object",
        "required": ["element"],
        "properties": {
            "element": ELEMENT,
            "button": {"type": "string", "enum": ["default", "left", "right", "middle", "double"]},
            "action": {"type": "string", "description": "a specific action name from read_ui"},
        },
    }
    did = "کلیک"
    hands = True
    blind = True

    def run(self, args):
        return self.ctx.accessibility.click(args["element"], args.get("button") or "default", args.get("action"))
