import apps
from plugin import Plugin


class Tool(Plugin):
    title = "باز کردن برنامه"
    description = (
        "Start an installed app. The name can be in any language the app is translated to, or a kind of app, e.g."
        " 'firefox', 'calendar', 'تقویم', 'text editor'.")
    schema = {"type": "object", "required": ["name"], "properties": {"name": {"type": "string"}}}
    did = "باز کردن برنامه"
    hands = True

    def status(self, args):
        return f"🚀 {args.get('name', '')}"

    def run(self, args):
        return apps.open_app(args["name"])
