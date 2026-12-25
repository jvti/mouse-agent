from plugin import Plugin


class Tool(Plugin):
    title = "رها کردن دکمهٔ موس"
    description = "Release the left button."
    hands = True
    blind = True

    def run(self, args):
        self.ctx.desktop.button(False)
        return self.ctx.desktop.settled()
