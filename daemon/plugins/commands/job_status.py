from plugin import Plugin


class Tool(Plugin):
    title = "وضعیت کار پس‌زمینه"
    description = (
        "Whether a background job is still running, its exit code, and the end of its output. Without id, lists "
        "all jobs.")
    schema = {
        "type": "object",
        "properties": {
            "id": {"type": "integer"},
            "lines": {"type": "integer", "minimum": 1, "maximum": 200, "description": "output lines to show, default 20"},
        },
    }

    def status(self, args):
        return f"⚙ {self.name} {args.get('id', '')}".rstrip()

    def run(self, args):
        if args.get("id") is None:
            return self.ctx.jobs.list()
        return self.ctx.jobs.status(args["id"], int(args.get("lines") or 20))
