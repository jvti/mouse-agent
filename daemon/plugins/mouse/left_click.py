from plugin import CLICK, Plugin


class Tool(Plugin):
    title = "کلیک چپ"
    description = "Left-click, at coordinate if given."
    schema = CLICK
    did = "کلیک"
    hands = True
    blind = True

    def run(self, args):
        return self.ctx.desktop.click(args, button=1, count=1)
