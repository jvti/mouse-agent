from plugin import CLICK, Plugin


class Tool(Plugin):
    title = "سه‌بار کلیک"
    description = "Triple-click, at coordinate if given."
    schema = CLICK
    hands = True
    blind = True

    def run(self, args):
        return self.ctx.desktop.click(args, button=1, count=3)
