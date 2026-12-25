from plugin import Plugin


class Tool(Plugin):
    title = "فراموش کردن یک نکته"
    description = "Delete the note that contains this text."
    schema = {"type": "object", "required": ["text"], "properties": {"text": {"type": "string"}}}
    did = "پاک کردن از یادداشت‌هایم"

    def status(self, args):
        return f"🧠 {self.name}: {args.get('text', '')[:60]}"

    def run(self, args):
        return self.ctx.memory.forget(args.get("text", ""))
