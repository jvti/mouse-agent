"""A self-upgrade can't change this file: it decides whether an action asks first."""

from actions import ActionError
from plugin import Plugin


class Tool(Plugin):
    title = "اجرای ابزار آماده با اسم"
    description = (
        "Run a ready-made system action by name, e.g. {\"name\": \"volume_set\", \"args\": {\"percent\": 30}}.")
    schema = {
        "type": "object",
        "required": ["name"],
        "properties": {"name": {"type": "string"}, "args": {"type": "object", "description": "the action's arguments"}},
    }
    core = True
    did = "اجرای یک ابزار آماده"

    def status(self, args):
        inner = args.get("args") or {}
        shown = " ".join(str(v) for v in inner.values()) if isinstance(inner, dict) else ""
        return f"⚡ {args.get('name', '')} {shown}"[:70].rstrip()

    def run(self, args):
        tool = self._tool(args)
        if tool is None:
            raise ActionError(f"no action named {str(args.get('name', '')).strip()!r}; use find_action to look one up")
        return tool.run(args.get("args") or {})

    def _tool(self, args):
        name = str(args.get("name", "")).strip()
        tool = self.ctx.plugins.tools.get(name)
        return tool(self.ctx) if tool and name in self.ctx.plugins.actions else None

    def approval(self, args):
        tool = self._tool(args)
        return tool and tool.approval(args.get("args") or {})
