from plugin import Plugin


class Tool(Plugin):
    title = "اجرای دستور ترمینال"
    description = (
        "Run a bash command in the home directory and return its output. It has no terminal. It is killed at the "
        "timeout. For root use pkexec, not sudo. Not for windows: list_windows, window_action and "
        "close_all_windows see and close them.")
    schema = {
        "type": "object",
        "required": ["command"],
        "properties": {
            "command": {"type": "string"},
            "timeout": {"type": "number", "maximum": 300, "description": "seconds, default 60"},
            "show": {
                "type": "boolean",
                "description": (
                    "true when the user wants to see the output itself (ls, a list, a log, a file's text): the "
                    "box shows all of it under your reply. Otherwise they see none of it. false when it is only "
                    "for you"),
            },
        },
    }
    did = "اجرای دستور"

    def status(self, args):
        return f"⚙ {args.get('command', '')[:60]}"

    def run(self, args):
        return self.ctx.commands.run(args["command"], float(args.get("timeout") or 60))
