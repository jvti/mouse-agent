#!/usr/bin/env python3
"""The local models, which are downloaded only when asked: the settings' download buttons.

    downloads.py list [ollama model ...]   what there is, as JSON: [{id, size, installed, ready}]
    downloads.py get <id>                  download it; prints "PROGRESS <0..1>" lines on the way
    downloads.py remove <id>               delete it again

Ids: "whisper" (hearing), "g2p" (Persian pronunciation), "piper:<voice>" (a voice) and
"ollama:<model>" (a chat model, through the Ollama server). Run by the settings window with the
service's venv; the voice models are fetched by voice.py in the voice venv.
"""

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).parent))
import voice  # noqa: E402  (only its names; its packages live in the voice venv)

APP_DIR = Path(__file__).resolve().parent  # installed in ~/.local/share/mouse-agent
VOICE_PYTHON = APP_DIR / "voice-venv/bin/python"
MODELS = APP_DIR / "voice-models"  # a link to the project's deps/voice
OLLAMA = "http://127.0.0.1:11434"
HF_HUB = Path(os.environ.get("HF_HOME", Path.home() / ".cache/huggingface")) / "hub"
# Download sizes in MB, to show before downloading.
SIZES = {"whisper": 1600, "cudnn": 1100, "g2p": 40, "piper": 63,
         "gemma4:e4b": 6600, "gemma4:e2b": 4600}


def hf_dir(repo):
    return HF_HUB / ("models--" + repo.replace("/", "--"))


def project():
    try:
        return Path((APP_DIR / "project-path").read_text().strip())
    except OSError:
        return None


def gpu():
    return shutil.which("nvidia-smi") is not None


def voice_items():
    root = MODELS
    whisper = voice.whisper_dir(root) / "model.bin"
    items = [
        {"id": "whisper", "size": SIZES["whisper"] + (SIZES["cudnn"] if gpu() else 0), "installed": whisper.exists()},
        {"id": "g2p", "size": SIZES["g2p"], "installed": (hf_dir(voice.G2P_REPO) / "snapshots").is_dir()},
    ]
    for name in voice.piper_voices():
        items.append({"id": f"piper:{name}", "size": SIZES["piper"],
                      "installed": (root / "piper" / f"{name}.onnx").exists()})
    ready = VOICE_PYTHON.exists()
    return [dict(item, ready=ready) for item in items]


def ollama_names():
    """The models the Ollama server has, or None when it isn't running."""
    try:
        tags = httpx.get(f"{OLLAMA}/api/tags", timeout=3).json()
    except (httpx.HTTPError, ValueError):
        return None
    return {m["name"] for m in tags.get("models", [])} | {m["name"].removesuffix(":latest") for m in tags.get("models", [])}


def modelfile(name):
    """For a model this project makes from another one (deps/Modelfile.<name>): its base and parameters."""
    folder = project()
    path = folder / "deps" / f"Modelfile.{name}" if folder else None
    if not path or not path.exists():
        return None, {}
    base, params = None, {}
    for line in path.read_text().splitlines():
        if m := re.match(r"FROM\s+(\S+)", line):
            base = m[1]
        elif m := re.match(r"PARAMETER\s+(\S+)\s+(\S+)", line):
            params[m[1]] = int(m[2]) if m[2].isdigit() else m[2]
    return base, params


def ollama_items(models):
    names = ollama_names()
    items = []
    for model in models:
        base, _ = modelfile(model)
        size = SIZES.get(base or model) or SIZES.get(f"{model}:latest")
        items.append({"id": f"ollama:{model}", "size": size, "ready": names is not None,
                      "installed": names is not None and model in names})
    return items


def get_ollama(model):
    base, params = modelfile(model)
    with httpx.stream("POST", f"{OLLAMA}/api/pull", json={"model": base or model}, timeout=None) as reply:
        reply.raise_for_status()
        for line in reply.iter_lines():
            part = json.loads(line or "{}")
            if part.get("error"):
                raise RuntimeError(part["error"])
            if part.get("total"):
                print(f"PROGRESS {part.get('completed', 0) / part['total']:.3f}", flush=True)
    if base:  # the project's own model: the base with its parameters
        reply = httpx.post(f"{OLLAMA}/api/create", timeout=None,
                           json={"model": model, "from": base, "parameters": params, "stream": False})
        reply.raise_for_status()


def get_cudnn():
    """cuDNN for Whisper on an NVIDIA card (cuBLAS comes from Ollama's copy)."""
    target = MODELS / "cuda"
    uv = shutil.which("uv") or next((str(p) for p in (Path.home() / ".local/bin/uv", Path.home() / ".cargo/bin/uv")
                                     if p.exists()), None)
    if not gpu() or not uv or (target / "libcudnn.so.9").exists():
        return
    print("cudnn", flush=True)
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run([uv, "pip", "install", "-q", "--no-deps", "--python", str(VOICE_PYTHON),
                        "--target", tmp, "nvidia-cudnn-cu12>=9,<10"], check=True)
        target.mkdir(parents=True, exist_ok=True)
        for lib in Path(tmp, "nvidia/cudnn/lib").glob("*.so.9"):
            shutil.copy(lib, target)


def get(item):
    if item.startswith("ollama:"):
        return get_ollama(item.removeprefix("ollama:"))
    if not VOICE_PYTHON.exists():
        sys.exit("the voice venv is missing; install uv and run install.sh")
    MODELS.mkdir(parents=True, exist_ok=True)
    subprocess.run([str(VOICE_PYTHON), str(Path(__file__).parent / "voice.py"), "download", str(MODELS.resolve()),
                    item.removeprefix("piper:")], check=True, stdout=sys.stderr)
    if item == "whisper":
        get_cudnn()


def remove(item):
    if item.startswith("ollama:"):
        model = item.removeprefix("ollama:")
        base, _ = modelfile(model)  # the project's own model shares its files with its base: both go
        for name in [model, *([base] if base else [])]:
            reply = httpx.request("DELETE", f"{OLLAMA}/api/delete", json={"model": name}, timeout=30)
            if reply.status_code != 404:
                reply.raise_for_status()
    elif item == "whisper":
        shutil.rmtree(MODELS / "whisper", ignore_errors=True)
        shutil.rmtree(MODELS / "cuda", ignore_errors=True)
    elif item == "g2p":
        for repo in (voice.G2P_REPO, voice.NORMALIZER[0]):
            shutil.rmtree(hf_dir(repo), ignore_errors=True)
    elif item.startswith("piper:"):
        name = item.removeprefix("piper:")
        for suffix in (".onnx", ".onnx.json", ".sample.wav"):
            (MODELS / "piper" / (name + suffix)).unlink(missing_ok=True)
    else:
        sys.exit(f"unknown: {item}")


def main(argv):
    if len(argv) >= 1 and argv[0] == "list":
        print(json.dumps(voice_items() + ollama_items(argv[1:])))
    elif len(argv) == 2 and argv[0] in ("get", "remove"):
        try:
            (get if argv[0] == "get" else remove)(argv[1])
        except (httpx.HTTPError, RuntimeError, subprocess.CalledProcessError, OSError) as e:
            sys.exit(str(e) or type(e).__name__)
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
