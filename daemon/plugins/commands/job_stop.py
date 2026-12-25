from plugin import Plugin


class Tool(Plugin):
    title = "متوقف کردن کار پس‌زمینه"
    description = "Stop a background job."
    schema = {"type": "object", "required": ["id"], "properties": {"id": {"type": "integer"}}}

    def status(self, args):
        return f"⚙ {self.name} {args.get('id', '')}".rstrip()

    def run(self, args):
        return self.ctx.jobs.stop(args["id"])
