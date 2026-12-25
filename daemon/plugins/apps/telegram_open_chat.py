"""Opening a chat in Telegram Desktop by name.

Telegram has no accessibility tree, so this searches with the keyboard, finds the result by
OCR and reads the chat's header afterwards. It never presses Return: with the keyboard in a
message field, that would send the name to somebody.
"""

import re

import apps
import ocr
from plugin import Plugin

TOP = 110          # the search field and a chat's header are within this of the window's top
COLUMN = 260       # results are at most this far sideways from the search field
START_SECONDS = 20
TRIES = 4          # looks at the screen, about a second apart
SEARCHES = 6       # spellings tried at most
# In a row of the list the message is about 24 px under the chat's name, and the next row's name
# about 38 px under that. So text with a line this close above it is a message, not a name.
UNDER_NAME = 31
# The heading over public accounts the user may not know; a stranger can have the same name.
STRANGERS = re.compile(r"global search|سراسری", re.IGNORECASE)


class Tool(Plugin):
    title = "باز کردن چت تلگرام"
    description = (
        "Open a chat, group or channel in the Telegram app by its name: starts or raises Telegram, searches, "
        "clicks the result whose own name fits (not a message that mentions it) and checks the chat's header. Use"
        " it for anything about a Telegram chat instead of doing these steps yourself. It sends nothing. Its "
        "result says whether the chat really opened.")
    schema = {
        "type": "object",
        "required": ["name", "spellings"],
        "properties": {
            "name": {"type": "string", "description": "the name as the user said it, in the same script"},
            "spellings": {
                "type": "array",
                "items": {"type": "string"},
                "maxItems": 4,
                "description": (
                    "the same name as it may be saved in the other script, likeliest first: for «سارا محمدی», "
                    "[\"Sara Mohammadi\", \"Sara Mohamadi\"]"),
            },
        },
    }
    did = "باز کردن چت تلگرام"
    hands = True
    looks = True  # its result says what it saw

    def status(self, args):
        return f"💬 {args.get('name', '')[:60]}"

    def run(self, args):
        wanted = " ".join(str(args["name"]).split())
        if not wanted:
            raise ValueError("name is empty")
        spellings = args.get("spellings") or []
        if isinstance(spellings, str):
            spellings = [spellings]
        names = list(dict.fromkeys([wanted, *(" ".join(str(n).split()) for n in spellings)]))
        return self._open([n for n in names if n])

    def _window(self):
        return next((w for w in self.ctx.accessibility.windows()
                     if "telegram" in w["app"].casefold() and w["title"] != "Media viewer"), None)

    def _raise(self):
        """Telegram's window, in front and with the keyboard."""
        win = self._window()
        if win is None:
            apps.open_app("telegram")
            for _ in range(START_SECONDS * 2):
                self.ctx.desktop.sleep(0.5)
                win = self._window()
                if win:
                    self.ctx.desktop.sleep(2)  # its chat list comes a little after the window
                    break
            else:
                raise ValueError("Telegram's window did not open")
        self.ctx.accessibility.activate(win["id"])
        win = self._window()
        if win is None or not win["focused"]:
            raise ValueError("Telegram's window did not get the keyboard; nothing was typed")
        return win

    def _look(self, win):
        """The window's text as [(text, box, words)], boxes in stage pixels from its corner."""
        d = self.ctx.desktop
        d.capture()
        ox, oy = d.full_to_stage(0, 0)
        ex, _ = d.full_to_stage(d.full.width, 0)
        scale = d.full.width / (ex - ox)  # above 1 with fractional scaling
        fx, fy, fw, fh = win["frame"]
        left, top = max(0, round((fx - ox) * scale)), max(0, round((fy - oy) * scale))
        right = min(d.full.width, round((fx + fw - ox) * scale))
        bottom = min(d.full.height, round((fy + fh - oy) * scale))
        if right - left < 50 or bottom - top < 50:
            raise ValueError("Telegram's window is not on this monitor")
        dx, dy = ox + left / scale - fx, oy + top / scale - fy

        def place(box):
            return (box[0] / scale + dx, box[1] / scale + dy, box[2] / scale + dx, box[3] / scale + dy)
        return [(text, place(box), [(t, place(b)) for t, b in words])
                for text, box, words in ocr.read_lines(d.full.crop((left, top, right, bottom)))]

    def _search(self, win, query):
        """Types query in the search field. Returns (field, the lines under it); field is None if it didn't get there."""
        d = self.ctx.desktop
        # Out of an open chat, where ctrl+f would search its messages, then to the search field.
        d.key("Escape", 3)
        d.key("ctrl+f")
        d.sleep(0.3)
        d.key("ctrl+a")
        d.type(query)
        field, under = None, []
        for _ in range(2):  # the second look is for results that come from the server
            d.sleep(1.2)
            lines = self._look(win)
            tops = [box for _, _, box, _ in ocr.find(None, query, lines) if box[3] <= TOP]
            if tops:
                field = min(tops, key=lambda b: b[1])
                under = sorted((line for line in lines if line[1][1] > field[3] + 8
                                and abs(line[1][0] - field[0]) <= COLUMN), key=lambda line: line[1][1])
        return field, under

    def _open(self, names):
        d = self.ctx.desktop
        win = self._raise()
        # Telegram only finds what is spelled as saved; the first name alone also finds other
        # spellings of the rest, and _titles then compares the whole name.
        queries = list(dict.fromkeys([*names, *(n.split()[0] for n in names)]))[:SEARCHES]
        mentioned, strangers = False, False
        for query in queries:
            field, under = self._search(win, query)
            if field is None:
                return ("Error: the chat was not opened: the name didn't show up in Telegram's search field. "
                        "Take a screenshot to see what is there (it may be locked or showing a dialog).")
            limit = min((box[1] for text, box, _ in under if STRANGERS.search(text)), default=float("inf"))
            found = _titles(under, names)
            results = [box for box in found if box[1] < limit]
            if results:
                return self._click(win, names, field, results)
            strangers = strangers or bool(found)
            mentioned = mentioned or any(ocr.find(None, n, under) for n in names)
        why = ""
        if strangers:
            why = " Only public accounts that aren't among the user's own chats have it, so none was opened."
        elif mentioned:
            why = " It only appears inside messages, which is not that person's chat."
        return (f"Error: the chat was not opened: no chat has that name. Tried: {', '.join(queries)}.{why} "
                "Don't click a result that only mentions the name. Try once more with other spellings, or ask "
                "the user how the name is saved.")

    def _click(self, win, names, field, results):
        d = self.ctx.desktop
        fx, fy = win["frame"][:2]
        box = results[0]
        d.click_stage(fx + _x(box), fy + (box[1] + box[3]) / 2, 1, 1)
        for _ in range(TRIES):
            d.sleep(0.8)
            # The search field and the results may still show the name; only a new place is the header.
            if any(b[3] <= TOP and not any(_near(b, old) for old in (field, *results))
                   for b in _titles(self._look(win), names)):
                more = (f" {len(results) - 1} other results also have this name; this was the first."
                        if len(results) > 1 else "")
                return f"Opened and checked: the name is in the open chat's header.{more}"
        return ("Error: clicked the search result, but the chat's header doesn't show the name, so it may not "
                "have opened. Take one screenshot: if that chat's messages are open, go on. If not, don't click "
                "around for it; tell the user it didn't open.")


def _titles(lines, names):
    """Boxes of the lines that are a chat's name, one of names, top to bottom; not messages with it."""
    found = []
    for line in lines:
        text, box, _ = line
        if any(other is not line and 8 < box[1] - other[1][1] < UNDER_NAME
               and other[1][0] < box[2] and box[0] < other[1][2] for other in lines):
            continue
        for name in names:
            # The name and at most two words more, as in "Sara Mohammadi (work)".
            if len(text.split()) <= len(name.split()) + 2 and ocr.find(None, name, [line]):
                found.append(box)
                break
    return sorted(found, key=lambda b: b[1])


def _near(a, b):
    return abs(_x(a) - _x(b)) <= 40 and abs(a[1] - b[1]) <= 12


def _x(box):
    return (box[0] + box[2]) / 2
