#!/usr/bin/env python3
"""Mouse Agent's Persian voice: Pocket-TTS Farsi v2 with the Homo-GE2PE G2P in front of it.

Piper reads Persian through espeak-ng, which guesses the short vowels and the ezafe that
Persian doesn't write, and often guesses wrong. Here a small model trained for exactly
that (Homo-GE2PE, 8M parameters) turns the text into phonemes, and Pocket-TTS Farsi v2
(100M) speaks them in the voice of a short prompt recording. Both run on the CPU, so the
GPU stays with the chat model.

Runs in its own venv (torch, transformers, the pocket-tts fork that accepts this model).
  serve <voice.wav>            JSON lines on stdin: {"text": ..., "path": ...} -> {"ok": true}
  say <voice.wav> <text> <out.wav>

Models: mehdi-hf/pocket-tts-farsi-v2 (CC-BY-NC-4.0: personal use only) and
mehdi-hf/Homo-GE2PE-Persian-HF (MIT), downloaded from Hugging Face on first use.
"""

import json
import re
import sys
import time
import wave
from pathlib import Path

import numpy as np
import torch

TTS_REPO = "mehdi-hf/pocket-tts-farsi-v2"
G2P_REPO = "mehdi-hf/Homo-GE2PE-Persian-HF"
# The model card: 9-16 tokens per chunk is the clean band, 18 is safe, 21+ never ends.
MAX_TOKENS = 18
# A generation longer than tokens / 3 + 2 seconds ran away; it is tried again.
TRIES = 3
# Each chunk is generated on its own; to sound like one sentence, their own silence is cut
# and they are joined with a breath inside a sentence and a real pause between sentences.
WORD_GAP = 0.05
SENTENCE_GAP = 0.25
EDGE = 0.03  # sound kept before the first and after the last loud sample of a chunk
FADE = 0.008  # against clicks where chunks meet
SILENCE = 0.012  # amplitude below which a chunk's start and end count as silence
PROMPT_SECONDS = 5.0  # longer voice prompts fail
TO_PHONEMES = str.maketrans({"/": "a", "a": "A", "@": "?", "$": "S", "c": "C"})
# Clause ends, where chunks may break; sentence ends get a longer pause.
BREAKS = re.compile(r"(?<=[.!؟?،,;؛:\n])\s+")
SENTENCE_END = re.compile(r"[.!؟?\n]$")
DROP = re.compile(r"[\"«»()\[\]{}*_#`~<>|]|[\U0001F000-\U0001FAFF☀-➿️]")


