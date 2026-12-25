# Mouse Agent: tells the mouse-agent daemon when a terminal command that ran a while ends,
# so it can say so if you weren't looking at the terminal. Only commands that ran
# MOUSE_AGENT_TERMINAL_MIN seconds (default 20) or more are written, to
# $XDG_RUNTIME_DIR/mouse-agent/terminal.log, which lives in memory and is gone at logout.
# Sourced from ~/.bashrc by install.sh; uninstall.sh removes that line.
[[ $- == *i* ]] || return 0
[[ -n $__mouse_agent_hooked ]] && return 0
__mouse_agent_hooked=1
__mouse_agent_log="${XDG_RUNTIME_DIR:-/tmp}/mouse-agent/terminal.log"
__mouse_agent_armed=
__mouse_agent_cmd=

# Runs before every simple command; only the first one after a prompt counts.
__mouse_agent_preexec() {
    [[ -n $__mouse_agent_armed ]] || return 0
    __mouse_agent_armed=
    __mouse_agent_cmd=$BASH_COMMAND
    __mouse_agent_start=$SECONDS
}

__mouse_agent_precmd() {
    local code=$?
    if [[ -n $__mouse_agent_cmd ]]; then
        local took=$((SECONDS - __mouse_agent_start)) line
        if ((took >= ${MOUSE_AGENT_TERMINAL_MIN:-20})); then
            line=$(HISTTIMEFORMAT= builtin history 1 2>/dev/null)
            line=${line#*[0-9] }
            line=${line## }
            [[ -n $line ]] || line=$__mouse_agent_cmd
            mkdir -p -m 700 "${__mouse_agent_log%/*}" 2>/dev/null
            printf '%s\t%s\t%s\t%s\n' "$EPOCHSECONDS" "$code" "$took" "${line//[$'\t\n']/ }" >>"$__mouse_agent_log"
        fi
        __mouse_agent_cmd=
    fi
    return $code  # keeps $? for the rest of PROMPT_COMMAND
}

# Last in PROMPT_COMMAND, so the prompt's own commands aren't taken for the user's.
__mouse_agent_arm() { __mouse_agent_armed=1; }

trap '__mouse_agent_preexec' DEBUG
if [[ $(declare -p PROMPT_COMMAND 2>/dev/null) == "declare -a"* ]]; then
    PROMPT_COMMAND=(__mouse_agent_precmd "${PROMPT_COMMAND[@]}" __mouse_agent_arm)
else
    PROMPT_COMMAND="__mouse_agent_precmd${PROMPT_COMMAND:+; $PROMPT_COMMAND}; __mouse_agent_arm"
fi
