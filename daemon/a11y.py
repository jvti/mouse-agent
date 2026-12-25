"""Accessibility (AT-SPI) view of the desktop: UI trees as text, and acting on elements.

This is the cheap path for the agent. An app's widget tree is a few hundred
tokens of text where a screenshot is thousands, and acting on an element
(press a button, fill a field) needs no coordinate guessing. Apps that expose
no useful tree (games, canvases, remote desktops) still need screenshots.

Element ids are handed out by ``read`` and stay valid until the next ``read``.
"""

import re
import threading

import gi

gi.require_version("Atspi", "2.0")
from gi.repository import Atspi, GLib  # noqa: E402

MAX_PRINTED = 120      # elements listed per read
MAX_VISITED = 4000     # elements walked per read (each costs D-Bus round trips)
MAX_CHILDREN = 150     # children walked per element (long lists, tables)
MAX_TEXT = 80          # characters of text content shown per element

# Containers that only matter when they carry a name.
LAYOUT_ROLES = {"filler", "panel", "section", "grouping", "scroll pane", "viewport",
                "layered pane", "split pane", "redundant object", "unknown", "invalid"}

STATE_LABELS = [
    (Atspi.StateType.FOCUSED, "focused"), (Atspi.StateType.SELECTED, "selected"),
    (Atspi.StateType.CHECKED, "checked"), (Atspi.StateType.PRESSED, "pressed"),
    (Atspi.StateType.EXPANDED, "expanded"), (Atspi.StateType.EDITABLE, "editable"),
]

WINDOW_ROLES = {"frame", "window", "dialog", "alert", "file chooser"}

# Controls that are often left unnamed, with their caption in a separate label next to
# them (a switch after "Enable Tun"). Such a control borrows that label as its name, so
# a query for the caption finds the control, not just the inert label.
LABELLED_ROLES = {"toggle button", "check box", "radio button", "switch", "combo box",
                  "entry", "password text", "spin button", "slider", "push button", "button",
                  "text", "date editor"}
LABEL_ROLES = {"label", "static"}
# Avalonia names an element after its class when the app sets no name ("ToggleSwitch",
# "Border", "Avalonia.Controls.PathIcon"); those are noise, not names.
CLASS_NAME = re.compile(r"[A-Za-z_]\w*(\.[A-Za-z_]\w*)+|([A-Z][a-z0-9]+){2,}")
AVALONIA_CLASSES = {"Border", "Grid", "Panel", "Canvas", "Viewbox", "Path", "Popup", "Image",
                    "Rectangle", "Ellipse", "Separator", "Decorator", "Track", "Thumb", "Menu",
                    "Carousel", "Expander", "Label", "Button", "TextBox", "Slider"}

# Generic actions toolkits attach to nearly everything; listing them only costs tokens.
NOISY_ACTION_PREFIXES = ("clipboard.", "selection.", "link.", "menu.popup", "window.", "misc.")
# What click_element does anyway; only other actions are worth listing.
DEFAULT_ACTIONS = {"click", "press", "activate"}


class ElementError(Exception):
    pass


def _safe(fn, default=None):
    try:
        return fn()
    except GLib.Error:
        return default


def _action_names(node):
    if _safe(node.get_action_iface) is None:
        return []
    n = _safe(lambda: Atspi.Action.get_n_actions(node), 0)
    return [_safe(lambda: Atspi.Action.get_action_name(node, i), "") or "" for i in range(n)]


def _useful_actions(node):
    return [a for a in _action_names(node) if a and not a.startswith(NOISY_ACTION_PREFIXES)]


def _relation_label(node):
    """The text of the element this one is labelled by, if the app says so."""
    for relation in _safe(node.get_relation_set, []) or []:
        if _safe(relation.get_relation_type) != Atspi.RelationType.LABELLED_BY:
            continue
        for i in range(_safe(relation.get_n_targets, 0)):
            target = _safe(lambda: relation.get_target(i))
            name = (_safe(target.get_name, "") or "").strip() if target is not None else ""
            if name:
                return name
    return None


