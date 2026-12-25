"""Finding text on a screenshot, for clicking things by their label.

Small models point badly (gemma4:e2b misses by up to ~300 px on a full screen), but they
can name what they want to click. OCR turns that name into exact coordinates. Uses the
system libtesseract through ctypes, so no extra packages are needed.
"""

import ctypes
import ctypes.util
import difflib
import os
import re
import threading
import unicodedata

from PIL import Image, ImageOps

TESSDATA = os.environ.get("MOUSE_AGENT_TESSDATA", "/usr/share/tesseract/tessdata")
SCALE = 2           # small UI text reads much better upscaled
MIN_SCORE = 0.75    # how closely a line must match the wanted text
PSM_SPARSE_TEXT = 11  # a screen is scattered text, not a page

_lock = threading.Lock()
_api = None


class OcrError(Exception):
    pass


def _lib():
    name = ctypes.util.find_library("tesseract") or "libtesseract.so.5"
    try:
        lib = ctypes.CDLL(name)
    except OSError:
        raise OcrError("Text recognition isn't available (libtesseract is not installed).") from None
    lib.TessBaseAPICreate.restype = ctypes.c_void_p
    lib.TessBaseAPIInit3.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_char_p]
    lib.TessBaseAPISetPageSegMode.argtypes = [ctypes.c_void_p, ctypes.c_int]
    lib.TessBaseAPISetImage.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int,
                                        ctypes.c_int, ctypes.c_int, ctypes.c_int]
    lib.TessBaseAPISetSourceResolution.argtypes = [ctypes.c_void_p, ctypes.c_int]
    lib.TessBaseAPIGetTsvText.argtypes = [ctypes.c_void_p, ctypes.c_int]
    lib.TessBaseAPIGetTsvText.restype = ctypes.c_void_p
    lib.TessDeleteText.argtypes = [ctypes.c_void_p]
    return lib


def _languages():
    """eng plus Persian when its traineddata is there."""
    have = set(os.listdir(TESSDATA)) if os.path.isdir(TESSDATA) else set()
    return "+".join(lang for lang in ("eng", "fas") if f"{lang}.traineddata" in have) or "eng"


def _init():
    global _api
    if _api is None:
        lib = _lib()
        handle = lib.TessBaseAPICreate()
        if lib.TessBaseAPIInit3(handle, TESSDATA.encode(), _languages().encode()) != 0:
            raise OcrError(f"Text recognition can't load its language data from {TESSDATA}.")
        lib.TessBaseAPISetPageSegMode(handle, PSM_SPARSE_TEXT)
        _api = (lib, handle)
    return _api


def _prepare(img):
    """Grayscale, dark text on light (dark themes read badly otherwise), upscaled."""
    gray = ImageOps.grayscale(img)
    if sum(gray.resize((64, 36)).getdata()) / (64 * 36) < 128:
        gray = ImageOps.invert(gray)
    return gray.resize((gray.width * SCALE, gray.height * SCALE), Image.LANCZOS)


