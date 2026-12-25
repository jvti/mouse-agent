from plugin import Plugin


class Tool(Plugin):
    title = "نگه داشتن دکمهٔ موس"
    description = "Press the left button."
    hands = True
    blind = True

    def run(self, args):
        self.ctx.desktop.button(True)
        return self.ctx.desktop.settled()
