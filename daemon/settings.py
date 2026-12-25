"""What can be set (the environment, ~/.config/mouse-agent) and the few names every part shares."""

import os
from pathlib import Path

MODEL = os.environ.get("MOUSE_AGENT_MODEL") or "sonnet"
EFFORT = os.environ.get("MOUSE_AGENT_EFFORT", "low")
CONFIG_DIR = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "mouse-agent"
STATE_DIR = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state") / "mouse-agent"
PLUGIN_LIST = STATE_DIR / "plugins.json"  # for the settings window
# What the agent is called; the settings window writes it. The prompts say "Mouse Agent".
NAME = " ".join(os.environ.get("MOUSE_AGENT_NAME", "").split()) or "دستیار"
# Whether Mouse Agent is a man ("male"), a woman ("female") or neither (""): its manner, and in the
# extension its looks. The settings window writes it.
GENDER = os.environ.get("MOUSE_AGENT_GENDER", "").strip().lower()
if GENDER not in ("male", "female"):
    GENDER = ""

def _setting(name, default=""):
    """A setting from the environment, or from the env file for programs the settings window starts itself."""
    if name in os.environ:
        return os.environ[name]
    try:
        lines = (CONFIG_DIR / "env").read_text().splitlines()
    except OSError:
        return default
    found = [line.split("=", 1)[1].strip().strip("\"'") for line in lines if line.startswith(f"{name}=")]
    return found[-1] if found else default


# The language Mouse Agent talks in: "fa", "en", or "auto", the language of each message the user sends (Persian or
# English). Speech is heard and replies are read in it (voice.py reads the same setting). Empty meant "auto" before.
LANGUAGE = _setting("MOUSE_AGENT_LANGUAGE", "fa").strip().lower()
LANGUAGE = "auto" if LANGUAGE in ("", "auto") else LANGUAGE if LANGUAGE in ("fa", "en") else "fa"
# The language of the box, the settings window and what Mouse Agent says by itself (i18n.py): "fa" or "en".
UI_LANGUAGE = _setting("MOUSE_AGENT_UI_LANGUAGE").strip().lower()
if UI_LANGUAGE not in ("fa", "en"):
    UI_LANGUAGE = "en" if LANGUAGE == "en" else "fa"
# The language Mouse Agent speaks in by itself (its own news, reports), with nobody's message to follow: "Persian" or "English".
OWN_LANGUAGE = "English" if (UI_LANGUAGE if LANGUAGE == "auto" else LANGUAGE) == "en" else "Persian"
# The name as the user sees it: the default «دستیار» is written Mouse Agent in English.
SHOWN_NAME = "Mouse Agent" if NAME == "دستیار" and UI_LANGUAGE == "en" else NAME


def named(text):
    """The text with the agent's own name in place of Mouse Agent's."""
    if NAME == "دستیار":
        return text
    for whole in (' (in Persian: «دستیار», "assistant")', "Mouse Agent («دستیار»)", "«دستیار» (Mouse Agent)", "«دستیار»"):
        text = text.replace(whole, "" if whole.startswith(" (") else NAME)
    return text.replace("Mouse Agent", NAME)


CONFIRM_LINE = 45  # the box is narrow; lines are broken here so no part of a command is hidden
# Read replies aloud: "auto", the model decides for each reply; "voice", after a spoken command;
# "always", or "never".
SPEAK = os.environ.get("MOUSE_AGENT_SPEAK", "").strip() or "auto"
# Send a spoken command at once instead of leaving it in the box for Enter.
VOICE_SEND = os.environ.get("MOUSE_AGENT_VOICE_SEND", "0") == "1"
# Who turns speech into text: "model", this computer: the models.json model itself (Gemma 4 hears
# audio) while it is the main model, so the GPU holds one model instead of two, and the smaller
# Whisper while the main one is online; "whisper", the separate Whisper model; or online:
# "gemini", "elevenlabs" or "groq".
STT = os.environ.get("MOUSE_AGENT_STT", "model")
# Who reads replies: "piper", on this computer, or online: "edge", Microsoft's
# voices, or "gemini".
TTS = os.environ.get("MOUSE_AGENT_TTS", "piper")

# Talk mode, for models.json models: each message first goes to the model with this short
# prompt and no tools, so plain conversation is answered in a second or two instead of
# re-reading the agent's long prompt and tool list. Work on the computer comes back as a
# "TASK:" line and goes to the full agent. MOUSE_AGENT_TALK=0 turns it off.
TALK = os.environ.get("MOUSE_AGENT_TALK", "1") != "0"
# Messages of talk kept, across sessions, so Mouse Agent remembers what you were just talking about.
TALK_MESSAGES = 20
# Models change places in memory when Mouse Agent hasn't been used for this long (s); loading one the
# user is waiting for doesn't wait.
try:
    SWAP_IDLE = max(0.0, float(os.environ.get("MOUSE_AGENT_SWAP_MINUTES") or 2)) * 60
except ValueError:
    SWAP_IDLE = 120.0
# Tools in one batch call; the whole batch counts as one step.
MAX_BATCH = 20
