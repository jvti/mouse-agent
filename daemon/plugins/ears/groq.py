from pathlib import Path

from online_voice import post
from plugin import Ear as Base
from voice import LANGUAGE, PROMPTS


class Ear(Base):
    title = "شنیدن با Groq"
    label = "Groq"
    key = "GROQ_API_KEY"
    host = "api.groq.com"
    model = "whisper-large-v3"

    def hear(self, path, prompt, model):
        fields = {"model": model, "temperature": "0"}
        if LANGUAGE:
            fields["language"] = LANGUAGE
        if LANGUAGE in PROMPTS:
            fields["prompt"] = PROMPTS[LANGUAGE]
        return post(f"https://{self.host}/openai/v1/audio/transcriptions",
                    headers={"Authorization": f"Bearer {self.secret()}"}, data=fields,
                    files={"file": ("voice.wav", Path(path).read_bytes(), "audio/wav")})["text"]
