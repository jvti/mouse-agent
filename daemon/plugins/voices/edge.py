"""Microsoft Edge's read-aloud voices; free and without a key."""

from plugin import Voice as Base
from voice import SPEED


class Voice(Base):
    title = "صدای مایکروسافت"
    label = "مایکروسافت"
    host = "speech.platform.bing.com"
    file = "mp3"
    voices = [("fa-IR-FaridNeural", "فرید (مرد)"), ("fa-IR-DilaraNeural", "دلارا (زن)")]
    voice_setting = "MOUSE_AGENT_EDGE_VOICE"
    voices_en = [("en-US-AndrewNeural", "Andrew (مرد)"), ("en-US-AvaNeural", "Ava (زن)"), ("en-US-GuyNeural", "Guy (مرد)"),
                 ("en-US-JennyNeural", "Jenny (زن)"), ("en-GB-RyanNeural", "Ryan, British (مرد)"),
                 ("en-GB-SoniaNeural", "Sonia, British (زن)")]
    voice_setting_en = "MOUSE_AGENT_EDGE_VOICE_EN"

    async def make(self, text, voice, model):
        import edge_tts

        audio = bytearray()
        speech = edge_tts.Communicate(text, voice, rate=f"{round((SPEED - 1) * 100):+d}%", connect_timeout=5)
        async for chunk in speech.stream():
            if chunk["type"] == "audio":
                audio += chunk["data"]
        return bytes(audio)
