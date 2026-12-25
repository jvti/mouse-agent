import contextlib

from gi.repository import GLib

from plugin import Plugin


class Tool(Plugin):
    title = "بستن همهٔ پنجره‌ها"
    description = "Close every open window, like pressing each one's X button."
    did = "بستن پنجره‌ها"
    hands = True

    def status(self, args):
        return "🪟 بستن همهٔ پنجره‌ها"

    def run(self, args):
        ui = self.ctx.accessibility
        found = ui.windows()
        if not found:
            return "No windows are open."
        for w in found:
            with contextlib.suppress(GLib.Error):  # closed together with another one
                self.ctx.shell.call("WindowAction", "(ssai)", (str(w["id"]), "close", []))
        names = ", ".join(f'"{w["title"]}"' for w in found)
        for _ in range(10):  # apps take a moment, or ask about unsaved work
            self.ctx.desktop.sleep(0.3)
            left = ui.windows()
            if not left:
                return f"Closed: {names}"
        return (f"Asked to close: {names}. Still open, maybe asking about unsaved work: "
                + ", ".join(f'"{w["title"]}"' for w in left))
