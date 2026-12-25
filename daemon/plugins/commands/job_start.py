from plugin import Plugin


class Tool(Plugin):
    title = "شروع کار در پس‌زمینه"
    description = (
        "Start a bash command in the background and return its job id at once. For anything that takes more than "
        "a minute or two. It has no terminal and keeps running between commands. For root use pkexec, not sudo.")
    schema = {"type": "object", "required": ["command"], "properties": {"command": {"type": "string"}}}
    did = "شروع یک کار در پس‌زمینه"

    def status(self, args):
        return f"⚙ job: {args.get('command', '')[:60]}"

    def run(self, args):
        return self.ctx.jobs.start(str(args["command"]))
