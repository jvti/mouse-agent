from plugin import Plugin


class Tool(Plugin):
    title = "خواندن دکمه‌ها و فیلدهای پنجره"
    description = "Read a window's UI elements as text, with ids. Defaults to the focused window."
    schema = {
        "type": "object",
        "properties": {
            "window": {"type": "string", "description": "part of a window title"},
            "query": {"type": "string", "description": "only list elements whose text contains this"},
        },
    }
    looks = True

    def status(self, args):
        return f"👁 {self.name}" + (f": {args['query']}" if args.get("query") else "")

    def run(self, args):
        ui = self.ctx.accessibility
        if args.get("window"):
            return ui.tree.read(args["window"], args.get("query"))
        windows = ui.windows()
        # Without focus (e.g. a just-opened window), fall back to the topmost window.
        focused = next((w for w in windows if w["focused"]), None) or \
            next((w for w in windows if not w["minimized"]), None)
        if focused is None:
            return "No windows are open."
        return ui.tree.read(focused["title"], args.get("query"), pid=focused["pid"])
