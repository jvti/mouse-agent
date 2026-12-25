from plugin import Plugin


class Tool(Plugin):
    title = "یادآوری گذاشتن"
    description = (
        "Remind the user later: at the time Mouse Agent says it out loud. Give minutes from now, or at (HH:MM, today, "
        "or tomorrow if that time has passed).")
    schema = {
        "type": "object",
        "required": ["text"],
        "properties": {
            "text": {"type": "string", "description": "what to remind them of, in their language"},
            "minutes": {"type": "number", "minimum": 0.5, "maximum": 10080},
            "at": {"type": "string", "pattern": "^[0-2]?[0-9]:[0-5][0-9]$"},
        },
    }
    needs = ("life",)
    did = "گذاشتن یادآوری"

    def status(self, args):
        return f"⏰ {args.get('at') or args.get('minutes', '')} {args.get('text', '')[:50]}"

    def run(self, args):
        return self.ctx.life.remind(args)
