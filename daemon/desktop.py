"""The mouse, keyboard and screenshots of one session."""

import base64
import io
import os
import time
from pathlib import Path

from PIL import Image

import ocr
from shell_bus import Cancelled

# Screenshots are downscaled to fit this box; smaller uses less of the plan's limits.
MAX_W = int(os.environ.get("MOUSE_AGENT_MAX_WIDTH", "1024"))
MAX_H = int(os.environ.get("MOUSE_AGENT_MAX_HEIGHT", "640"))
# models.json "coordinates": "0-1000" is for models that point on a 0-1000 grid whatever the image
# size (Gemma does); the prompt and tool descriptions are changed to match and Desktop converts.
GRID = 1000


class Desktop:
    """What the mouse, keyboard and screen plugins work with; maps the model's coordinates to the stage.

    Claude sees one monitor (the one the session started on), downscaled to fit
    MAX_W x MAX_H. Coordinates it returns are in that screenshot's pixel space,
    or on a GRID x GRID scale of it while self.grid is set.
    """

    def __init__(self, shell, cancel):
        self.shell = shell
        self.cancel = cancel
        # Each session has its own: two can look at the screen at the same time.
        self.shot_path = Path(os.environ.get("XDG_RUNTIME_DIR", "/tmp")) / "mouse-agent" / f"screen-{id(self):x}.png"
        self.shot_path.parent.mkdir(mode=0o700, exist_ok=True)
        self.full = None  # last monitor capture at full resolution
        self.sent_size = None
        self.grid = False  # True while the model uses 0-GRID coordinates
        self.text_lines = None  # OCR of self.full, read on demand

    def _space(self):
        """Width and height of the space the model's coordinates are in."""
        if self.grid:
            return GRID, GRID
        if self.sent_size is None:
            self.capture()
        return self.sent_size

    # -- geometry --

    def _display(self):
        return self.shell.call("GetDisplay", reply="(iiiiii)")

    def to_stage(self, x, y):
        mx, my, mw, mh, _, _ = self._display()
        sw, sh = self._space()
        return mx + x * mw / sw, my + y * mh / sh

    def from_stage(self, x, y):
        mx, my, mw, mh, _, _ = self._display()
        sw, sh = self._space()
        return round((x - mx) * sw / mw), round((y - my) * sh / mh)

    # -- screenshots --

    def capture(self):
        mx, my, mw, mh, stage_w, _ = self._display()
        self.shell.call("Screenshot", "(s)", (str(self.shot_path),))
        with Image.open(self.shot_path) as img:
            scale = img.width / stage_w  # >1 with fractional scaling
            self.full = img.convert("RGB").crop((
                round(mx * scale), round(my * scale),
                round((mx + mw) * scale), round((my + mh) * scale)))
        self.shot_path.unlink(missing_ok=True)
        self.text_lines = None
        fit = min(1.0, MAX_W / self.full.width, MAX_H / self.full.height)
        sent = self.full.resize((round(self.full.width * fit), round(self.full.height * fit)),
                                Image.LANCZOS)
        self.sent_size = sent.size
        return sent

    def zoom(self, region):
        if self.full is None:
            self.capture()
        x0, y0, x1, y1 = region
        sw, sh = self._space()
        sx = self.full.width / sw
        sy = self.full.height / sh
        box = (max(0, round(min(x0, x1) * sx)), max(0, round(min(y0, y1) * sy)),
               min(self.full.width, round(max(x0, x1) * sx)),
               min(self.full.height, round(max(y0, y1) * sy)))
        if box[2] - box[0] < 2 or box[3] - box[1] < 2:
            raise ValueError("zoom region is empty")
        crop = self.full.crop(box)
        fit = min(4.0, MAX_W / crop.width, MAX_H / crop.height)
        return crop.resize((max(1, round(crop.width * fit)), max(1, round(crop.height * fit))),
                           Image.LANCZOS)

    # -- the text on the screen --

    def full_to_stage(self, x, y):
        mx, my, mw, mh, _, _ = self._display()
        return mx + x * mw / self.full.width, my + y * mh / self.full.height

    def read_text(self):
        """OCR of the screen as it is now: [(text, box, words)], boxes in pixels of self.full."""
        self.capture()
        self.text_lines = ocr.read_lines(self.full)
        return self.text_lines

    def center(self, box):
        """The center of a box in self.full, in the model's coordinates."""
        sw, sh = self._space()
        return [round((box[0] + box[2]) / 2 * sw / self.full.width),
                round((box[1] + box[3]) / 2 * sh / self.full.height)]

    # -- input --

    def sleep(self, seconds):
        if self.cancel.wait(seconds):
            raise Cancelled()

    def move(self, coordinate):
        self.move_stage(*self.to_stage(*coordinate))

    def click_stage(self, x, y, button, count):
        self.move_stage(x, y)
        self.sleep(0.05)
        self.shell.call("Click", "(uu)", (button, count))

    def move_stage(self, x, y):
        # Mutter sometimes drops an axis of a virtual device's first motion; verify once.
        for _ in range(3):
            self.shell.call("MoveTo", "(dd)", (x, y))
            time.sleep(0.02)
            px, py = self.shell.call("PointerPosition", reply="(ii)")
            if abs(px - x) <= 2 and abs(py - y) <= 2:
                return

    def with_modifiers(self, modifiers, action):
        if modifiers:
            self.shell.call("Key", "(ss)", (modifiers, "press"))
        try:
            action()
        finally:
            if modifiers:
                self.shell.call("Key", "(ss)", (modifiers, "release"))

    # The plugins' way to them.

    def click(self, args, button, count):
        """At args["coordinate"], or where the pointer is; args["text"] are keys held meanwhile."""
        if args.get("coordinate"):
            self.move(args["coordinate"])
            self.sleep(0.05)
        self.with_modifiers(args.get("text"), lambda: self.shell.call("Click", "(uu)", (button, count)))
        return self.settled()

    def button(self, pressed):
        """Presses or releases the left button."""
        self.shell.call("Button", "(ub)", (1, pressed))

    def pointer(self):
        """Where it is, in the model's coordinates."""
        return self.from_stage(*self.shell.call("PointerPosition", reply="(ii)"))

    def key(self, combo, times=1):
        for _ in range(times):
            self.shell.call("Key", "(ss)", (combo, "tap"))
            self.sleep(0.02)
        return self.settled()

    def type(self, text):
        self.shell.call("TypeText", "(s)", (text,), timeout_ms=120_000)
        return self.settled()

    def settled(self):
        """Lets the UI react before the next action."""
        self.sleep(0.15)
        return "OK"


def image_content(img):
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=85)
    return {"type": "image", "data": base64.b64encode(buf.getvalue()).decode(), "mimeType": "image/jpeg"}
