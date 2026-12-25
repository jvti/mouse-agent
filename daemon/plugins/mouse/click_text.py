import ocr
from plugin import Plugin

BUTTONS = {"left": (1, 1), "right": (3, 1), "middle": (2, 1), "double": (1, 2)}


class Tool(Plugin):
    title = "کلیک روی یک نوشته"
    description = (
        "Click a button, menu, tab, link or other item by the text written on it. The text is found on the "
        "current screen exactly, so this is far more accurate than clicking at a coordinate. For a switch, "
        "checkbox or radio button, give its caption: a control right next to the caption is clicked instead of "
        "the caption.")
    schema = {
        "type": "object",
        "required": ["text"],
        "properties": {
            "text": {"type": "string", "description": "the text as written on screen"},
            "beside": {
                "type": "string",
                "enum": ["right", "left", "none"],
                "description": "the control on this side of the text; 'none' clicks the text even when a control is next to it",
            },
            "button": {"type": "string", "enum": ["left", "right", "double", "middle"]},
            "occurrence": {
                "type": "integer",
                "minimum": 1,
                "description": "which match, top to bottom, when the text is there more than once",
            },
        },
    }
    did = "کلیک"
    hands = True
    blind = True

    def status(self, args):
        return f"🖱 {args.get('text', '')[:60]}" + (f" ({args['beside']})" if args.get("beside") else "")

    def run(self, args):
        desktop = self.ctx.desktop
        desktop.read_text()  # always the current screen, not the model's last look
        full, lines = desktop.full, desktop.text_lines
        matches = ocr.find(full, args["text"], lines)
        if not matches:
            near = ocr.suggest(lines, args["text"])
            return ("Error: no text like that is on the screen."
                    + (" Closest text there: " + "; ".join(repr(t) for t in near) + "." if near else "")
                    + " Use the label as written on screen, or take a screenshot.")
        best = [m for m in matches if m[0] >= matches[0][0] - 0.02]
        occurrence = int(args.get("occurrence") or 1)
        if not 1 <= occurrence <= len(best):
            return f"Error: there are {len(best)} matches; occurrence must be 1 to {len(best)}."
        _, text, box, phrase = best[occurrence - 1]
        middle = ((box[0] + box[2]) / 2, (box[1] + box[3]) / 2)
        beside = args.get("beside")
        if beside in ("left", "right"):
            point = ocr.control_beside(full, phrase, beside)
            if point is None:
                return f"Error: found {text!r} but nothing clickable to its {beside}; take a screenshot."
        else:
            # A caption right next to a switch or checkbox means the control (small models
            # don't think of passing beside=); beside="none" clicks the text itself.
            if beside != "none" and self.ctx.accessibility and len(best) == 1:
                done = self.ctx.accessibility.toggle_for_caption(args["text"], *desktop.full_to_stage(*middle))
                if done:
                    return done
            point = None if beside == "none" else ocr.adjacent_control(full, box, phrase, lines)
            if point is not None:
                beside = "next to"
            else:
                point = middle
        button, count = BUTTONS[args.get("button") or "left"]
        x, y = desktop.full_to_stage(*point)
        desktop.click_stage(x, y, button, count)
        desktop.sleep(0.15)
        others = ""
        if len(best) > 1:
            others = (f" It is on the screen {len(best)} times, top to bottom at {[desktop.center(m[2]) for m in best]}; "
                      f"this was occurrence {occurrence}. If that was the wrong one, pass occurrence=.")
        side = {"left": "left of ", "right": "right of ", "next to": "next to "}.get(beside, "")
        return (f"Clicked {'the control ' + side if side else ''}"
                f"{text!r} at {list(desktop.from_stage(x, y))}.{others}")
