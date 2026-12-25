"""Which models there are: the Claude names, models.json, and what a local server holds in memory."""

import json
import logging
import os
import socket
from urllib.parse import urlparse
from urllib.request import getproxies

import httpx

from plugin import secrets
from settings import CONFIG_DIR, MODEL
from i18n import tr

log = logging.getLogger("mouse-agent")

# Switches the user can put at the start of a command, e.g. "/opus /high open the project".
MODELS = ("opus", "sonnet", "haiku")
EFFORTS = ("low", "medium", "high", "xhigh", "max")

# The last model that answered, to start with next time. Turning Mouse Agent off (mouse-agent-power) removes it.
LAST_MODEL_PATH = CONFIG_DIR / "last-model.json"
CHAT_MODELS = {}  # switch name -> its entry in models.json; filled in by main()


def parse_settings(text):
    """Split leading switches off a command. Returns (model, effort, remaining text)."""
    model = effort = None
    while text.startswith("/"):
        word, _, rest = text.partition(" ")
        word = word[1:].lower()
        if word in ("model", "effort") and rest:  # "/effort high" works like "/high"
            word, _, rest = rest.strip().partition(" ")
            word = word.lower()
        if word in MODELS or word in CHAT_MODELS:
            model = word
        elif word in EFFORTS:
            effort = word
        elif word not in ("status", "model", "effort"):
            break  # not a switch, e.g. a path
        text = rest.strip()
    return model, effort, text


def load_models(path):
    """Reads models.json, {"switch": {"base_url": ..., "model": ...}}. Bad entries are skipped."""
    try:
        entries = json.loads(path.read_text())
        items = entries.items()
    except FileNotFoundError:
        return {}
    except (OSError, ValueError, AttributeError) as e:
        log.error("ignoring %s: %s", path, e)
        return {}
    models = {}
    keys = {}  # entries can share a key
    for name, config in items:
        name = name.lower()
        if name in (*MODELS, *EFFORTS, "status", "model", "effort"):
            log.error("%s: the name %s is taken", path, name)
        elif not isinstance(config, dict) or not config.get("base_url") or not config.get("model"):
            log.error("%s: %s needs base_url and model", path, name)
        elif config.get("coordinates", "pixels") not in ("pixels", "0-1000"):
            log.error("%s: %s: coordinates must be \"pixels\" or \"0-1000\"", path, name)
        elif not isinstance(config.get("fallbacks", []), list) or \
                not all(isinstance(model, str) for model in config.get("fallbacks", [])):
            log.error("%s: %s: fallbacks must be a list of model ids", path, name)
        else:
            # Out of the environment, or run_command would hand the key to the model.
            key_var = config.get("api_key_env")
            if key_var and key_var not in keys:
                keys[key_var] = secrets(key_var)
            models[name] = {**config, "api_keys": keys.get(key_var, [])}
    # The settings window also takes this one while no model uses it yet.
    os.environ.pop("OPENROUTER_API_KEY", None)
    return models


def is_local(config):
    """Whether a models.json model runs on this computer."""
    return urlparse(config["base_url"]).hostname in ("localhost", "127.0.0.1", "::1", "0.0.0.0")


def reachable(address):
    """Whether (host, port) takes connections. Behind a proxy it can't be told this way."""
    if getproxies():
        return True
    try:
        socket.create_connection(address, 5).close()
        return True
    except OSError:
        return False


def last_model():
    """The model to start with: the last that answered, unless the default was changed since."""
    try:
        saved = json.loads(LAST_MODEL_PATH.read_text())
        if saved["default"] == MODEL and (saved["model"] in MODELS or saved["model"] in CHAT_MODELS):
            return saved["model"]
    except FileNotFoundError:
        pass
    except (OSError, ValueError, KeyError, TypeError) as e:
        log.warning("ignoring %s: %s", LAST_MODEL_PATH, e)
    return MODEL


class Ollama:
    """Which models an Ollama server holds in memory. Other servers just don't answer."""

    @staticmethod
    def _url(config, path):
        parts = urlparse(config["base_url"])
        return f"{parts.scheme}://{parts.netloc}/api/{path}"

    @staticmethod
    def _full(name):
        return name if ":" in name.rsplit("/", 1)[-1] else f"{name}:latest"

    @classmethod
    def holds(cls, config):
        """True or False, or None when the server can't say."""
        try:
            response = httpx.get(cls._url(config, "ps"), timeout=5)
            response.raise_for_status()
            return cls._full(config["model"]) in [m["name"] for m in response.json()["models"]]
        except (httpx.HTTPError, ValueError, KeyError, TypeError):
            return None

    @classmethod
    def unload(cls, config):
        httpx.post(cls._url(config, "generate"), json={"model": config["model"], "keep_alive": 0},
                   timeout=60).raise_for_status()


# ---- a model for each API key ---------------------------------------------------------------------

# When the user puts in the key of one of these and no model of models.json is on its server yet, its best model that
# the service lists now is added to models.json (and so to Tab), with the next ones as fallbacks. The user asked for
# this on 2026-12-24. A model the user removed isn't added again: AUTO_PATH remembers the services already done.
AUTO_PATH = CONFIG_DIR / "auto-models.json"
PRESETS = [
    {"name": "gemini", "key": "GEMINI_API_KEY", "base_url": "https://generativelanguage.googleapis.com/v1beta/openai",
     "models": ["gemini-3.5-flash", "gemini-3.5-flash-lite", "gemini-3.1-flash-lite"], "vision": True,
     "coordinates": "0-1000", "extra": {"reasoning_effort": "low"}},
    {"name": "groq", "key": "GROQ_API_KEY", "base_url": "https://api.groq.com/openai/v1",
     "models": ["openai/gpt-oss-120b", "openai/gpt-oss-20b"], "vision": False, "extra": {"reasoning_effort": "low"}},
    # Free ones; which are free changes, so the first that is listed now.
    {"name": "openrouter", "key": "OPENROUTER_API_KEY", "base_url": "https://openrouter.ai/api/v1",
     "models": ["openai/gpt-oss-120b:free", "openai/gpt-oss-20b:free"], "free": True, "vision": False,
     "extra": {"reasoning_effort": "low"}},
]


