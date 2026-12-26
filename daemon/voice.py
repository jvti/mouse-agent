#!/usr/bin/env python3
"""Speech for Mouse Agent: speech to text (faster-whisper) and text to speech (Piper).

Persian is read through Homo-GE2PE (mehdi-hf/Homo-GE2PE-Persian-HF, MIT, 8M parameters),
which finds the short vowels and the ezafe that Persian doesn't write; espeak-ng, Piper's
own phonemizer, guesses them and often wrong. Its phonemes go to Piper directly, so a
sentence is still made in one piece. Without torch and transformers, espeak reads it.

Runs in its own venv: these packages need an older Python than the system's. The
daemon starts it as a child process and talks JSON lines over stdin/stdout; the
models stay loaded between requests. Everything runs locally.

    voice.py serve <models dir>      the daemon's worker
    voice.py download <models dir> [part ...]   fetch the models (the settings' download buttons)
    voice.py samples <models dir>    record a sample of each Persian voice
"""

import json
import os
import re
import shutil
import sys
import tempfile
import time
import wave
from pathlib import Path

WHISPER = os.environ.get("MOUSE_AGENT_WHISPER", "large-v3-turbo")
# Piper voices from huggingface.co/rhasspy/piper-voices: name -> path in that repo.
VOICES = {
    "fa": "fa/fa_IR/gyro/medium/fa_IR-gyro-medium",
    "en": "en/en_US/lessac/medium/en_US-lessac-medium",
}
PIPER_REPO = "rhasspy/piper-voices"
# More voices to choose from in the settings: file name -> (repo, path in it).
MORE_VOICES = {
    "fa_IR-mana-medium": ("MahtaFetrat/Mana-Persian-Piper", "fa_IR-mana-medium"),
    **{f"fa_IR-{v}-medium": (PIPER_REPO, f"fa/fa_IR/{v}/medium/fa_IR-{v}-medium")
       for v in ("amir", "ganji", "reza_ibrahim")},
    "en_US-ryan-medium": (PIPER_REPO, "en/en_US/ryan/medium/en_US-ryan-medium"),
}
# Which voice reads each language: MOUSE_AGENT_PIPER_VOICE for Persian, MOUSE_AGENT_PIPER_VOICE_EN for English.
VOICE_SETTINGS = {"fa": "MOUSE_AGENT_PIPER_VOICE", "en": "MOUSE_AGENT_PIPER_VOICE_EN"}
# How fast replies are read; 1 is the voice's own pace.
try:
    SPEED = min(2.0, max(0.5, float(os.environ.get("MOUSE_AGENT_SPEED") or 1)))
except ValueError:
    SPEED = 1.0
SAMPLE = "سلام، من اینجام. تنظیمات رو عوض کردم، هوای امروز هم خیلی خوبه. کار دیگه‌ای می‌خوای؟"
SAMPLE_EN = "Hi, I'm here. I changed the settings, and the weather is lovely today. Anything else?"
NAME = " ".join(os.environ.get("MOUSE_AGENT_NAME", "").split()) or "دستیار"
PERSIAN = re.compile(r"[؀-ۿ]")
LATIN = re.compile(r"[A-Za-z]")
# Emoji, arrows and the like are read out as noise.
SYMBOLS = re.compile(r"[←-⯿\U0001F000-\U0001FFFF️`*_#>|]")


RATE = 16000  # what Whisper reads
G2P_REPO = "mehdi-hf/Homo-GE2PE-Persian-HF"
# Its normalizer: Arabic letters to Persian ones, digits to words.
NORMALIZER = ("mehdi-hf/pocket-tts-farsi-v2", "normalize_fa.py")
# GE2PE's letters as espeak's, which the Piper voices were trained on.
G2P_SYMBOLS = {"/": "a", "a": "ɑ", "$": "ʃ", "c": "tʃ", "@": "ʔ", ";": "ʒ", "j": "dʒ",
               "y": "j", "g": "ɡ", "q": "q1", "u": "uː"}
