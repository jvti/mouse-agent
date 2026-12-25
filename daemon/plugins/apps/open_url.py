from urllib.parse import urlparse

from gi.repository import Gio

from plugin import Plugin


class Tool(Plugin):
    title = "باز کردن لینک"
    description = "Open a web address (http, https, mailto or file) in the default browser or app."
    schema = {"type": "object", "required": ["url"], "properties": {"url": {"type": "string"}}}
    did = "باز کردن لینک"
    hands = True

    def status(self, args):
        return f"🌐 {args.get('url', '')[:60]}"

    def run(self, args):
        url = str(args["url"]).strip()
        if urlparse(url).scheme not in ("http", "https", "mailto", "file"):
            raise ValueError("only http, https, mailto and file addresses can be opened")
        Gio.AppInfo.launch_default_for_uri(url, None)
        return "Opened."