def _listed(preset, key):
    """The model ids the service lists, or None when it didn't answer."""
    for _ in range(3):  # some services refuse a VPN address now and then
        try:
            response = httpx.get(preset["base_url"].rstrip("/") + "/models", timeout=15,
                                 headers={"Authorization": f"Bearer {key}"})
            if response.status_code == 200:
                return {str(m.get("id", "")).removeprefix("models/") for m in response.json().get("data", [])}
            log.info("auto models: %s answered %s", preset["name"], response.status_code)
        except (httpx.HTTPError, ValueError) as e:
            log.info("auto models: %s: %s", preset["name"], e)
    return None


def add_for_keys(path):
    """Adds to models.json a model for each key of PRESETS that has none there yet. Returns the names added."""
    try:
        entries = json.loads(path.read_text()) if path.exists() else {}
        done = set(json.loads(AUTO_PATH.read_text())) if AUTO_PATH.exists() else set()
    except (OSError, ValueError) as e:
        log.warning("auto models: can't read %s: %s", path, e)
        return []
    hosts = {urlparse(str(c.get("base_url", ""))).hostname for c in entries.values() if isinstance(c, dict)}
    added = []
    for preset in PRESETS:
        host = urlparse(preset["base_url"]).hostname
        keys = secrets(preset["key"])
        if host in hosts or preset["name"] in done or not keys:
            continue
        listed = _listed(preset, keys[0])
        if listed is None:
            continue  # tried again at the next start
        chosen = [m for m in preset["models"] if m in listed]
        if not chosen and preset.get("free"):
            chosen = sorted(m for m in listed if m.endswith(":free") and "gpt" in m)[:1]
        if not chosen:
            log.warning("auto models: %s lists none of %s", preset["name"], preset["models"])
            continue
        name = preset["name"]
        while name in entries or name in (*MODELS, *EFFORTS):
            name += "-2"
        entries[name] = {**entry_for(preset, chosen[0]), **({"fallbacks": chosen[1:3]} if chosen[1:] else {})}
        done.add(preset["name"])
        added.append(name)
        log.info("auto models: added %s (%s) for the %s key", name, chosen[0], preset["key"])
    if added:
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(json.dumps(entries, ensure_ascii=False, indent=2) + "\n")
        tmp.replace(path)
        AUTO_PATH.write_text(json.dumps(sorted(done)) + "\n")
    return added


# ---- for the settings window: a service's chat models, to tick which ones are in Tab --------------------------------

NOT_CHAT = ("whisper", "tts", "orpheus", "guard", "embed", "image", "audio", "live", "veo", "imagen", "aqa", "robotics",
            "computer-use", "transcribe", "moderation", "search", "deep-research", "nano-banana", "lyria")


def chat_models(preset, listed):
    """The ids a chat with Mouse Agent can use, best first: the preset's own order, then the rest by name."""
    found = [m for m in listed if not any(word in m.lower() for word in NOT_CHAT)]
    if preset["name"] == "gemini":
        found = [m for m in found if m.startswith(("gemini-", "gemma-"))]
    if preset.get("free"):  # hundreds otherwise; the free ones are the point of it here
        found = [m for m in found if m.endswith(":free")]
    first = [m for m in preset["models"] if m in found]
    return first + sorted(set(found) - set(first))


def entry_for(preset, model):
    """A models.json entry for one of a preset service's models."""
    return {"base_url": preset["base_url"], "model": model, "api_key_env": preset["key"], "vision": preset["vision"],
            **({"coordinates": preset["coordinates"]} if preset.get("coordinates") else {}),
            "extra": dict(preset["extra"])}


def _env_value(variable):
    """A setting as it is in env now, also before the service restarted with it."""
    env = CONFIG_DIR / "env"
    for line in reversed(env.read_text().splitlines() if env.exists() else []):
        if line.startswith(f"{variable}="):
            return line.split("=", 1)[1].strip().strip("\"'")
    return os.environ.get(variable, "")


def _cli(argv):
    """model_config.py models <key variable>: {"models": [ids], "entry": {...}, "best": id} or {"error": ...}, as JSON."""
    if len(argv) != 2 or argv[0] != "models":
        return {"error": _cli.__doc__}
    preset = next((p for p in PRESETS if p["key"] == argv[1]), None)
    if preset is None:
        return {"error": tr("این سرویس مدل چت ندارد")}
    key = next(iter(re.findall(r"[^\s,،;]+", _env_value(preset["key"]))), "")
    if not key:
        return {"error": tr("اول کلیدش را وارد کن")}
    listed = _listed(preset, key)
    if listed is None:
        return {"error": tr("سرویس جواب نداد؛ اینترنت یا VPN را نگاه کن")}
    models = chat_models(preset, listed)
    return {"models": models, "best": models[0] if models else "", "name": preset["name"],
            "entry": entry_for(preset, "")}


if __name__ == "__main__":
    import re
    import sys
    logging.basicConfig(level=logging.WARNING)
    print(json.dumps(_cli(sys.argv[1:]), ensure_ascii=False))
