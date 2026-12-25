import base64
from pathlib import Path

from online_voice import OnlineError, post
from plugin import Ear as Base


class Ear(Base):
    title = "شنیدن با Gemini"
    label = "Gemini"
    key = "GEMINI_API_KEY"
    host = "generativelanguage.googleapis.com"
    model = "gemini-3.5-flash-lite"

    def hear(self, path, prompt, model):
        audio = {"data": base64.b64encode(Path(path).read_bytes()).decode(), "format": "wav"}
        reply = post(f"https://{self.host}/v1beta/openai/chat/completions",
                     headers={"Authorization": f"Bearer {self.secret()}"},
                     json={"model": model, "messages": [
                         {"role": "system", "content": prompt},
                         {"role": "user", "content": [{"type": "input_audio", "input_audio": audio}]}]})
        try:
            return reply["choices"][0]["message"].get("content")
        except (KeyError, IndexError, TypeError, AttributeError):
            raise OnlineError(f"unexpected reply: {str(reply)[:200]}") from None
