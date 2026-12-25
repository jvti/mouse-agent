from plugin import Plugin


class Tool(Plugin):
    title = "عکس گرفتن از صفحه برای خودش"
    description = "Capture the screen."
    looks = True
    image = True

    def run(self, args):
        return self.ctx.desktop.capture()
