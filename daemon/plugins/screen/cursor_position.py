from plugin import Plugin


class Tool(Plugin):
    title = "پرسیدن جای نشانگر"
    description = "Report the pointer position."

    def run(self, args):
        x, y = self.ctx.desktop.pointer()
        return f"X={x}, Y={y}"