def read_lines(img):
    """Text on img as [(text, (left, top, right, bottom), [(word, box), ...])] in img pixels."""
    gray = _prepare(img)
    with _lock:
        lib, handle = _init()
        data = gray.tobytes()
        lib.TessBaseAPISetImage(handle, data, gray.width, gray.height, 1, gray.width)
        lib.TessBaseAPISetSourceResolution(handle, 144)
        ptr = lib.TessBaseAPIGetTsvText(handle, 0)
        if not ptr:
            return []
        try:
            tsv = ctypes.string_at(ptr).decode("utf-8", "replace")
        finally:
            lib.TessDeleteText(ptr)
    lines = {}
    for row in tsv.splitlines():
        cols = row.split("\t")
        if len(cols) < 12 or cols[0] != "5" or not cols[11].strip():
            continue  # level 5 rows are words
        try:
            conf = float(cols[10])
            left, top, width, height = (int(c) for c in cols[6:10])
        except ValueError:
            continue
        if conf < 30:
            continue
        key = tuple(cols[1:5])  # page, block, paragraph, line
        box = (left // SCALE, top // SCALE, (left + width) // SCALE, (top + height) // SCALE)
        lines.setdefault(key, []).append((cols[11], box))
    result = []
    for words in lines.values():
        result.extend(_split_gaps(words))
    return result


def _split_gaps(words):
    """One OCR line can join separate widgets on a row; split it where words are far apart."""
    groups, current = [], [words[0]]
    for word in words[1:]:
        prev = current[-1][1]
        height = max(prev[3] - prev[1], word[1][3] - word[1][1], 1)
        if word[1][0] - prev[2] > 1.5 * height:
            groups.append(current)
            current = []
        current.append(word)
    groups.append(current)
    return [(" ".join(t for t, _ in group), _union([b for _, b in group]), group)
            for group in groups]


def _union(boxes):
    return (min(b[0] for b in boxes), min(b[1] for b in boxes),
            max(b[2] for b in boxes), max(b[3] for b in boxes))


def _norm(text):
    text = unicodedata.normalize("NFKC", text).lower()
    text = text.replace("ي", "ی").replace("ك", "ک").replace("‌", " ")
    return re.sub(r"[^\w]+", " ", text).strip()


def find(img, wanted, lines=None):
    """The text best matching wanted, best first: [(score, text, box, phrase_box)].

    box covers the matching words; phrase_box also covers the words joined to them at
    normal word spacing (a caption OCR only partly read), for looking beside the text.
    """
    target = _norm(wanted)
    if not target:
        raise OcrError("Give the text to look for.")
    n = len(target.split())
    found = []
    for _, _, raw in lines if lines is not None else read_lines(img):
        words = [(_norm(t), b) for t, b in raw]
        # Compare against runs of about as many words as wanted, so "Settings" matches
        # within "Configuration Settings Help" and the box narrows to that word.
        best = None
        for size in {max(1, n - 1), n, n + 1}:
            for i in range(max(1, len(words) - size + 1)):
                run = [w for w in words[i:i + size] if w[0]]
                if not run:
                    continue
                part = " ".join(t for t, _ in run)
                score = difflib.SequenceMatcher(None, target, part).ratio()
                if best is None or score > best[0]:
                    best = (score, part, _union([b for _, b in run]), i, i + size)
        if best is None or best[0] < MIN_SCORE:
            continue
        score, part, box, i, j = best
        phrase = [b for _, b in words[i:j]]
        for k in range(j, len(words)):  # words that follow closely belong to the caption
            if not _close(phrase[-1], words[k][1]):
                break
            phrase.append(words[k][1])
        for k in range(i - 1, -1, -1):
            if not _close(words[k][1], phrase[0]):
                break
            phrase.insert(0, words[k][1])
        found.append((score, part, box, _union(phrase)))
    found.sort(key=lambda f: (-f[0], f[2][1], f[2][0]))
    return found


def suggest(lines, wanted, count=6):
    """The lines most like wanted, for telling the model what is there instead."""
    target = _norm(wanted)
    scored = sorted(((difflib.SequenceMatcher(None, target, _norm(t)).ratio(), t)
                     for t, _, _ in lines if _norm(t)), reverse=True)
    return [t for score, t in scored[:count] if score > 0.3]


def _close(a, b):
    """Whether word box b follows word box a at normal word spacing."""
    height = max(min(a[3] - a[1], b[3] - b[1]), 6)
    return 0 <= b[0] - a[2] <= 0.6 * height


def control_beside(img, box, side, reach=220):
    """Center of the first non-background shape beside a text box (a switch, checkbox or
    radio next to its caption), or None. side is "left" or "right"."""
    shape = _shape_beside(img, box, side, reach)
    return None if shape is None else ((shape[0] + shape[2]) / 2, (shape[1] + shape[3]) / 2)


def adjacent_control(img, box, phrase, lines):
    """A toggle switch right next to a caption, as control_beside's point, or None.

    Small models give the caption of a switch, not the side it is on. Only the distinctive
    pill of a switch counts (about twice as wide as tall, clearly taller than the text,
    close to it and not recognized text); icons, badges and checkboxes look too much like
    other things, so those need beside= or the accessibility path.
    """
    height = box[3] - box[1]  # of the matched words; joined ones can be misread blobs
    words = [b for _, _, ws in lines for t, b in ws if _norm(t)]
    caption = (phrase[0], box[1], phrase[2], box[3])
    for side in ("right", "left"):
        shape = _shape_beside(img, caption, side, reach=round(1.6 * height) + 4)
        if shape is None:
            continue
        x0, y0, x1, y1 = shape
        w, h = x1 - x0 + 1, y1 - y0 + 1
        if not (1.6 * height <= h <= 3 * height and 1.4 <= w / h <= 2.4):
            continue
        if any(b[0] < x1 and x0 < b[2] and b[1] < y1 and y0 < b[3] for b in words):
            continue  # it is text, not a control
        return (x0 + x1) / 2, (y0 + y1) / 2
    return None


def _shape_beside(img, box, side, reach, extent=220):
    """Box (left, top, right, bottom) of the first non-background shape beside box that
    starts within reach of it, or None. The shape itself may go on up to extent."""
    left, top, right, bottom = box
    height = max(bottom - top, 8)
    cy = (top + bottom) // 2
    y0, y1 = max(0, cy - 2 * height), min(img.height, cy + 2 * height)
    if side == "right":
        x0, x1 = min(img.width, right + 3), min(img.width, right + max(reach, extent))
    else:
        x0, x1 = max(0, left - max(reach, extent)), max(0, left - 3)
    if x1 - x0 < 4 or y1 - y0 < 4:
        return None
    region = ImageOps.grayscale(img.crop((x0, y0, x1, y1)))
    w, h = region.size
    px = region.load()
    # The background is what most of the region's border is.
    border = [px[x, 0] for x in range(w)] + [px[x, h - 1] for x in range(w)]
    background = sorted(border)[len(border) // 2]

    def ink(x, y):
        return abs(px[x, y] - background) > 35

    # Only the band around the text's own line counts for finding where the shape starts,
    # so a neighbour above or below doesn't get picked.
    band = range(max(0, cy - height // 2 - y0), min(h, cy + height // 2 + 1 - y0))
    columns = [any(ink(x, y) for y in band) for x in range(w)]
    order = range(w) if side == "right" else range(w - 1, -1, -1)
    start = next((x for x in order if columns[x]), None)
    if start is None or (start if side == "right" else w - 1 - start) > reach:
        return None
    # Follow the shape outward, allowing small gaps (a switch's knob inside its track).
    end, gap = start, 0
    step = 1 if side == "right" else -1
    x = start
    while 0 <= x + step < w and gap <= 4:
        x += step
        if columns[x]:
            end, gap = x, 0
        else:
            gap += 1
    a, b = sorted((start, end))
    rows = {y for y in range(h) if any(ink(x, y) for x in range(a, b + 1))}
    if not rows:
        return None
    # Keep the rows connected to the text's line, not things stacked above or below.
    mid = cy - y0
    top_row = bottom_row = min(rows, key=lambda y: abs(y - mid))
    while top_row - 1 in rows or top_row - 2 in rows:
        top_row -= 1 if top_row - 1 in rows else 2
    while bottom_row + 1 in rows or bottom_row + 2 in rows:
        bottom_row += 1 if bottom_row + 1 in rows else 2
    return x0 + a, y0 + top_row, x0 + b, y0 + bottom_row
