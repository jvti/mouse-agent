from plugin import Plugin


class Tool(Plugin):
    title = "تایپ کردن"
    description = "Type a string."
    schema = {"type": "object", "required": ["text"], "properties": {"text": {"type": "string"}}}
    did = "تایپ کردن"
    hands = True
    blind = True

    def status(self, args):
        return f"⌨ {self.name}: {args.get('text', '')[:60]}"

    def run(self, args):
        return self.ctx.desktop.type(args["text"])