class Speaker:
    def __init__(self, prompt):
        from huggingface_hub import hf_hub_download
        from pocket_tts import TTSModel
        from transformers import AutoTokenizer, T5ForConditionalGeneration
        import sentencepiece

        torch.set_num_threads(max(2, min(8, torch.get_num_threads())))
        sys.path.insert(0, str(Path(hf_hub_download(TTS_REPO, "normalize_fa.py")).parent))
        from normalize_fa import normalize_for_model
        self.normalize = normalize_for_model
        self.pieces = sentencepiece.SentencePieceProcessor(
            model_file=hf_hub_download(TTS_REPO, "tokenizer_ph.model"))
        self.g2p_tok = AutoTokenizer.from_pretrained(G2P_REPO)
        self.g2p = T5ForConditionalGeneration.from_pretrained(G2P_REPO).eval()
        self.tts = TTSModel.load_model(config=f"hf://{TTS_REPO}/model.yaml")
        self.rate = self.tts.sample_rate
        self.voice = self.tts.get_state_for_audio_prompt(str(prompt))

    def phonemes(self, texts):
        texts = [self.normalize(t).replace("؟", "").replace("?", "") for t in texts]
        enc = self.g2p_tok(texts, padding=True, add_special_tokens=False,
                           return_attention_mask=True, return_tensors="pt")
        with torch.inference_mode():
            out = self.g2p.generate(enc["input_ids"], attention_mask=enc["attention_mask"],
                                    num_beams=5, min_length=1, max_length=512, early_stopping=True)
        return [s.strip().translate(TO_PHONEMES).replace("1", "")
                for s in self.g2p_tok.batch_decode(out, skip_special_tokens=True)]

    def count(self, phonemes):
        return len(self.pieces.encode(phonemes))

    def chunks(self, text):
        """[(phonemes, ends a sentence)], as few and as long as the model allows: clauses
        of one sentence are joined up to MAX_TOKENS, and only a clause too long on its own
        is split, at word boundaries."""
        clauses = [c.strip() for c in BREAKS.split(" ".join(DROP.sub(" ", text).split())) if c.strip()]
        clauses = [c for c in clauses if re.search(r"\w", c)]
        if not clauses:
            return []
        units = []  # (phonemes, ends a sentence)
        for clause, ph in zip(clauses, self.phonemes(clauses)):
            words, current = ph.split(), []
            for word in words:
                if current and self.count(" ".join(current + [word])) > MAX_TOKENS:
                    units.append((" ".join(current), False))
                    current = []
                current.append(word)
            if current:
                units.append((" ".join(current), bool(SENTENCE_END.search(clause))))
        units[-1] = (units[-1][0], True)
        out = []
        for ph, end in units:
            if out and not out[-1][1] and self.count(f"{out[-1][0]} {ph}") <= MAX_TOKENS:
                out[-1] = (f"{out[-1][0]} {ph}", end)
            else:
                out.append((ph, end))
        return out

    def _generate(self, chunk):
        cap = self.count(chunk) / 3.0 + 2.0
        audio = None
        for _ in range(TRIES):
            audio = self.tts.generate_audio(self.voice, chunk).numpy().astype(np.float32)
            if len(audio) / self.rate <= cap:
                break
        audio = audio[:int(cap * self.rate)]  # a runaway that never stopped is cut
        loud = np.flatnonzero(np.abs(audio) > SILENCE)
        if len(loud):
            edge = int(EDGE * self.rate)
            audio = audio[max(0, loud[0] - edge):loud[-1] + edge]
        fade = min(int(FADE * self.rate), len(audio) // 2)
        if fade:
            ramp = np.linspace(0, 1, fade, dtype=np.float32)
            audio[:fade] *= ramp
            audio[-fade:] *= ramp[::-1]
        return audio

    def speak(self, text, path):
        start = time.monotonic()
        parts = []
        chunks = self.chunks(text)
        for chunk, sentence_end in chunks:
            gap = SENTENCE_GAP if sentence_end else WORD_GAP
            parts += [self._generate(chunk), np.zeros(int(self.rate * gap), dtype=np.float32)]
        if not parts:
            return {"ok": False}
        pcm = np.clip(np.concatenate(parts[:-1]), -1, 1)
        with wave.open(str(path), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(self.rate)
            w.writeframes((pcm * 32767).astype(np.int16).tobytes())
        seconds = len(pcm) / self.rate
        return {"ok": True, "chunks": [c for c, _ in chunks], "seconds": round(seconds, 1),
                "took": round(time.monotonic() - start, 2)}


def serve(prompt):
    speaker = Speaker(prompt)
    print(json.dumps({"ready": True}), flush=True)
    for line in sys.stdin:
        try:
            request = json.loads(line)
            reply = speaker.speak(request["text"], request["path"])
        except Exception as e:  # keep serving; the daemon logs it
            reply = {"ok": False, "error": f"{type(e).__name__}: {e}"}
        print(json.dumps(reply, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    if sys.argv[1:2] == ["serve"]:
        serve(sys.argv[2])
    elif sys.argv[1:2] == ["say"]:
        print(json.dumps(Speaker(sys.argv[2]).speak(sys.argv[3], sys.argv[4]), ensure_ascii=False))
    else:
        sys.exit(__doc__)
