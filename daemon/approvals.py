"""What needs the user's yes, and what counts as one. A self-upgrade can't change this file."""

import re

from i18n import tr
from settings import LANGUAGE

# Asking before a command runs. An answer is a yes when it has one of the first words and nothing
# but these: «آره، انجامش بده» is, «آره ولی تو دانلودها» isn't and goes to the model. "غ" is the y
# key on a Persian layout; the box uses the user's layout. In English the same: «yes, do it» is, «yes but not
# there» isn't.
YES_WORDS = {"y", "yes", "yeah", "yep", "yup", "ok", "okay", "sure", "go", "approve", "approved", "confirm", "غ", "بله", "آره", "اره", "آری", "باشه", "اوکی", "اوکیه", "حتما", "بزن", "انجام",
             "انجامش", "اجرا", "اجراش", "تایید", "تأیید", "موافقم"}
YES_FILLER = {"بده", "کن", "بکن", "میکنم", "دیگه", "بره", "لطفا", "مرسی", "ممنون", "خب", "دستیار", "همین", "همینو", "رو", "please",
              "بساز", "بگیر", "ببند", "پاک", "حذف", "نصب", "باز", "خاموش", "روشن", "نشون", "نشونم", "بشمار", "ببینم",
              "do", "it", "ahead", "run", "thanks", "thank", "you", "now", "that", "this", "just", "then", "fine", "right",
              "away", "go", "on", "install", "delete", "remove", "open", "close", "show", "me", "turn", "off"}
YES_VERB = re.compile(r"[^ن]\w+ش(?:ون)?")  # «آره، بسازش», «آره، پاکشون کن»; not «نسازش»
NO_WORDS = {"n", "no", "nope", "nah", "cancel", "stop", "don", "dont", "t", "never", "mind", "thanks", "thank", "you",
            "نه", "نخیر", "نکن", "نمیخوام", "نمیخواد", "بیخیال", "ولش", "لغو", "انصراف", "د", "کن", "مرسی", "ممنون"}
# For models that ask first: what the user is asked, next to the command itself.
ASK = {"type": "string", "description": "what the user is asked before it runs: one short, friendly question in "
       + {"fa": "spoken Persian", "en": "casual English",
          "auto": "the language of the user's command (Persian or English)"}[LANGUAGE] +
       " that says plainly what will happen, for someone who can't read commands, e.g. "
       "«می‌خوای فایل‌های پوشهٔ خونه رو نشونت بدم؟» or \"Shall I delete the report from Downloads?\". No command text in it"}
CONFIRM_QUESTION = "این دستور رو اجرا کنم؟"  # when the model didn't say what the command is for; tr()ed when asked
MAX_QUESTION = 200
MAX_CONFIRM_CHARS = 800  # longer commands wouldn't fit in the box, so they are refused


class Refused(Exception):
    """The user didn't approve a command; the text is for the model."""

    def __init__(self, text, said=False, no=False, answer=""):
        super().__init__(text)
        self.answer = answer  # what the user said, for the language of the reply to it
        self.no = no  # a plain no, which ends the task
        self.said = said  # they answered with something of their own, which is a message to the model


# Models reach for these from habit; they don't see Wayland windows. Not worth a question.
X11_TOOLS = re.compile(r"(?:^|[;&|(]\s*|\bsudo\s+)(?:wmctrl|xdotool)\b")
# sudo has no terminal here to ask for the password, so it always fails, after the user approved it.
SUDO = re.compile(r"(?:^|[;&|(`'\"]\s*)sudo\b")
NO_SUDO = ("sudo doesn't work here (it has no terminal for the password); nothing ran. Use pkexec instead: "
           "`pkexec <command>`, or `pkexec bash -c '...'` for pipes, with timeout=300.")


def check_command(name, args):
    """Refuses, before the user is asked, a command that can't work here."""
    if name == "run_action" and isinstance(args.get("args"), dict):
        name, args = args.get("name"), args["args"]
    if name in ("run_command", "job_start", "watch", "wait_until") and SUDO.search(str(args.get("command") or "")):
        raise ValueError(NO_SUDO)


def needs_approval(name, args):
    return name in ("run_command", "job_start", "watch") or \
        (name == "wait_until" and bool(args.get("command")))


def approval(tools, name, args):
    """What the user approves before this call runs, (question, command), or None if it doesn't ask."""
    if needs_approval(name, args):
        question = " ".join(str(args.get("ask") or "").split())
        if not question or len(question) > MAX_QUESTION or not re.search(r"[\u0600-\u06ff]" if LANGUAGE == "fa" else r"[\u0600-\u06ffA-Za-z]", question):
            question = tr(CONFIRM_QUESTION)
        return question, str(args.get("command", ""))
    asked = tools[name][2].approval(args)  # the plugins marked confirm
    return asked and (asked[0] or tr(CONFIRM_QUESTION), asked[1])


def answer_words(answer):
    answer = answer.lower().translate(str.maketrans({"ي": "ی", "ك": "ک", "\u200c": "", "ً": ""}))
    return re.findall(r"\w+", answer)


def is_no(answer):
    """Whether an answer is only a no. «نه، بذارش تو دانلودها» says more than that."""
    words = answer_words(answer)
    return not words or all(w in NO_WORDS for w in words)


def is_yes(answer):
    """Whether an answer, typed or spoken, approves the command."""
    words = answer_words(answer)
    return any(w in YES_WORDS for w in words) and \
        all(w in YES_WORDS | YES_FILLER or YES_VERB.fullmatch(w) for w in words)


# With one of these an answer is never a plain yes, whatever the model says.
HEDGES = {"ولی", "اما", "فقط", "بجز", "بجاش", "جز", "اول", "قبلش", "نه", "نکن", "نکنی", "نمیخوام", "نمیخواد", "صبر", "وایسا", "چرا",
          "اگه", "اگر", "بعدا", "فعلا", "but", "only", "not", "no", "dont", "don", "wait", "if", "instead", "except",
          "first", "later", "why", "unless", "hold"}


def judged(word, answer):
    """The model's word as "yes", "no", "change" or "unrelated"; None when it said something else."""
    found = re.findall(r"\b(YES|NO|CHANGE|UNRELATED)\b", word.upper())
    if len(set(found)) != 1:
        return None
    words = answer_words(answer)
    hedged = any(w in HEDGES for w in words) or "؟" in answer or "?" in answer
    return "change" if found[0] == "YES" and hedged else found[0].lower()
