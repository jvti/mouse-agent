from pathlib import Path

from online_voice import post
from plugin import Ear as Base
from voice import LANGUAGE


class Ear(Base):
    title = "شنیدن با ElevenLabs"
    label = "ElevenLabs"
    key = "ELEVENLABS_API_KEY"
    host = "api.elevenlabs.io"
    model = "scribe_v2"

    def hear(self, path, prompt, model):
        fields = {"model_id": model, "tag_audio_events": "false", **({"language_code": LANGUAGE} if LANGUAGE else {})}
        return post(f"https://{self.host}/v1/speech-to-text", headers={"xi-api-key": self.secret()}, data=fields,
                    files={"file": ("voice.wav", Path(path).read_bytes(), "audio/wav")})["text"]
