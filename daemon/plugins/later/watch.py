from plugin import Plugin


class Tool(Plugin):
    title = "زیر نظر گرفتن یک چیز"
    description = (
        "Keep checking something in the background and tell the user out loud when it happens, even after this "
        "conversation ends: a site comes back, a file appears, a build or download finishes, a value changes. "
        "Runs a bash command every few seconds until it succeeds (exit 0), fails, or its output changes.")
    schema = {
        "type": "object",
        "required": ["command", "until", "say"],
        "properties": {
            "command": {"type": "string", "description": "bash, quick (under a minute), no terminal"},
            "until": {"type": "string", "enum": ["success", "failure", "change"]},
            "say": {"type": "string", "description": "what to tell the user then, in their language"},
            "every_seconds": {"type": "integer", "minimum": 10, "maximum": 3600},
            "hours": {"type": "number", "minimum": 0.1, "maximum": 72, "description": "give up after this long, default 6"},
        },
    }
    needs = ("life",)
    did = "زیر نظر گرفتن یک چیز"

    def status(self, args):
        return f"👀 {args.get('command', '')[:60]}"

    def run(self, args):
        return self.ctx.life.watch(args)
