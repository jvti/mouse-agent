from gi.repository import Gio, GLib

from plugin import Plugin
from settings import NAME


class Tool(Plugin):
    title = "نشان دادن اعلان"
    description = "Show a desktop notification."
    schema = {
        "type": "object",
        "required": ["title"],
        "properties": {"title": {"type": "string"}, "body": {"type": "string"}},
    }

    def status(self, args):
        return f"🔔 {args.get('title', '')[:60]}"

    def run(self, args):
        self.ctx.shell.bus.call_sync(
            "org.freedesktop.Notifications", "/org/freedesktop/Notifications", "org.freedesktop.Notifications", "Notify",
            GLib.Variant("(susssasa{sv}i)", (NAME, 0, "", str(args["title"]), str(args.get("body") or ""), [], {}, -1)),
            GLib.VariantType("(u)"), Gio.DBusCallFlags.NONE, 5000, None)
        return "Shown."