class UiTree:
    def __init__(self):
        Atspi.init()
        Atspi.set_timeout(2000, 15000)  # don't hang on an unresponsive app
        self.lock = threading.Lock()   # libatspi is not meant for concurrent use
        self.refs = {}                 # id -> (accessible, toplevel accessible)
        self.class_names = False       # the app being read names elements after their class

    # -- windows --

    def _toplevels(self):
        desktop = Atspi.get_desktop(0)
        for i in range(_safe(desktop.get_child_count, 0)):
            app = _safe(lambda: desktop.get_child_at_index(i))
            if app is None:
                continue
            for j in range(_safe(app.get_child_count, 0)):
                win = _safe(lambda: app.get_child_at_index(j))
                if win is not None and _safe(win.get_role_name, "") in WINDOW_ROLES:
                    yield app, win

    def _find_window(self, title, pid=None):
        """Best match for a window title: same pid and exact title, then exact, then substring."""
        best, best_score = None, 0
        for app, win in self._toplevels():
            name = (_safe(win.get_name, "") or "").strip()
            if name == title:
                score = 3 if pid is not None and _safe(win.get_process_id) == pid else 2
            elif title.lower() in name.lower():
                score = 1
            else:
                continue
            if score > best_score:
                best, best_score = (app, win), score
        if best is None:
            raise ElementError(f'No accessible window titled like "{title}". The app may not support '
                               "accessibility; use a screenshot.")
        return best

    # -- reading --

    def read(self, window, query=None, pid=None):
        with self.lock:
            app, win = self._find_window(window, pid)
            self.refs = {}
            lines = [f'Window "{_safe(win.get_name, "")}" (app: {_safe(app.get_name, "?")})']
            budget = {"visited": 0, "printed": 0}
            self.class_names = (_safe(app.get_toolkit_name, "") or "").lower() == "avalonia"
            self._walk(win, win, 0, query.lower() if query else None, lines, budget)
            if budget["printed"] == 0:
                lines.append("  (no matching elements)" if query else
                             "  (this window exposes no accessible elements; use a screenshot)")
            if budget["printed"] >= MAX_PRINTED or budget["visited"] >= MAX_VISITED:
                lines.append("  … truncated; pass query= to search for a specific element")
            return "\n".join(lines)

    def _walk(self, node, top, depth, query, lines, budget, beside=None):
        """Lists node and its subtree. beside is the text of a label right before node.

        Returns node's own text if it is a named label, for the sibling after it.
        """
        budget["visited"] += 1
        if budget["visited"] > MAX_VISITED or budget["printed"] >= MAX_PRINTED:
            return None
        states = _safe(node.get_state_set)
        if depth > 0 and states is not None and not states.contains(Atspi.StateType.SHOWING):
            return None  # hidden subtree (other tabs, closed menus)

        role = _safe(node.get_role_name, "unknown") or "unknown"
        name = self._name(node, role)
        if not name and role in LABELLED_ROLES:
            name = _relation_label(node) or beside or ""
        line = self._describe(node, states, role, name)
        indent = depth
        if line is not None and (query is None or query in line.lower()):
            ref = len(self.refs) + 1
            self.refs[ref] = (node, top)
            lines.append(f"{' ' * (depth + 1) if query is None else ' '}[{ref}] {line}")
            budget["printed"] += 1
            indent = depth + 1

        count = _safe(node.get_child_count, 0)
        label = None
        for i in range(min(count, MAX_CHILDREN)):
            child = _safe(lambda: node.get_child_at_index(i))
            if child is not None:
                label = self._walk(child, top, indent, query, lines, budget, label)
        if count > MAX_CHILDREN and query is None:
            lines.append(f"{' ' * (indent + 1)}… {count - MAX_CHILDREN} more children")
        return name if role in LABEL_ROLES and name else None

    def _name(self, node, role):
        name = (_safe(node.get_name, "") or "").strip()
        if self.class_names and (CLASS_NAME.fullmatch(name) or name in AVALONIA_CLASSES):
            return ""
        return name

    def _describe(self, node, states, role, name):
        parts = [role]
        if name:
            parts.append(f'"{name[:MAX_TEXT]}"')

        # get_*_iface() returns the node itself when supported; call through the interface
        # classes explicitly, since e.g. Accessible.get_text shadows Text.get_text.
        if _safe(node.get_text_iface) is not None:
            n = _safe(lambda: Atspi.Text.get_character_count(node), 0)
            text = (_safe(lambda: Atspi.Text.get_text(node, 0, min(n, MAX_TEXT)), "") or "").strip()
            if text and text != name:
                parts.append(f"text={text!r}" + ("…" if n > MAX_TEXT else ""))
        if _safe(node.get_value_iface) is not None:
            parts.append(f"value={_safe(lambda: Atspi.Value.get_current_value(node))}")

        actions = _useful_actions(node)
        if states is not None:
            flags = [label for state, label in STATE_LABELS if states.contains(state)]
            if not (states.contains(Atspi.StateType.ENABLED) or states.contains(Atspi.StateType.SENSITIVE)):
                flags.append("disabled")
            if flags:
                parts.append("{" + ", ".join(flags) + "}")
        extra_actions = [a for a in actions if a not in DEFAULT_ACTIONS]
        if extra_actions:
            parts.append("actions: " + ", ".join(extra_actions))

        if role in LAYOUT_ROLES and not name:
            return None
        if not name and not actions and len(parts) == 1:
            return None  # unnamed, inert: not worth tokens
        return " ".join(parts)

    # -- acting --

    def _get(self, ref):
        try:
            return self.refs[int(ref)]
        except (KeyError, ValueError):
            raise ElementError(f"Unknown element id {ref}; ids come from the latest read_ui.") from None

    def do_action(self, ref, action=None):
        """Run an element's accessible action. Returns the action's name, or None if it has none."""
        with self.lock:
            node, _ = self._get(ref)
            names = _action_names(node)
            if not action and not _useful_actions(node):
                control = self._labelled_control(node)
                if control is not None:  # a caption: act on the control it names
                    node, names = control, _action_names(control)
            preferred = [action] if action else ["click", "press", "activate", "toggle", "jump", "open"]
            index = next((names.index(p) for p in preferred if p in names), None)
            if index is None:
                if action:
                    raise ElementError(f"Element has no action {action!r}; it has {_useful_actions(node)}")
                useful = _useful_actions(node)
                if not useful:
                    return None
                index = names.index(useful[0])
            if not _safe(lambda: Atspi.Action.do_action(node, index), False):
                raise ElementError(f"The app refused action {names[index]!r}")
            return names[index]

    def _labelled_control(self, node):
        """The control a label is the caption of: its LABEL_FOR target, else the next sibling."""
        if (_safe(node.get_role_name, "") or "") not in LABEL_ROLES:
            return None
        for relation in _safe(node.get_relation_set, []) or []:
            if _safe(relation.get_relation_type) == Atspi.RelationType.LABEL_FOR:
                target = _safe(lambda: relation.get_target(0))
                if target is not None and _useful_actions(target):
                    return target
        parent = _safe(node.get_parent)
        index = _safe(node.get_index_in_parent, -1)
        if parent is None or index < 0:
            return None
        sibling = _safe(lambda: parent.get_child_at_index(index + 1))
        if (sibling is not None and (_safe(sibling.get_role_name, "") or "") in LABELLED_ROLES
                and _useful_actions(sibling)):
            return sibling
        return None

    def set_text(self, ref, text):
        """Replace an editable element's contents. Returns False if it isn't editable text."""
        with self.lock:
            node, _ = self._get(ref)
            if _safe(node.get_editable_text_iface) is None:
                return False
            return bool(_safe(lambda: Atspi.EditableText.set_text_contents(node, text), False))

    def focus(self, ref):
        with self.lock:
            node, _ = self._get(ref)
            if _safe(node.get_component_iface) is None:
                return False
            return bool(_safe(lambda: Atspi.Component.grab_focus(node), False))

    def locate(self, ref):
        """Where an element is, for synthesizing a real pointer click.

        On Wayland, apps don't know where their window is, so native Wayland
        apps report extents relative to their window; the caller combines that
        with the window position from GNOME Shell. X11 (XWayland) apps report
        screen coordinates directly.
        """
        with self.lock:
            node, top = self._get(ref)
            if _safe(node.get_component_iface) is None:
                raise ElementError("Element has no on-screen geometry; use a screenshot.")

            def extents(kind):
                r = _safe(lambda: Atspi.Component.get_extents(node, kind))
                return (r.x, r.y, r.width, r.height) if r else None

            top_size = _safe(lambda: Atspi.Component.get_extents(top, Atspi.CoordType.WINDOW))
            return {"pid": _safe(node.get_process_id, -1),
                    "window_title": _safe(top.get_name, "") or "",
                    "screen": extents(Atspi.CoordType.SCREEN),
                    "window": extents(Atspi.CoordType.WINDOW),
                    # Lets the caller tell frame-relative from buffer-relative toolkits.
                    "toplevel_size": (top_size.width, top_size.height) if top_size else None}
