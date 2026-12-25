from plugin import Plugin


class Tool(Plugin):
    title = "فهرست پنجره‌های باز"
    description = "List open windows with their ids."

    def run(self, args):
        return "\n".join(f'id={w["id"]} "{w["title"]}" ({w["app"]})' + (" [focused]" if w["focused"] else "")
                         + (" [minimized]" if w["minimized"] else "")
                         for w in self.ctx.accessibility.windows()) or "No windows are open."
