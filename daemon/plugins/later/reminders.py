from plugin import Plugin


class Tool(Plugin):
    title = "فهرست یادآوری‌ها"
    description = "List the reminders and watchers that are waiting."
    needs = ("life",)

    def run(self, args):
        return self.ctx.life.waiting()