G2P_VOWELS = set("aeiouɑ")
# Words Mouse Agent says often that GE2PE gets wrong, in its own letters ("/" a, "a" â, "$" sh).
SAY_AS = {
    "می‌کنم": "mikon/m", "می‌کنی": "mikoni", "می‌کنیم": "mikonim", "نمی‌کنم": "nemikon/m",
    "نمی‌کنی": "nemikoni", "می‌دونم": "midun/m", "می‌دونی": "miduni", "نمی‌دونم": "nemidun/m",
    "نمی‌دونی": "nemiduni", "می‌خوام": "mixam", "می‌خوای": "mixay", "می‌خواد": "mixad",
    "نمی‌خوام": "nemixam", "نمی‌خوای": "nemixay", "نمی‌خواد": "nemixad",
    "اسمش": "@esme$", "سرعتش": "sor@/te$", "ببندمش": "beb/nd/me$", "هدفت": "h/d/fet", "منه": "m/ne",
    "تنظیمات": "t/nzimat", "باتری": "batri", "فایرفاکس": "fayerfaks", "مرورگر": "morurg/r",
    "لینوکس": "linuks", "دسکتاپ": "desktap", "کروم": "krom", "پره": "pore", "لپتاپ": "l/ptap",
}
# GE2PE drops punctuation, so text goes to it a clause at a time and the mark is put back.
CLAUSE = re.compile(r"([^.!?؟،,;؛:\n]+)([.!?؟،,;؛:\n]*)")
MARKS = {"؟": "?", "?": "?", "!": "!", ".": ".", "\n": "."}
SENTENCE_GAP = 0.2
# GE2PE leaves Latin words out. These are written in Persian for it; espeak reads the rest.
LATIN_WORDS = {
    "firefox": "فایرفاکس", "chrome": "کروم", "google": "گوگل", "linux": "لینوکس", "windows": "ویندوز",
    "wi-fi": "وای‌فای", "wifi": "وای‌فای", "bluetooth": "بلوتوث", "terminal": "ترمینال", "python": "پایتون",
    "telegram": "تلگرام", "gb": "گیگابایت", "mb": "مگابایت", "kb": "کیلوبایت", "tb": "ترابایت",
}
STAND_IN, STAND_IN_SAID = "کامران", "kamran"  # and as GE2PE says it
LATIN_RUN = re.compile(r"([A-Za-z][A-Za-z0-9'_\-]*(?:\s+[A-Za-z][A-Za-z0-9'_\-]*)*)")


def spell_out(text):
    """Writes what GE2PE would drop or break at as Persian words: 7:41, 2.5, 80%, Firefox."""
    text = re.sub(r"(?<!\d)(\d{1,2}):(\d\d)(?![\d:])",
                  lambda m: m[1] if int(m[2]) == 0 else f"{m[1]} و {int(m[2])} دقیقه‌ی", text)
    text = re.sub(r"دقیقه‌ی(?!\s+(?:صبح|ظهر|بعد|عصر|شب))", "دقیقه", text)
    text = re.sub(r"(\d)[.٫](\d)", r"\1 ممیز \2", text)
    text = re.sub(r"\s*[%٪]", " درصد", text)
    text = re.sub(r"(\d)([A-Za-z])", r"\1 \2", text).replace("لپ‌تاپ", "لپتاپ")
    return re.sub(r"[A-Za-z][A-Za-z\-]*", lambda m: LATIN_WORDS.get(m[0].lower(), m[0]), text)
# Mouse Agent's language: speech is heard as it and replies are read in its voice. "auto" (or empty): both are
# guessed, per message and per sentence (Persian or English). The same as settings.LANGUAGE; this file
# also runs on its own, in another venv.
LANGUAGE = os.environ.get("MOUSE_AGENT_LANGUAGE", "fa").strip().lower()
LANGUAGE = "" if LANGUAGE in ("", "auto") else LANGUAGE if LANGUAGE in ("fa", "en") else "fa"
# Primes Whisper with Persian script and punctuation, so it doesn't drift into Arabic or Latin.
PROMPTS = {"fa": f"سلام {NAME}. صدای سیستم رو کم کن، فایرفاکس رو باز کن.",
           "en": f"Hi {'Mouse Agent' if NAME == 'دستیار' else NAME}. Turn the volume down, open Firefox."}


def read_wav(path):
    """A 16-bit WAV file as 16 kHz mono float32 samples. Read here rather than by
    faster-whisper, whose PyAV decoding breaks with newer PyAV versions."""
    import numpy as np

    with wave.open(path) as w:
        if w.getsampwidth() != 2:
            raise ValueError("expected 16-bit audio")
        rate, channels = w.getframerate(), w.getnchannels()
        samples = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16)
    audio = samples.reshape(-1, channels).mean(axis=1).astype(np.float32) / 32768
    if rate != RATE and len(audio):  # pw-record already gives 16 kHz; this is for other files
        audio = np.interp(np.arange(0, len(audio), rate / RATE), np.arange(len(audio)), audio)
    return audio.astype(np.float32)


def whisper_dir(root):
    return root / "whisper" / WHISPER


