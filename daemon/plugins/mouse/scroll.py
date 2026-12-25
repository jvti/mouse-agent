from plugin import MODIFIERS, POINT, Plugin


class Tool(Plugin):
    title = "اسکرول کردن"
    description = "Scroll with the mouse wheel, at coordinate if given."
    schema = {
        "type": "object",
        "required": ["scroll_direction", "scroll_amount"],
        "properties": {
            "scroll_direction": {"type": "string", "enum": ["up", "down", "left", "right"]},
            "scroll_amount": {"type": "integer", "minimum": 1, "description": "wheel clicks"},
            "coordinate": POINT,
            "text": MODIFIERS,
        },
    }
    hands = True
    blind = True

    def run(self, args):
        desktop = self.ctx.desktop
        if args.get("coordinate"):
            desktop.move(args["coordinate"])
        desktop.with_modifiers(args.get("text"), lambda: desktop.shell.call(
            "Scroll", "(su)", (args["scroll_direction"], int(args["scroll_amount"]))))
        return desktop.settled()
