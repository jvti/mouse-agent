from plugin import Plugin


class Tool(Plugin):
    title = "یاد گرفتن یک نکته"
    description = (
        "Save a note for later sessions: one short self-contained sentence about the user or this computer. Never"
        " secrets.")
    schema = {"type": "object", "required": ["text"], "properties": {"text": {"type": "string"}}}
    did = "نوشتن در یادداشت‌هایم"

    def status(self, args):
        return f"🧠 {self.name}: {args.get('text', '')[:60]}"

    def run(self, args):
        return self.ctx.memory.remember(args.get("text", ""))
