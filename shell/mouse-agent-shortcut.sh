#!/usr/bin/env bash
# Adds or removes the GNOME custom shortcut that runs mouse-agent-power. The user's other shortcuts are kept.
# mouse-agent-shortcut.sh add <path to mouse-agent-power> | remove
set -euo pipefail
KEYS=org.gnome.settings-daemon.plugins.media-keys
ENTRY=/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/mouse-agent-power/

edit_list() {
    python3 - "$1" "$ENTRY" "$(gsettings get $KEYS custom-keybindings)" <<'PY'
import ast, sys
action, entry, current = sys.argv[1:]
entries = [e for e in ast.literal_eval(current.removeprefix("@as ")) if e != entry]
print(entries + [entry] if action == "add" else entries or "@as []")
PY
}

case "${1:-}" in
    add)
        gsettings set "$KEYS.custom-keybinding:$ENTRY" name "Mouse Agent: خاموش / روشن"
        gsettings set "$KEYS.custom-keybinding:$ENTRY" command "$2 toggle"
        # A key the user has picked in Settings stays.
        [ "$(gsettings get "$KEYS.custom-keybinding:$ENTRY" binding)" != "''" ] ||
            gsettings set "$KEYS.custom-keybinding:$ENTRY" binding '<Control><Super>q'
        list=$(edit_list add)
        gsettings set $KEYS custom-keybindings "$list" ;;
    remove)
        list=$(edit_list remove)
        gsettings set $KEYS custom-keybindings "$list"
        gsettings reset-recursively "$KEYS.custom-keybinding:$ENTRY" ;;
    *) echo "usage: mouse-agent-shortcut.sh add <mouse-agent-power> | remove" >&2; exit 2 ;;
esac
