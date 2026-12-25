from plugin import CLICK, Plugin


class Tool(Plugin):
    title = "کلیک وسط"
    description = "Middle-click, at coordinate if given."
    schema = CLICK
    hands = True
    blind = True

    def run(self, args):
        return self.ctx.desktop.click(args, button=2, count=1)