def download(root, parts=()):
    """Fetches the models: all of them, or only the parts named ("whisper", "g2p", or a voice's
    file name such as fa_IR-gyro-medium). The settings' download buttons fetch one at a time."""
    from huggingface_hub import hf_hub_download

    every = not parts
    if every or "g2p" in parts:
        try:  # the Persian phonemizer, cached by Hugging Face
            from transformers import AutoTokenizer, T5ForConditionalGeneration
            print(f"g2p {G2P_REPO}", flush=True)
            AutoTokenizer.from_pretrained(G2P_REPO)
            T5ForConditionalGeneration.from_pretrained(G2P_REPO)
            hf_hub_download(*NORMALIZER)
        except ImportError:
            if not every:
                raise
    target = whisper_dir(root)
    if (every or "whisper" in parts) and not (target / "model.bin").exists():
        from faster_whisper.utils import download_model
        print(f"whisper {WHISPER} → {target}", flush=True)
        download_model(WHISPER, output_dir=str(target))
    # Through a temporary folder: Hugging Face's file locks hang on NTFS, where deps/ may be.
    with tempfile.TemporaryDirectory() as tmp:
        for name, (repo, path) in piper_voices().items():
            if not every and name not in parts:
                continue
            for suffix in (".onnx", ".onnx.json"):
                if not (root / "piper" / (name + suffix)).exists():
                    print(f"piper {name + suffix}", flush=True)
                    file = hf_hub_download(repo, path + suffix, local_dir=tmp)
                    (root / "piper").mkdir(parents=True, exist_ok=True)
                    shutil.move(file, root / "piper" / (name + suffix))
    if every or any(p in piper_voices() for p in parts):
        samples(root)


def piper_voices():
    """Every Piper voice there is to download: file name -> (repo, path in it)."""
    return {Path(p).name: (PIPER_REPO, p) for p in VOICES.values()} | MORE_VOICES


def samples(root):
    """A recording of each voice next to it, for the settings to play at once."""
    worker = Worker(root)
    for model in sorted((root / "piper").glob("*.onnx")):
        sample = model.with_suffix(".sample.wav")
        if not sample.exists() and model.stem.startswith(("fa_", "en_")):
            print(f"sample {model.stem}", flush=True)
            worker.speak(SAMPLE_EN if model.stem.startswith("en_") else SAMPLE, str(sample), model.stem)


