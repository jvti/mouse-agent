"""The clipboard, through the extension. The command-line tools are for an extension from before it
had one (until the next login)."""

import os
import subprocess

from gi.repository import GLib


def read(shell):
    try:
        return shell.call("GetClipboard", reply="(s)")[0]
    except GLib.Error as e:
        if "UnknownMethod" not in e.message:
            raise
    return _by_command(None)


def write(shell, text):
    try:
        shell.call("SetClipboard", "(s)", (text,))
        return
    except GLib.Error as e:
        if "UnknownMethod" not in e.message:
            raise
    _by_command(text)


def _by_command(text):
    if os.environ.get("WAYLAND_DISPLAY"):
        commands = [["wl-paste", "-n"]] if text is None else [["wl-copy"]]
    else:
        commands = ([["xclip", "-selection", "clipboard", "-o"], ["xsel", "-bo"]] if text is None
                    else [["xclip", "-selection", "clipboard"], ["xsel", "-bi"]])
    for command in commands:
        try:
            done = subprocess.run(command, input=None if text is None else text.encode(),
                                  capture_output=True, timeout=5)
        except FileNotFoundError:
            continue
        return done.stdout.decode(errors="replace") if text is None else None
    raise OSError("no clipboard tool is installed (wl-clipboard, xclip or xsel)")
