import base64
import io
import json
import shutil
import subprocess
import wave

import httpx

from online_voice import OnlineError, TIMEOUT
from plugin import Voice as Base
from voice import SPEED

RATE = 24000  # it streams 16-bit mono samples
WOMEN = "achernar aoede autonoe callirrhoe despina erinome gacrux kore laomedeia leda sulafat vindemiatrix zephyr"
MEN = ("achird algenib algieba alnilam charon enceladus fenrir iapetus orus "
       "puck rasalgethi sadachbia sadaltager schedar umbriel zubenelgenubi")


def _named(names, gender):
    return [(name, f"{name.capitalize()} ({gender}، چندزبانه)") for name in names.split()]


class Voice(Base):
    title = "صدای Gemini"
    label = "Gemini"
    key = "GEMINI_API_KEY"
    host = "generativelanguage.googleapis.com"
    file = "wav"
    voices = [("fa-ir-csagent-1", "فارسی‌زبان (مرد)"), ("fa-ir-techagent-1", "فارسی‌زبان (زن)"),
              *_named(WOMEN, "زن"), *_named(MEN, "مرد")]
    models = [("gemini-3.8-flash-tts", "3.8 Flash"), ("gemini-3.8-flash-lite-tts", "3.8 Flash-Lite (سریع‌تر)")]
    voice_setting = "MOUSE_AGENT_GEMINI_VOICE"
    # Its Persian voices read Persian; the others are multilingual.
    voices_en = [*_named("charon", "مرد"), *_named("kore", "زن"),
                 *_named(WOMEN.replace("kore", ""), "زن"), *_named(MEN.replace("charon", ""), "مرد")]
    voice_setting_en = "MOUSE_AGENT_GEMINI_VOICE_EN"
    model_setting = "MOUSE_AGENT_GEMINI_TTS_MODEL"

    async def make(self, text, voice, model):
        # Streamed because it comes in half the time, not to play it early. Not kept by the server.
        body = {"model": model, "store": False, "stream": True,
                "input": [{"type": "user_input", "content": [{"type": "text", "text": text}]}],
                "response_format": {"type": "audio"}, "generation_config": {"speech_config": [{"voice": voice}]}}
        samples, finished = bytearray(), False
        async with httpx.AsyncClient(timeout=TIMEOUT) as http:
            async with http.stream("POST", f"https://{self.host}/v1beta/interactions", json=body,
                                   headers={"x-goog-api-key": self.secret()}) as response:
                if response.status_code != 200:
                    text = (await response.aread()).decode(errors="replace")
                    raise OnlineError(f"HTTP {response.status_code}: {' '.join(text.split())[:300]}")
                async for line in response.aiter_lines():
                    if not line.startswith("data: {"):
                        continue
                    event = json.loads(line[6:])
                    if event.get("event_type") == "error" or event.get("error"):
                        raise OnlineError(str(event.get("error") or event)[:300])
                    finished = finished or event.get("event_type") == "interaction.completed"
                    samples += base64.b64decode((event.get("delta") or {}).get("data") or "")
        if not samples:
            return b""
        if not finished:  # half a reply is worse than the local voice reading all of it
            raise OnlineError("the speech was cut off")
        return _wav(_paced(bytes(samples)))


def _paced(samples):
    """At the user's speed, which Gemini has no setting for; needs ffmpeg."""
    if SPEED == 1 or not shutil.which("ffmpeg"):
        return samples
    form = ["-f", "s16le", "-ar", str(RATE), "-ac", "1"]
    done = subprocess.run(["ffmpeg", "-v", "error", *form, "-i", "-", "-af", f"atempo={SPEED}", *form, "-"],
                          input=samples, capture_output=True, timeout=10)
    return done.stdout or samples


def _wav(samples):
    file = io.BytesIO()
    with wave.open(file, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(samples)
    return file.getvalue()
