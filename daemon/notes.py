"""What Mouse Agent remembers between sessions."""

import logging
import threading

from settings import CONFIG_DIR

log = logging.getLogger("mouse-agent")

# Notes the agent keeps between sessions, one per line; the user can edit the file.
MEMORY_PATH = CONFIG_DIR / "memory.txt"
MAX_MEMORIES = 100
MAX_MEMORY_CHARS = 300


class Memory:
    """Notes the model keeps between sessions, in a text file, one per line."""

    def __init__(self, path):
        self.path = path
        self.lock = threading.Lock()

    def load(self):
        try:
            return [line.strip() for line in self.path.read_text().splitlines() if line.strip()]
        except FileNotFoundError:
            return []
        except (OSError, UnicodeDecodeError) as e:
            log.warning("can't read %s: %s", self.path, e)
            return []

    def _save(self, notes):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_name(self.path.name + ".tmp")
        tmp.write_text("".join(f"{note}\n" for note in notes))
        tmp.chmod(0o600)
        tmp.replace(self.path)

    def prompt(self):
        notes = self.load()
        if not notes:
            return "\n\nYour notes from earlier sessions: none yet."
        return "\n\nYour notes from earlier sessions:\n" + "\n".join(f"- {note}" for note in notes)

    def remember(self, note):
        text = _one_line(note)
        if len(text) > MAX_MEMORY_CHARS:
            raise ValueError(f"Too long; keep a note under {MAX_MEMORY_CHARS} characters.")
        with self.lock:
            notes = self.load()
            if text in notes:
                return "Already in your notes."
            if len(notes) >= MAX_MEMORIES:
                raise ValueError(f"Your notes are full ({MAX_MEMORIES}); forget an outdated one first.")
            self._save([*notes, text])
        return "Saved."

    def forget(self, part):
        """Deletes the one note that contains part."""
        text = _one_line(part)
        with self.lock:
            notes = self.load()
            matches = [note for note in notes if text.casefold() in note.casefold()]
            if not matches:
                raise ValueError("No note contains that text. Notes:\n" + "\n".join(notes))
            if len(matches) > 1 and text not in notes:
                raise ValueError("More than one note contains that text; give more of it:\n" + "\n".join(matches))
            note = text if text in notes else matches[0]
            notes.remove(note)
            self._save(notes)
        return f"Forgot: {note}"


def _one_line(text):
    text = " ".join(str(text).split())
    if not text:
        raise ValueError("text is empty")
    return text


MEMORY = Memory(MEMORY_PATH)
