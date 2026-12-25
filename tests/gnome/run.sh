#!/usr/bin/env bash
# The real service and the real extension together, in a GNOME of their own without a screen, with
# a stand-in for the model (fake_model.py). Touches nothing of yours.
# Usage: tests/gnome/run.sh [cases|looks|settings]   (the steps are in that .js; screenshots and logs stay in the folder it prints)
# TEST_LANGUAGE=en (or auto) runs it with Mouse Agent talking that language, and so in English.
HERE=$(cd "$(dirname "$0")" && pwd); export PROJ=$(cd "$HERE/../.." && pwd) HERE
export VENV=$HOME/.local/share/mouse-agent/venv D=$(mktemp -d /tmp/mouse-agent-gnome-XXXX) PYTHONDONTWRITEBYTECODE=1
R=$(mktemp -d "/run/user/$UID/yvXXXX"); E=$D/data/gnome-shell/extensions
mkdir -p "$E" "$D"/{cfg/mouse-agent,cfg/glib-2.0/settings,cache,state,home}
cp -r "$PROJ/extension/mouse-agent@local" "$HERE/agent-test@local" "$E/"
mkdir -p "$E/mouse-agent@local/i18n" && cp "$PROJ/i18n/en.json" "$E/mouse-agent@local/i18n/"
[ -n "${TEST_LANGUAGE:-}" ] && echo "MOUSE_AGENT_LANGUAGE=$TEST_LANGUAGE" > "$D/cfg/mouse-agent/env"
glib-compile-schemas "$E/mouse-agent@local/schemas"; cp "$HERE/${1:-cases}.js" "$D/steps.js"; cp "$HERE/window.js" "$D/"
echo '{"gemini": {"base_url": "http://127.0.0.2:18099/v1", "model": "fake", "talk_extra": {}}}' > "$D/cfg/mouse-agent/models.json"
printf "[org/gnome/shell]\nenabled-extensions=['mouse-agent@local', 'agent-test@local', 'window-list@gnome-shell-extensions.gcampax.github.com']\nwelcome-dialog-last-shown-version='99'\n" > "$D/cfg/glib-2.0/settings/keyfile"
cat > "$D/inner.sh" <<'I'
python3 "$HERE/fake_model.py" & F=$!
gnome-shell --headless --wayland --no-x11 --virtual-monitor 1280x800 >"$D/log" 2>&1 & P=$!
sleep 3
env HOME="$D/home" MOUSE_AGENT_LANGUAGE="${TEST_LANGUAGE:-fa}" MOUSE_AGENT_MODEL=gemini MOUSE_AGENT_SPEAK=never MOUSE_AGENT_GREET=0 \
    MOUSE_AGENT_UPGRADE_DAYS=0 "$VENV/bin/python" "$PROJ/daemon/mouse_agent.py" >"$D/daemon.log" 2>&1 & S=$!
for _ in {1..420}; do grep -q 'TEST END' "$D/log" && break; sleep .5; done
kill $S $F $P
I
env -u WAYLAND_DISPLAY -u DISPLAY XDG_RUNTIME_DIR="$R" XDG_CONFIG_HOME="$D/cfg" XDG_DATA_HOME="$D/data" XDG_CACHE_HOME="$D/cache" XDG_STATE_HOME="$D/state" GTK_A11Y=none \
    GSETTINGS_BACKEND=keyfile OUT="$D" timeout 225 dbus-run-session -- bash "$D/inner.sh" >/dev/null 2>&1
fusermount3 -u "$R/doc" 2>/dev/null; rm -rf "$R"
grep -E "TEST|JS ERROR|TypeError" "$D/log" | sed 's/.*TEST/TEST/'; echo "$D"
