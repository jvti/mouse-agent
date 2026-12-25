from plugin import Plugin


class Tool(Plugin):
    title = "نگه داشتن یک کلید"
    description = "Hold a key or combination for duration seconds."
    schema = {
        "type": "object",
        "required": ["text", "duration"],
        "properties": {"text": {"type": "string"}, "duration": {"type": "number", "maximum": 300}},
    }
    hands = True
    blind = True

    def status(self, args):
        return f"⌨ {self.name}: {args.get('text', '')[:60]}"

    def run(self, args):
        desktop = self.ctx.desktop
        desktop.with_modifiers(args["text"], lambda: desktop.sleep(float(args["duration"])))
        return desktop.settled()
