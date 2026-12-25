from plugin import MODIFIERS, POINT, Plugin


class Tool(Plugin):
    title = "کشیدن با موس"
    description = "Drag with the left button from start_coordinate to coordinate."
    schema = {
        "type": "object",
        "required": ["start_coordinate", "coordinate"],
        "properties": {"start_coordinate": POINT, "coordinate": POINT, "text": MODIFIERS},
    }
    hands = True
    blind = True

    def run(self, args):
        desktop = self.ctx.desktop
        (x0, y0), (x1, y1) = args["start_coordinate"], args["coordinate"]

        def drag():
            desktop.move((x0, y0))
            desktop.button(True)
            for i in range(1, 13):
                desktop.sleep(0.015)
                desktop.move((x0 + (x1 - x0) * i / 12, y0 + (y1 - y0) * i / 12))
            desktop.button(False)
        desktop.with_modifiers(args.get("text"), drag)
        return desktop.settled()
