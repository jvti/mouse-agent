from plugin import ELEMENT, Plugin


class Tool(Plugin):
    title = "نوشتن در یک فیلد"
    description = "Replace the text in an editable element."
    schema = {
        "type": "object",
        "required": ["element", "text"],
        "properties": {"element": ELEMENT, "text": {"type": "string"}},
    }
    did = "نوشتن متن"
    hands = True

    def run(self, args):
        ui, desktop = self.ctx.accessibility, self.ctx.desktop
        if ui.tree.set_text(args["element"], args["text"]):
            return "Text set."
        if not ui.tree.focus(args["element"]):
            ui.click(args["element"], "left")
        desktop.key("ctrl+a")
        desktop.type(args["text"])
        return "Not settable directly; focused it, selected all and typed the text."