class PersianPhonemes:
    def __init__(self):
        import torch
        from huggingface_hub import hf_hub_download
        from transformers import AutoTokenizer, T5ForConditionalGeneration

        torch.set_num_threads(max(2, min(4, torch.get_num_threads())))
        sys.path.insert(0, str(Path(hf_hub_download(*NORMALIZER)).parent))
        from normalize_fa import normalize_for_model
        self.torch = torch
        self.normalize = normalize_for_model
        self.tokenizer = AutoTokenizer.from_pretrained(G2P_REPO)
        self.model = T5ForConditionalGeneration.from_pretrained(G2P_REPO).eval()

    def _g2p(self, texts):
        enc = self.tokenizer([self.normalize(t) for t in texts], padding=True,
                             add_special_tokens=False, return_tensors="pt")
        with self.torch.inference_mode():
            out = self.model.generate(enc["input_ids"], attention_mask=enc["attention_mask"],
                                      num_beams=5, max_length=512)
        return [s.strip() for s in self.tokenizer.batch_decode(out, skip_special_tokens=True)]

    @staticmethod
    def _corrected(clause, phonemes):
        """The clause's phoneme words, with SAY_AS in place of those it lists; an ezafe
        GE2PE heard in the sentence is kept."""
        said, written = phonemes.split(), clause.split()
        if len(said) > len(written):  # it stammered: the same word again and again
            said = [w for n, w in enumerate(said) if n == 0 or w != said[n - 1]]
        if len(said) != len(written):
            return said
        for i, word in enumerate(written):
            fixed = SAY_AS.get(word)
            if fixed:
                # Its "1" isn't always there: "tanzimate sistem" ends in a plain e.
                heard = said[i].endswith("1") or (said[i].endswith("e") and fixed[-1] != "e")
                ezafe = ("ye1" if fixed[-1] in "aiu" else "e1") if heard else ""
                said[i] = fixed + ezafe
        return said

    @staticmethod
    def _word(word):
        """One GE2PE word ("1" marks an ezafe) as espeak symbols, stressed on its last
        syllable, or the one before an ezafe."""
        ezafe, word = word.endswith("1"), word.rstrip("1").replace("kh", "x")
        out = [G2P_SYMBOLS.get(ch, ch) for ch in word]
        if len(out) > 1 and out[0] == "ʔ":  # espeak leaves a word's first glottal stop out
            out = out[1:]
        if out and out[-1] == "e":
            out[-1] = "eː"
        vowels = [i for i, p in enumerate(out) if p[0] in G2P_VOWELS]
        if vowels:
            out.insert(vowels[-2] if ezafe and len(vowels) > 1 else vowels[-1], "ˈ")
        return out

    def sentences(self, text, espeak=None):
        """The text's sentences, each a list of single phoneme symbols for Piper. espeak,
        text -> its phonemes, reads the Latin words."""
        clauses = [(c.strip(), mark) for c, mark in CLAUSE.findall(spell_out(text)) if re.search(r"\w", c)]
        # GE2PE needs the whole clause (a lone word or two make it stammer), so a name stands
        # in for each Latin run and espeak's reading takes its place afterwards.
        latin = [LATIN_RUN.findall(clause) for clause, _ in clauses]
        written = [" ".join(self.normalize(LATIN_RUN.sub(f" {STAND_IN} ", clause)).split()) for clause, _ in clauses]
        only_latin = [bool(runs) and set(w.split()) == {STAND_IN} for w, runs in zip(written, latin)]
        persian = [w for w, alone in zip(written, only_latin) if w and not alone]
        spoken = iter(self._g2p(persian) if persian else [])
        words = []
        for clause, runs, alone in zip(written, latin, only_latin):
            said = [STAND_IN_SAID] * len(runs) if alone else self._corrected(clause, next(spoken)) if clause else []
            readings = [[p for p in espeak(run) if p not in ".,?!"] if espeak else [] for run in runs]
            out = []
            for word in said:
                if readings and word.startswith(STAND_IN_SAID):
                    out.append(readings.pop(0))
                else:
                    out.append(self._word(word))
            words.append([w for w in out + readings if w])
        sentences, current = [], []
        for (_, mark), clause in zip(clauses, words):
            for word in clause:
                if current:
                    current.append(" ")
                current += word
            if not current:
                continue
            end = MARKS.get(mark[:1])
            current.append(end or ",")
            if end:
                sentences.append(current)
                current = []
        if current:
            current[-1] = "."
            sentences.append(current)
        return [[ch for p in s for ch in p] for s in sentences]


