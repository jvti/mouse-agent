from plugin import Plugin


class Tool(Plugin):
    title = "بزرگ دیدن بخشی از صفحه"
    description = "Show a region of the last screenshot enlarged. Coordinates stay in full-screenshot space."
    schema = {
        "type": "object",
        "required": ["region"],
        "properties": {
            "region": {
                "type": "array",
                "items": {"type": "integer"},
                "minItems": 4,
                "maxItems": 4,
                "description": "[x0, y0, x1, y1]",
            },
        },
    }
    looks = True
    image = True

    def run(self, args):
        return self.ctx.desktop.zoom(args["region"])
