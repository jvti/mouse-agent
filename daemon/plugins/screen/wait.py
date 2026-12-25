from plugin import Plugin


class Tool(Plugin):
    title = "چند لحظه صبر کردن"
    description = "Wait for duration seconds."
    schema = {"type": "object", "required": ["duration"], "properties": {"duration": {"type": "number", "maximum": 300}}}

    def run(self, args):
        self.ctx.desktop.sleep(float(args["duration"]))
        return "OK"
