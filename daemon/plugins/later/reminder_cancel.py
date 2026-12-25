from plugin import Plugin


class Tool(Plugin):
    title = "لغو یادآوری"
    description = "Cancel a reminder or a watcher by its id from reminders."
    schema = {"type": "object", "required": ["id"], "properties": {"id": {"type": "integer"}}}
    needs = ("life",)

    def run(self, args):
        return self.ctx.life.cancel(int(args["id"]))
