"""The local model in memory, and the quick requests made of the models."""

import asyncio
import base64
import logging
import threading
import time
from pathlib import Path

import httpx

from model_config import CHAT_MODELS, Ollama, is_local
from notes import MEMORY
from openai_backend import ChatError, complete_text
from prompts import STT_PROMPT, TALK_RULES, persona, spoken_now
from settings import SWAP_IDLE, STT
from i18n import tr

log = logging.getLogger("mouse-agent")


class LocalModels:
    """Which local model is in memory, and the quick requests made of it: hearing, short sentences."""

    def _local_model(self):
        """The name of the local model something here uses now, or None: a box's main one, or the
        one that hears where Whisper isn't installed. Only this one stays in memory; with
        different ones in several boxes, that of the box used last."""
        local = [name for name, config in CHAT_MODELS.items() if is_local(config)]
        boxes = sorted(list(self.sessions.values()), key=lambda s: (s.busy, s.last_used), reverse=True)
        for model in [s.model for s in boxes] or [self.model]:
            if model in local:
                return model
        return local[0] if local and STT == "model" and not self.voice.installed() else None

    def _talk_config(self, name=None):
        """The model and request extras for quick talk: the current models.json model, else the first."""
        name = name or (self.model if self.model in CHAT_MODELS else next(iter(CHAT_MODELS), None))
        if name is None:
            return None, None
        config = CHAT_MODELS[name]
        extra = config.get("talk_extra")
        if extra is None:  # thinking makes a chat reply several times slower
            extra = dict(config.get("extra", {}))
            if "reasoning_effort" in extra:
                extra["reasoning_effort"] = "none"
        return config, extra

    def sync_models(self, delay=0.0):
        """Soon: the local model in use goes into memory, and the others out of it. The delay is
        for Tab, which passes over models on its way to one."""
        if self.sync_timer:
            self.sync_timer.cancel()
        self.sync_timer = threading.Timer(delay, self._sync_when_idle)
        self.sync_timer.daemon = True
        self.sync_timer.start()

    def _sync_when_idle(self):
        """A model someone waits for is loaded now. Everything else (a model nobody uses leaving,
        Whisper taking its place) waits until Mouse Agent isn't being used: until then, going back to
        the old model costs nothing."""
        wanted = self._local_model()
        if not (wanted and Ollama.holds(CHAT_MODELS[wanted]) is False):
            rest = SWAP_IDLE - (time.monotonic() - self.last_used)
            if self.busy() or rest > 0:
                self.sync_models(max(rest, 5))
                return
        self._sync_models()

    def _needs_whisper(self):
        """Whether Whisper is the one that hears, once the models are where they belong."""
        return not self.voice.online_stt and self.voice.installed() and \
            (STT == "whisper" or not self._local_model())

    def _sync_models(self):
        with self.sync_lock:
            wanted, freed = self._local_model(), False
            for name, config in CHAT_MODELS.items():
                if not is_local(config) or name == wanted or \
                        wanted and config["model"] == CHAT_MODELS[wanted]["model"]:
                    continue
                if Ollama.holds(config):
                    try:
                        Ollama.unload(config)
                        freed = True
                        log.info("model %s left memory, nothing uses it now", config["model"])
                    except httpx.HTTPError as e:
                        log.warning("unloading %s failed: %s", config["model"], e)
            whisper = self._needs_whisper()
            if not whisper or freed:  # freed: it may be on the CPU, for lack of room until now
                self.voice.free_whisper()
            if wanted is None:
                if whisper:
                    if freed:
                        time.sleep(2)  # the server's process lets go of the GPU a moment later
                    try:
                        self.voice.load_whisper()
                    except (OSError, ValueError) as e:
                        log.warning("loading whisper failed: %s", e)
                return
            if Ollama.holds(CHAT_MODELS[wanted]) is False:
                try:
                    with self.loading.show(tr("مدل {name}", name=wanted)):
                        self._warm_up(wanted)
                except Exception as e:
                    log.warning("loading %s failed: %s", wanted, e)
            else:
                try:
                    self._warm_up(wanted)
                except Exception as e:
                    log.warning("warming up the model failed: %s", e)

    def _warm_up(self, name):
        """Loads the model now, so the first word to Mouse Agent isn't a minute's wait."""
        config, extra = self._talk_config(name)
        start = time.monotonic()
        # With talk's own prompt, so the server already holds it ready for the first message.
        prompt = f"{persona()}{TALK_RULES}\n\nThe clock: {spoken_now()}.{MEMORY.prompt()}"
        future = asyncio.run_coroutine_threadsafe(complete_text(
            config, prompt, [{"role": "user", "content": "سلام"}],
            {**extra, "max_tokens": 1}), self.loop)
        future.result(timeout=600)
        log.info("model %s loaded in %.0fs", config["model"], time.monotonic() - start)

    def _pick_stt(self):
        """Who hears on this computer, also when an online service fails: the local model if it
        is in memory anyway, else Whisper (None), which is smaller and loads sooner."""
        if STT == "whisper" or not CHAT_MODELS:
            return None
        return self._hear if self._held_model() or not self.voice.installed() else None

    def _held_model(self):
        """The local model in use, or one still in memory from before, or None."""
        return self._local_model() or next(
            (name for name, config in CHAT_MODELS.items() if is_local(config) and Ollama.holds(config)), None)

    def _hear(self, path):
        """Speech to text by the models.json model, from the voice thread."""
        data = Path(path).read_bytes()
        if len(data) < 16000 * 2 * 0.3:  # under 0.3 s of 16 kHz 16-bit audio
            return ""
        config, extra = self._talk_config(self._held_model())
        if config is None:
            raise ChatError("No local model to hear with.")
        message = {"role": "user", "content": [{"type": "input_audio", "input_audio": {
            "data": base64.b64encode(data).decode(), "format": "wav"}}]}
        future = asyncio.run_coroutine_threadsafe(
            complete_text(config, STT_PROMPT, [message], {**extra, "temperature": 0}), self.loop)
        text, _ = future.result(timeout=120)
        return " ".join(text.split())

    def _compose(self, prompt, text):
        """For Life, from its thread: one quick model reply, or None without a models.json model."""
        config, _ = self._talk_config()
        if config is None or is_local(config) and not Ollama.holds(config):
            return None  # not worth loading a model for; the plain sentence does
        # With the model's usual thinking, not talk's: slower (half a minute on a small local
        # model) but the sentence keeps its facts; nobody is waiting for these.
        extra = dict(config.get("extra", {}))
        future = asyncio.run_coroutine_threadsafe(
            complete_text(config, prompt, [{"role": "user", "content": text}], extra), self.loop)
        reply, _ = future.result(timeout=180)
        return reply

    def write(self, prompt, text, seconds=180):
        """For plugins working on their own (Telegram), from their thread: one reply, by the main model if it is
        an online models.json one, else another online one, the local one already in memory, or at last Claude
        (sonnet, from the plan). Raises ChatError when none answered."""
        online = [name for name, config in CHAT_MODELS.items() if not is_local(config)]
        names = sorted(online, key=lambda name: name != self.model)
        held = self._held_model()
        names += [held] if held else []
        messages = [{"role": "user", "content": text}]
        problems = []
        for name in names:
            config = CHAT_MODELS[name]
            future = asyncio.run_coroutine_threadsafe(
                complete_text(config, prompt, messages, dict(config.get("extra", {}))), self.loop)
            try:
                reply, _ = future.result(timeout=seconds)
                return reply
            except Exception as e:  # ChatError, a timeout: the next one may do
                future.cancel()
                log.warning("writing with %s failed: %s", name, e)
                problems.append(f"{name}: {e}")
        future = asyncio.run_coroutine_threadsafe(_claude_text(prompt, text), self.loop)
        try:
            return future.result(timeout=seconds)
        except Exception as e:
            future.cancel()
            problems.append(f"claude: {e}")
        raise ChatError("; ".join(problems)[:500])


async def _claude_text(prompt, text, model="sonnet"):
    """One reply of Claude's with no tools, through the Claude Code login."""
    from claude_agent_sdk import ClaudeAgentOptions, ClaudeSDKClient, ResultMessage
    client = ClaudeSDKClient(ClaudeAgentOptions(system_prompt=prompt, model=model, tools=[], setting_sources=[],
                                                max_turns=1))
    result = None
    try:
        async with asyncio.timeout(150):
            await client.connect()
            await client.query(text)
            async for item in client.receive_response():
                if isinstance(item, ResultMessage):
                    result = item
    finally:
        await client.disconnect()
    if result is None or result.is_error or not result.result:
        raise ChatError(f"claude: {(result.result or result.subtype) if result else 'no answer'}")
    return result.result
