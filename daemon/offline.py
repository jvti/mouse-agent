"""Going on with the local models when an online service doesn't answer."""

import asyncio
import contextlib
import logging
import os
import re
import time
from urllib.parse import urlparse

from gi.repository import GLib

from model_config import CHAT_MODELS, Ollama, is_local, reachable
from openai_backend import NoAnswer
from tool_runner import done_note
from i18n import tr

log = logging.getLogger("mouse-agent")

OFFER_TIMEOUT = 120  # seconds to answer "go on offline?"
# An online model that answered this recently (s) isn't checked again before the next command.
ANSWERED_LATELY = 60


# What went wrong, as the user can use it. The log has the error itself.
REASONS = (
    # tr()ed in in_words.
    (re.compile(r"HTTP 403"), "{name} درخواستم رو رد کرد (خطای ۴۰۳). معمولاً یعنی VPN قطعه یا سرور از این کشور جواب نمی‌ده."),
    (re.compile(r"HTTP 401|API key|authentication", re.IGNORECASE), "{name} کلیدم رو قبول نکرد. کلید API رو توی تنظیمات نگاه کن."),
    (re.compile(r"HTTP 429|rate limit|usage limit", re.IGNORECASE), "سهمیهٔ {name} فعلاً تموم شده.{then}"),
    (re.compile(r"HTTP 5\d\d|overloaded", re.IGNORECASE), "سرور {name} الان شلوغه.{then}"),
    (re.compile(r"Can't reach|Unable to connect|certificate|Timeout|در دسترس نیست|isn't reachable", re.IGNORECASE),
     "به {name} وصل نشدم. اینترنت یا VPN رو نگاه کن و دوباره بگو."),
)
TRY_LATER = " یه کم بعد دوباره بگو یا با Tab مدل رو عوض کن."


def in_words(name, error, then=None):
    """An online service's error in plain words, with what to do then; one that isn't known stays as it is."""
    then = tr(TRY_LATER) if then is None else then
    return next((tr(text, name=name, then=then) for pattern, text in REASONS if pattern.search(str(error))),
                str(error))


class Offline:
    """When an online service doesn't answer: the offer to go on with the local models."""

    def _online_parts(self, session):
        """What runs online now: part -> (its service's name, what it does, its address)."""
        parts = {}
        config = CHAT_MODELS.get(session.model)
        if config is None:
            url = urlparse(os.environ.get("ANTHROPIC_BASE_URL") or "https://api.anthropic.com")
            parts["main"] = (f"Claude ({session.model})", tr("فکر کردن"), url)
        elif not is_local(config):
            parts["main"] = (session.model, tr("فکر کردن"), urlparse(config["base_url"]))
        for part, service, what in (("stt", self.voice.online_stt, tr("شنیدن")), ("tts", self.voice.online_tts, tr("حرف زدن"))):
            if service and service.host:
                parts[part] = (service.label or service.name, what, urlparse(f"https://{service.host}"))
        return {part: (name, what, (url.hostname, url.port or (80 if url.scheme == "http" else 443)))
                for part, (name, what, url) in parts.items()}

    async def _ask_to_go_offline(self, session, part, error):
        """Asks whether the local models should take over from a service that didn't answer, and
        from the others that can't be reached either, so it's one question when the internet is
        down. True: they have; False: no; None: there is no way to ask."""
        parts = self._online_parts(session)
        if part not in parts:  # went offline meanwhile
            return True
        local = next((name for name, config in CHAT_MODELS.items() if is_local(config)), None)
        can = {"main": local is not None, "stt": local is not None or self.voice.installed(),
               "tts": self.voice.installed()}
        if not can[part] or session.cancel.is_set() or session.offer is not None:
            return False
        others = [p for p in parts if p != part and can[p]]
        up = await asyncio.gather(*(asyncio.to_thread(reachable, parts[p][2]) for p in others))
        down = [part, *(p for p, ok in zip(others, up) if not ok)]
        if len(down) > 1:
            question = tr("سرویس‌های آنلاین ({parts}) جواب نمی‌دهند. تا آخر این گفت‌وگو با مدل‌های محلی ادامه بدهم؟",
                          parts=tr("، ").join(parts[p][1] for p in down))
        else:
            name, what, _ = parts[part]
            question = tr("{name} برای {what} جواب نداد. تا آخر این گفت‌وگو با مدل محلی ادامه بدهم؟", name=name, what=what)
        if "main" in down and not await asyncio.to_thread(Ollama.holds, CHAT_MODELS[local]):
            question += "\n" + tr("(بار شدن {name} حدود ۲۰ ثانیه طول می‌کشد.)", name=local)
        log.info("offering to go offline: %s (%s)", ", ".join(down), error)
        session.offer = self.loop.create_future()
        try:
            try:
                session.shell.call("Offer", "(s)", (question,))
            except GLib.Error as e:  # an extension from before offers; log out and in
                log.info("can't offer (%s)", e.message)
                return None
            yes = await self._wait_answer(session.offer, OFFER_TIMEOUT)
        except TimeoutError:
            yes = False
            with contextlib.suppress(GLib.Error):
                session.shell.call("Offer", "(s)", ("",))
        finally:
            session.offer = None
        log.info("offline: %s", "yes" if yes else "no")
        if not yes or session.cancel.is_set():
            self.declined.update(down)
            return False
        self.offline.update(p for p in down if p != "main")
        if "main" in down:
            session.online_model = session.online_model or session.model
            session.model = local  # only here: the next box tries the online one again
            log.info("box %s goes on with %s", session.box, local)
            await self._reset_client(session)
            self._push_models(session)
            if self.sync_timer:
                self.sync_timer.cancel()
            await asyncio.to_thread(self._sync_models)  # with its badge
        return True

    def _offer_offline(self, part, error, session=None):
        """_ask_to_go_offline for the voice threads. Nothing is asked with no session open, or
        twice about reading aloud: the words are on the screen anyway."""
        if session is None:  # words of its own, in no box
            session = max(list(self.sessions.values()), key=lambda s: s.last_used, default=None)
        if session is None or session.cancel.is_set() or part == "tts" and part in self.declined:
            return False
        return asyncio.run_coroutine_threadsafe(
            self._ask_to_go_offline(session, part, error), self.loop).result()

    def _back_online(self):
        """The last box is closed: the next one tries the online services again."""
        self.offline.clear()
        self.declined.clear()

    async def _ask_main(self, session, text):
        """_ask, and when an online model doesn't answer, the offer to use a local one."""
        parts = self._online_parts(session)
        if "main" not in parts:
            return await self._ask(session, text)
        name, _, address = parts["main"]
        try:
            # Claude Code retries for minutes without internet; this says so at once.
            if time.monotonic() - self.answered_at > ANSWERED_LATELY and \
                    not await asyncio.to_thread(reachable, address):
                raise NoAnswer(tr("{name} در دسترس نیست؛ شاید اینترنت قطع است.", name=name))
            reply = await self._ask(session, text)
            self.answered_at = time.monotonic()
            return reply
        except NoAnswer as e:
            if session.cancel.is_set():
                raise
            self.answered_at = 0.0
            log.warning("%s didn't answer: %s", session.model, e)
            started = session.steps > 0
            if not await self._ask_to_go_offline(session, "main", e):
                return f"⚠ {in_words(session.model, e)}{done_note(session)}"
            if started:  # doing it all again could do some of it twice
                return tr("{name} آماده است. کار قبلی نیمه‌کاره ماند.{done} ببین تا کجا رفته و بگو از کجا ادامه بدهم.",
                          name=session.model, done=done_note(session))
            return await self._ask(session, text)
