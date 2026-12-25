from plugin import Plugin


class Tool(Plugin):
    title = "زدن یک کلید"
    description = "Press a key or '+'-joined combination, e.g. 'Return', 'ctrl+s', 'alt+Tab', 'super'."
    schema = {
        "type": "object",
        "required": ["text"],
        "properties": {"text": {"type": "string"}, "repeat": {"type": "integer", "minimum": 1, "maximum": 100}},
    }
    did = "زدن کلید"
    hands = True
    blind = True

    def status(self, args):
        return f"⌨ {self.name}: {args.get('text', '')[:60]}"

    def run(self, args):
        return self.ctx.desktop.key(args["text"], int(args.get("repeat", 1)))
