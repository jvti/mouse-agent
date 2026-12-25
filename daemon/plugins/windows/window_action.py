from plugin import Plugin


class Tool(Plugin):
    title = "بستن و جابه‌جا کردن پنجره"
    description = "Act on a window by its id from list_windows. close asks the app to close, like its X button."
    schema = {
        "type": "object",
        "required": ["id", "action"],
        "properties": {
            "id": {"type": "string"},
            "action": {
                "type": "string",
                "enum": ["close", "minimize", "maximize", "unmaximize", "fullscreen", "unfullscreen", "move_resize"],
            },
            "geometry": {
                "type": "array",
                "items": {"type": "integer"},
                "minItems": 4,
                "maxItems": 4,
                "description": "[x, y, width, height] in screenshot pixels, for move_resize",
            },
        },
    }
    did = "تغییر پنجره"
    hands = True

    def status(self, args):
        return f"🪟 {args.get('action', '')} {args.get('id', '')}"

    def run(self, args):
        desktop, geometry = self.ctx.desktop, []
        if args["action"] == "move_resize":
            x, y, w, h = args.get("geometry") or (None,) * 4
            if w is None:
                raise ValueError("move_resize needs geometry [x, y, width, height]")
            x0, y0 = desktop.to_stage(x, y)
            x1, y1 = desktop.to_stage(x + w, y + h)
            geometry = [round(x0), round(y0), round(x1 - x0), round(y1 - y0)]
        self.ctx.shell.call("WindowAction", "(ssai)", (str(args["id"]), args["action"], geometry))
        desktop.sleep(0.3)
        return "OK"
