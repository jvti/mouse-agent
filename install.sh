#!/usr/bin/env bash
# Installs the GNOME extension, the Python daemon (in a venv) and its user service.
set -euo pipefail
cd "$(dirname "$0")"

UUID=mouse-agent@local
EXT_DIR="$HOME/.local/share/gnome-shell/extensions/$UUID"
APP_DIR="$HOME/.local/share/mouse-agent"
CONF_DIR="$HOME/.config/mouse-agent"

echo "→ extension"
mkdir -p "$EXT_DIR"
rm -rf "$EXT_DIR/plugins" # looks that are gone
cp -r "extension/$UUID/." "$EXT_DIR/"
# The English of what Mouse Agent shows (i18n.js and the service's i18n.py read it).
mkdir -p "$EXT_DIR/i18n" && cp i18n/en.json "$EXT_DIR/i18n/"
rm -f "$EXT_DIR/schemas/gschemas.compiled" # never keep a stale copy
glib-compile-schemas --strict "$EXT_DIR/schemas"

echo "→ daemon"
mkdir -p "$APP_DIR"
# Recreate the venv when the system Python changed (e.g. after a Fedora upgrade):
# its packages live under lib/pythonX.Y and are invisible to a new X.Y.
SYS_PY=$(python3 -c 'import sys; print("%d.%d" % sys.version_info[:2])')
if [ -f "$APP_DIR/venv/pyvenv.cfg" ] && ! grep -q "^version = $SYS_PY\." "$APP_DIR/venv/pyvenv.cfg"; then
    echo "  Python changed to $SYS_PY, rebuilding venv"
    rm -rf "$APP_DIR/venv"
