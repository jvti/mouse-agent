#!/usr/bin/env bash
set -euo pipefail
UUID=mouse-agent@local
gnome-extensions disable "$UUID" 2>/dev/null || true
bash "$(dirname "$0")/shell/mouse-agent-shortcut.sh" remove 2>/dev/null || true
systemctl --user disable --now mouse-agent.service 2>/dev/null || true
systemctl --user disable --now mouse-agent-ollama.service 2>/dev/null || true
rm -f "$HOME/.config/systemd/user/mouse-agent.service" "$HOME/.config/systemd/user/mouse-agent-ollama.service"
systemctl --user daemon-reload
# The terminal hook's line in ~/.bashrc (the file itself goes with the app folder).
if grep -qF "mouse-agent-terminal.bash" "$HOME/.bashrc" 2>/dev/null; then
    grep -vF "mouse-agent-terminal.bash" "$HOME/.bashrc" > "$HOME/.bashrc.mouse-agent-tmp" && cat "$HOME/.bashrc.mouse-agent-tmp" > "$HOME/.bashrc"
    rm -f "$HOME/.bashrc.mouse-agent-tmp"
fi
rm -rf "$HOME/.local/share/gnome-shell/extensions/$UUID" "$HOME/.local/share/mouse-agent"
echo "Removed. Settings kept in ~/.config/mouse-agent (delete it to drop your API key)."
