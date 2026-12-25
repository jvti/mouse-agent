from plugin import Plugin
from self_upgrade import TITLE


class Tool(Plugin):
    title = "خودارتقایی"
    description = (
        "Mouse Agent's self-upgrade («خودارتقایی»): its log is studied and Claude Opus improves its code and tools. "
        "action=start only asks the user, in the box after your reply; it runs if they agree. Call it when you "
        "are lost: the same thing keeps failing, the user says again that it isn't done, or no tool fits; also "
        "when the user asks for it (by_user=true). status: how it is going, or what the last one did. undo: puts "
        "back the code from before the last one, only when the user asks. stop: ends one that is running.")
    schema = {
        "type": "object",
        "required": ["action"],
        "properties": {
            "action": {"type": "string", "enum": ["start", "status", "stop", "undo"]},
            "reason": {"type": "string", "description": "for start: what went wrong or is missing, one or two sentences"},
            "by_user": {"type": "boolean", "description": "true only when the user asked for the self-upgrade"},
        },
    }
    needs = ("upgrade",)

    def status(self, args):
        return f"🛠 {TITLE}"

    def run(self, args):
        return self.ctx.upgrade.run(args)
