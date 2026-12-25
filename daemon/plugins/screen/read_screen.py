from plugin import Plugin

MAX_LINES = 150


class Tool(Plugin):
    title = "خواندن نوشته‌های صفحه"
    description = (
        "Read the text on the screen (OCR), one line per piece of text with its center [x, y] in screenshot "
        "pixels, top to bottom. A fraction of a screenshot's cost; use it to see what is shown. It can't see "
        "icons, images or colors.")
    schema = {"type": "object", "properties": {"query": {"type": "string", "description": "only lines containing this"}}}
    looks = True

    def status(self, args):
        return f"👁 {self.name}" + (f": {args['query']}" if args.get("query") else "")

    def run(self, args):
        desktop, query = self.ctx.desktop, args.get("query")
        lines = sorted(desktop.read_text(), key=lambda line: (line[1][1] // 8, line[1][0]))
        wanted = query.casefold() if query else None
        out = [f"{text} @{desktop.center(box)}" for text, box, _ in lines if not wanted or wanted in text.casefold()]
        if not out:
            return f"No text containing {query!r} is on the screen." if query else \
                "No text is on the screen; take a screenshot."
        if len(out) > MAX_LINES:
            out = out[:MAX_LINES] + [f"… {len(out) - MAX_LINES} more lines; pass query= to narrow."]
        return "\n".join(out)