class Worker:
    def __init__(self, root):
        self.root = root
        self.whisper = None
        self.device = None
        self.voices = {}
        self.persian = None  # PersianPhonemes, False when it can't load

    def load(self, cpu=False):
        if self.whisper is None:
            from faster_whisper import WhisperModel
            import ctranslate2
            path = str(whisper_dir(self.root))
            # The GPU takes under a second where the CPU takes 5-15. It needs cuDNN from
            # deps/voice/cuda and cuBLAS from Ollama, which the daemon puts on LD_LIBRARY_PATH;
            # without them, or with no room left next to Ollama's model, the CPU does it.
            if not cpu and ctranslate2.get_cuda_device_count() > 0:
                try:
                    self.whisper = WhisperModel(path, device="cuda", compute_type="int8_float16")
                    self.device = "cuda"
                except Exception as e:
                    print(f"whisper on the GPU failed, using the CPU: {e}", file=sys.stderr, flush=True)
            if self.whisper is None:
                self.whisper = WhisperModel(path, device="cpu", compute_type="int8",
                                            cpu_threads=min(8, os.cpu_count() or 4))
                self.device = "cpu"
        return {"ok": True, "device": self.device}

    def transcribe(self, path):
        self.load()
        audio = read_wav(path)
        seconds = len(audio) / RATE
        if seconds < 0.3:
            return {"text": ""}
        start = time.monotonic()
        try:
            text, language = self._transcribe(audio)
        except Exception as e:  # typically out of GPU memory once Ollama has loaded a model
            if self.device != "cuda":
                raise
            print(f"whisper on the GPU failed, using the CPU: {e}", file=sys.stderr, flush=True)
            self.whisper = None
            self.load(cpu=True)
            text, language = self._transcribe(audio)
        return {"text": text, "language": language, "seconds": round(seconds, 1),
                "took": round(time.monotonic() - start, 2), "device": self.device}

    def _transcribe(self, audio, language=LANGUAGE):
        # A fixed language: never mistaken for another one, and a little faster.
        segments, info = self.whisper.transcribe(audio, beam_size=1, vad_filter=True,
                                                 condition_on_previous_text=False,
                                                 language=language or None,
                                                 initial_prompt=PROMPTS.get(language))
        if not language and info.language not in PROMPTS:
            # "auto" hears only Persian or English: Persian is often taken for Arabic or Urdu.
            odds = dict(info.all_language_probs or [])
            return self._transcribe(audio, "en" if odds.get("en", 0) > odds.get("fa", 0) + odds.get("ar", 0) +
                                    odds.get("ur", 0) else "fa")
        return " ".join(s.text.strip() for s in segments).strip(), info.language

    def speak(self, text, path, who=None):
        """who: a voice in deps/voice/piper by name, for speech that always sounds the same (a Telegram voice
        message, a sample), whatever the settings say."""
        text = " ".join(SYMBOLS.sub(" ", text).split())
        if not text:
            return {"ok": False}
        if who and (self.root / "piper" / f"{who}.onnx").exists():
            lang, name = ("en" if who.startswith("en_") else "fa"), who
        else:
            lang = LANGUAGE if LANGUAGE in VOICES else \
                "fa" if len(PERSIAN.findall(text)) >= len(LATIN.findall(text)) else "en"
            # MOUSE_AGENT_PIPER_VOICE(_EN) picks another voice in deps/voice/piper, e.g. fa_IR-ganji-medium.
            name = os.environ.get(VOICE_SETTINGS[lang], "").strip()
            if not name.startswith(f"{lang}_") or not (self.root / "piper" / f"{name}.onnx").exists():
                name = Path(VOICES[lang]).name
        voice = self.voices.get(name)
        if voice is None:
            from piper import PiperVoice
            voice = self.voices[name] = PiperVoice.load(str(self.root / "piper" / f"{name}.onnx"))
        from piper import SynthesisConfig
        pace = SynthesisConfig(length_scale=voice.config.length_scale / SPEED)
        if lang == "fa" and self.persian is None:
            try:
                self.persian = PersianPhonemes()
            except Exception as e:
                print(f"Persian phonemes unavailable, espeak reads instead: {e}", file=sys.stderr, flush=True)
                self.persian = False
        if lang == "fa" and self.persian:
            import numpy as np
            rate = voice.config.sample_rate
            parts = []
            for phonemes in self.persian.sentences(
                    text, lambda t: [p for sentence in voice.phonemize(t) for p in sentence]):
                audio = np.asarray(voice.phoneme_ids_to_audio(voice.phonemes_to_ids(phonemes), pace))
                if audio.dtype != np.int16:
                    audio = (np.clip(audio, -1, 1) * 32767).astype(np.int16)
                parts += [audio, np.zeros(int(rate * SENTENCE_GAP), dtype=np.int16)]
            if not parts:
                return {"ok": False}
            with wave.open(path, "wb") as w:
                w.setnchannels(1)
                w.setsampwidth(2)
                w.setframerate(rate)
                w.writeframes(np.concatenate(parts[:-1]).tobytes())
            return {"ok": True, "language": lang, "phonemes": "ge2pe"}
        with wave.open(path, "wb") as w:
            voice.synthesize_wav(text, w, pace)
        return {"ok": True, "language": lang}

    def load_voice(self):
        """Loads what speak needs, by saying a word to nobody; it takes about 5 s the first time."""
        if not self.voices:
            with tempfile.TemporaryDirectory() as folder:
                self.speak("سلام", str(Path(folder) / "warm.wav"))
        return {"ok": True}

    def handle(self, request):
        op = request.get("op")
        if op == "load":
            return self.load()
        if op == "load_voice":
            return self.load_voice()
        if op == "transcribe":
            return self.transcribe(request["path"])
        if op == "speak":
            return self.speak(request["text"], request["path"], request.get("voice"))
        raise ValueError(f"unknown op {op!r}")


def serve(root):
    # The models are already here; asking Hugging Face about them only waits on the network.
    os.environ["HF_HUB_OFFLINE"] = "1"
    worker = Worker(root)
    for line in sys.stdin:
        try:
            reply = worker.handle(json.loads(line))
        except Exception as e:  # reported to the daemon, which shows it
            reply = {"error": f"{type(e).__name__}: {e}"}
        sys.stdout.write(json.dumps(reply, ensure_ascii=False) + "\n")
        sys.stdout.flush()


if __name__ == "__main__":
    if len(sys.argv) < 3 or sys.argv[1] not in ("serve", "download", "samples") \
            or len(sys.argv) > 3 and sys.argv[1] != "download":
        sys.exit(__doc__)
    if sys.argv[1] == "download":
        download(Path(sys.argv[2]), sys.argv[3:])
    else:
        {"serve": serve, "samples": samples}[sys.argv[1]](Path(sys.argv[2]))