fi
[ -x "$APP_DIR/venv/bin/python" ] || python3 -m venv --system-site-packages "$APP_DIR/venv"
"$APP_DIR/venv/bin/pip" install -q -U claude-agent-sdk httpx pillow edge-tts telethon
cp daemon/*.py "$APP_DIR/"
mkdir -p "$APP_DIR/i18n" && cp i18n/en.json "$APP_DIR/i18n/"
# The self-upgrade improves the code here, and needs bwrap to try it safely.
printf '%s\n' "$PWD" > "$APP_DIR/project-path"
command -v bwrap >/dev/null || echo "  for the self-upgrade: sudo dnf install bubblewrap"
# One file per tool. Your own plugins go in ~/.config/mouse-agent/plugins and survive reinstalls.
rm -rf "$APP_DIR/plugins" "$APP_DIR/actions"
cp -r daemon/plugins "$APP_DIR/plugins"
mkdir -p "$CONF_DIR/plugins"
# Modules from before the plugins.
rm -f "$APP_DIR"/{tool_specs,system_tools,screen_tools,telegram}.py

[ -e /usr/share/tesseract/tessdata/fas.traineddata ] \
    || echo "  for reading Persian on the screen: sudo dnf install tesseract-langpack-fas"

echo "→ voice (local speech to text and text to speech; the online ones are chosen in the settings)"
cp daemon/voice.py daemon/online_voice.py "$APP_DIR/"
# Its packages have no builds for the newest Python yet, so it gets its own venv through uv.
if command -v uv >/dev/null; then
    [ -x "$APP_DIR/voice-venv/bin/python" ] || uv venv -q --python 3.13 "$APP_DIR/voice-venv"
    VIRTUAL_ENV="$APP_DIR/voice-venv" uv pip install -q -U faster-whisper piper-tts
    # Persian phonemes (Homo-GE2PE) for Piper; torch for the CPU only, the GPU stays Ollama's.
    # On its own line: with PyPI as an extra index, uv prefers PyPI's torch and its GBs of CUDA.
    VIRTUAL_ENV="$APP_DIR/voice-venv" uv pip install -q -U --index-url https://download.pytorch.org/whl/cpu torch \
        && VIRTUAL_ENV="$APP_DIR/voice-venv" uv pip install -q -U transformers sentencepiece typer \
        || echo "  the Persian phonemizer didn't install; espeak will read Persian instead"
    # The models (about 1.7 GB) go next to Ollama's, in deps/.
    mkdir -p deps/voice
    "$APP_DIR/voice-venv/bin/python" daemon/voice.py download "$PWD/deps/voice" \
        || echo "  the model download failed; run install.sh again"
    # With an NVIDIA card, speech is recognized on the GPU (under a second instead of 5-15).
    # cuBLAS comes from Ollama's copy; cuDNN (about 1.1 GB) goes in deps/voice/cuda.
    if command -v nvidia-smi >/dev/null && [ ! -e deps/voice/cuda/libcudnn.so.9 ]; then
        tmp=$(mktemp -d)
        uv pip install -q --no-deps --python "$APP_DIR/voice-venv/bin/python" --target "$tmp" \
            "nvidia-cudnn-cu12>=9,<10" \
            && mkdir -p deps/voice/cuda && cp "$tmp"/nvidia/cudnn/lib/*.so.9 deps/voice/cuda/ \
            || echo "  cuDNN download failed; speech will use the CPU"
        rm -rf "$tmp"
    fi
    ln -sfn "$PWD/deps/voice" "$APP_DIR/voice-models"
else
    echo "  skipped: needs uv (https://docs.astral.sh/uv/)"
fi

mkdir -p "$CONF_DIR"
if [ ! -f "$CONF_DIR/env" ]; then
    install -m 600 env.example "$CONF_DIR/env"
    echo "  created $CONF_DIR/env (optional settings)"
fi
if [ ! -f "$CONF_DIR/models.json" ]; then
    install -m 600 models.example.json "$CONF_DIR/models.json"
    echo "  created $CONF_DIR/models.json (other models)"
fi

echo "→ terminal hook (Mouse Agent hears when a long terminal command ends)"
cp shell/mouse-agent-terminal.bash "$APP_DIR/"
HOOK_LINE='[ -f ~/.local/share/mouse-agent/mouse-agent-terminal.bash ] && . ~/.local/share/mouse-agent/mouse-agent-terminal.bash  # Mouse Agent'
grep -qF "mouse-agent-terminal.bash" "$HOME/.bashrc" 2>/dev/null || printf '\n%s\n' "$HOOK_LINE" >> "$HOME/.bashrc"

echo "→ service"
mkdir -p "$HOME/.config/systemd/user"
cp mouse-agent.service "$HOME/.config/systemd/user/"
systemctl --user daemon-reload
systemctl --user enable mouse-agent.service
systemctl --user restart mouse-agent.service

if [ -x deps/ollama/bin/ollama ]; then
    echo "→ ollama service (local models)"
    sed "s|@DEPS@|$PWD/deps|g" mouse-agent-ollama.service > "$HOME/.config/systemd/user/mouse-agent-ollama.service"
    systemctl --user daemon-reload
    systemctl --user enable mouse-agent-ollama.service
    systemctl --user restart mouse-agent-ollama.service
    # gemma4:e4b with every layer on the GPU (a 4 GB card fits it once Whisper is off it);
    # Ollama moves the vision and audio projector to the CPU by itself.
    sleep 3
    OLLAMA_HOST=127.0.0.1:11434 deps/ollama/bin/ollama create mouse-agent-e4b -f deps/Modelfile.mouse-agent-e4b >/dev/null 2>&1 \
        || echo "  could not create mouse-agent-e4b; use gemma4:e4b in models.json"
fi

echo "→ off switch (Ctrl+Super+Q)"
install -m 755 shell/mouse-agent-power "$APP_DIR/mouse-agent-power"
bash shell/mouse-agent-shortcut.sh add "$APP_DIR/mouse-agent-power" || echo "  could not add the shortcut"

gnome-extensions enable "$UUID" 2>/dev/null || true
echo
echo "Done. Uses your Claude Code login (run 'claude' once and /login if you have not)."
echo "On Wayland, log out and back in once so GNOME Shell loads the new extension,"
echo "then: gnome-extensions enable $UUID"
echo "Shortcut: Ctrl+Super+A (change with:"
echo "  gsettings --schemadir $EXT_DIR/schemas set org.gnome.shell.extensions.mouse-agent toggle-session \"['<Super><Alt>a']\")"
echo "Mouse Agent fully off / on (frees the GPU memory): Ctrl+Super+Q (change it in Settings → Keyboard)"
