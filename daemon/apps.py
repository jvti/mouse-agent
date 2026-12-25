"""Finding and starting installed apps by name or by kind, in any language."""

import subprocess
from pathlib import Path

from gi.repository import Gio, GLib

DEFAULT_FOR = ("x-scheme-handler/http", "x-scheme-handler/mailto", "text/plain", "inode/directory",
               "application/pdf", "image/png", "video/mp4", "audio/mpeg")

# Specific enough freedesktop categories that two apps sharing one do the same job.
KINDS = {"WebBrowser", "Email", "TextEditor", "FileManager", "TerminalEmulator"}
APP_KEYS = {"Name": 3, "X-GNOME-FullName": 3, "GenericName": 2, "Keywords": 1}  # how much a name of this sort counts
LAUNCH_WAIT = 3  # seconds for a launch to fail at once; a slow app is left to start


def normalize_name(text):
    """For comparing app names: case, spaces, half-spaces and Arabic/Persian letter forms don't count."""
    text = text.casefold().translate(str.maketrans({"ي": "ی", "ى": "ی", "ك": "ک", "\u200c": ""}))
    return "".join(text.split())


def open_app(name):
    """Starts the app that goes by this name, or the user's app of that kind. Returns what happened."""
    query = normalize_name(name)
    if not query:
        raise ValueError("name is empty")
    defaults = _default_apps()
    best = None  # (exact name match, the user's default app, score, app)
    for app in Gio.AppInfo.get_all():
        if not app.should_show():
            continue
        # How well it matches (exact, start, part) times where (name, kind, keyword).
        score = max((3 if n == query else 2 if n.startswith(query) else 1 if query in n else 0) * weight
                    for n, weight in _app_names(app).items())
        # Asked for by name, an app wins; asked for by kind ("browser"), the user's default does.
        rank = (score == 9, app.get_id() in defaults, score)
        if score and (best is None or rank > best[:3]):
            best = (*rank, app)
    if best is None:
        return (f"No installed app matches '{name}'. Call open_app again with its name in English "
                "letters (e.g. 'firefox' for 'فایرفاکس') or with the kind of app (e.g. 'browser'). "
                "Only say it isn't installed if that fails too.")
    app = best[3]
    if not best[0] and not best[1]:
        # Found by kind but not the user's choice: their default of the same kind wins.
        kinds = set((app.get_categories() or "").split(";")) & KINDS
        same = [d for d in defaults.values() if kinds & set((d.get_categories() or "").split(";"))]
        if len(same) == 1:
            app = same[0]
    # In a scope of its own: the daemon's service would take the app down when it restarts. No
    # pipes: the app keeps them open, and reading them would wait until it closes.
    launch = subprocess.Popen(["systemd-run", "--user", "--scope", "--collect", "--quiet", "gtk-launch", app.get_id()],
                              stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                              start_new_session=True)
    try:
        code = launch.wait(LAUNCH_WAIT)
    except subprocess.TimeoutExpired:  # still starting; it goes on without us
        return (f"Starting {app.get_display_name()}; it isn't up yet. Check with list_windows or wait_until "
                "before you try again.")
    if code:
        raise RuntimeError(f"{app.get_display_name()} didn't start (gtk-launch exit code {code}).")
    return f"Started {app.get_display_name()}."


def _default_apps():
    """The user's default apps, id -> app."""
    apps = (Gio.AppInfo.get_default_for_type(kind, False) for kind in DEFAULT_FOR)
    return {app.get_id(): app for app in apps if app}


def _app_names(app):
    """Every name the app goes by, in all languages -> its weight (names over kinds over keywords)."""
    names = {}
    def add(text, weight):
        text = normalize_name(text)
        if text:
            names[text] = max(weight, names.get(text, 0))
    for text in (app.get_display_name() or "", app.get_id().removesuffix(".desktop"),
                 Path(app.get_executable() or "").name):
        add(text, 3)
    keys = GLib.KeyFile()
    try:
        keys.load_from_file(app.get_filename(), GLib.KeyFileFlags.KEEP_TRANSLATIONS)
        for key in keys.get_keys("Desktop Entry")[0]:
            weight = APP_KEYS.get(key.split("[")[0])
            if weight:
                for text in keys.get_value("Desktop Entry", key).split(";"):
                    add(text, weight)
    except (GLib.Error, TypeError):
        pass
    return names
