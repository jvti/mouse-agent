"""Several API keys for one service, separated by commas in env: when one is over its limit, the next
takes over. Limits are counted per model, so a key rests only for the model that ran out."""

import re
import time

# How long (s) a key rests when the service gives no time; each time in a row doubles it, up to the second.
REST, REST_DOUBLED = 60, 1800
REST_MAX = 24 * 3600
LIMIT = re.compile(r"HTTP 429|rate limit", re.IGNORECASE)
BAD_KEY = re.compile(r"HTTP 401|API key not valid|API_KEY_INVALID|API key expired", re.IGNORECASE)
RETRY_IN = re.compile(r"retry in (?:(\d+)h)?\s*(?:(\d+)m)?\s*(?:(\d+(?:\.\d+)?)s)?", re.IGNORECASE)

_until = {}  # (key, model) -> when it is worth trying again
_times = {}  # (key, model) -> how often in a row it was refused


def split(value):
    """The keys in a setting, each once."""
    return list(dict.fromkeys(re.findall(r"[^\s,،;]+", value or "")))


def retry_in(error):
    """The seconds a service asks to wait, or 0 when it doesn't say."""
    wait = RETRY_IN.search(str(error))
    hours, minutes, seconds = (float(n or 0) for n in wait.groups()) if wait else (0, 0, 0)
    return min(hours * 3600 + minutes * 60 + seconds, REST_MAX)


def refused(error):
    """Whether another key could do better: this one is over its limit, or isn't valid."""
    return bool(LIMIT.search(str(error)) or BAD_KEY.search(str(error)))


def rest(key, model, error):
    """Leaves a refused key alone for a while."""
    at = key, model
    _times[at] = _times.get(at, 0) + 1
    _until[at] = time.monotonic() + max(retry_in(error), min(REST * 2 ** (_times[at] - 1), REST_DOUBLED))


def worked(key, model):
    _until.pop((key, model), None)
    _times.pop((key, model), None)


def resting(key, model):
    """The seconds until a key is worth trying for a model; 0 when it is now."""
    return max(0.0, _until.get((key, model), 0) - time.monotonic())


def to_try(keys, model):
    """The keys that aren't resting, or else the one that is back first. [None] without any."""
    keys = list(keys or ()) or [None]
    return [key for key in keys if not resting(key, model)] or [min(keys, key=lambda key: resting(key, model))]
