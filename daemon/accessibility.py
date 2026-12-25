"""Windows and the widgets in them, with the real pointer where an app offers no other way."""

import json

from gi.repository import GLib

import a11y
from a11y import ElementError


class Accessibility:
    """One session's way to windows and the widgets in them; tree is a11y's, shared by all."""

    POINTER_BUTTONS = {"left": (1, 1), "right": (3, 1), "middle": (2, 1), "double": (1, 2)}

    def __init__(self, tree, shell, desktop):
        self.tree = tree
        self.shell = shell
        self.desktop = desktop

    def windows(self):
        """The open windows, topmost first: id, title, app, pid, focused, minimized, frame, ..."""
        return self._screen()["windows"]

    def activate(self, window_id):
        self.shell.call("ActivateWindow", "(s)", (str(window_id),))
        self.desktop.sleep(0.3)

    def click(self, element, button="default", action=None):
        if button == "default":
            done = self.tree.do_action(element, action)
            if done:
                return f"Performed '{done}'."
            button = "left"  # no accessible action: click it for real
        x, y = self._center(element)
        self.desktop.click_stage(x, y, *self.POINTER_BUTTONS[button])
        return f"Clicked with the pointer at screen point ({x:.0f}, {y:.0f})."

    # A caption on screen names one of these when it sits right beside it.
    TOGGLE_ROLES = {"toggle button", "check box", "radio button", "switch",
                    "check menu item", "radio menu item"}

    def toggle_for_caption(self, caption, x, y):
        """Operates the switch or checkbox that caption (on screen at stage x, y) labels,
        through its accessible action. Returns the result text, or None if there is none.

        Doesn't disturb the ids of the model's latest read_ui.
        """
        screen = self._screen()
        if screen["overview"]:
            return None
        win = next((w for w in screen["windows"] if not w["minimized"]
                    and w["frame"][0] <= x <= w["frame"][0] + w["frame"][2]
                    and w["frame"][1] <= y <= w["frame"][1] + w["frame"][3]), None)
        if win is None:
            return None
        saved = self.tree.refs
        try:
            self.tree.read(win["title"], caption, pid=win["pid"])
            best = None
            for ref, (node, _) in list(self.tree.refs.items()):
                role = node.get_role_name()
                if role not in self.TOGGLE_ROLES:
                    continue
                try:
                    cx, cy = self._center(ref)
                except ElementError:
                    continue
                if abs(cy - y) > 40 or abs(cx - x) > 300:
                    continue  # a control of that name elsewhere, not this caption's
                distance = abs(cx - x) + abs(cy - y)
                if best is None or distance < best[0]:
                    best = (distance, ref, node, role)
            if best is None:
                return None
            _, ref, node, role = best
            done = self.tree.do_action(ref)
            if not done:
                return None
            self.desktop.sleep(0.3)
            states = node.get_state_set()
            state = ""
            if states is not None and role != "radio button":
                state = " It is now " + ("on." if states.contains(a11y.Atspi.StateType.CHECKED)
                                         or states.contains(a11y.Atspi.StateType.PRESSED) else "off.")
            return f"Performed '{done}' on the {role} labelled {caption!r}.{state}"
        except (ElementError, GLib.Error):
            return None
        finally:
            self.tree.refs = saved

    def _screen(self):
        """{"overview": bool, "windows": [...]} with windows topmost first."""
        return json.loads(self.shell.call("ListWindows", reply="(s)")[0])

    def _center(self, element):
        info = self.tree.locate(element)
        screen = self._screen()
        if screen["overview"]:
            raise ElementError("The Activities overview is open, so windows are not where they "
                               "normally are. Press Escape or use activate_window first.")
        windows = [w for w in screen["windows"] if w["pid"] == info["pid"]]
        win = next((w for w in windows if w["title"] == info["window_title"]),
                   windows[0] if windows else None)
        if win is None:
            raise ElementError("Can't find this element's window on screen; use a screenshot.")
        if win["x11"] and info["screen"]:
            x, y, w, h = info["screen"]
        elif info["window"]:
            # Native Wayland apps report positions relative to their window: GTK4 to the
            # visible frame, GTK3 to the buffer including the shadow. The size the toplevel
            # reports for itself tells which.
            wx, wy, w, h = info["window"]
            bx, by, bw, bh = win["buffer"]
            fx, fy, fw, fh = win["frame"]
            size = info["toplevel_size"]
            near = (lambda a, b: size is not None and abs(size[0] - a) + abs(size[1] - b) <= 4)
            ox, oy = (bx, by) if near(bw, bh) and not near(fw, fh) else (fx, fy)
            x, y = ox + wx, oy + wy
        else:
            raise ElementError("The app reports no position for this element; use a screenshot.")
        if w <= 0 or h <= 0:
            raise ElementError("Element has no size (off-screen?); scroll to it or use a screenshot.")
        cx, cy = x + w / 2, y + h / 2
        fx, fy, fw, fh = win["frame"]
        if not (fx <= cx <= fx + fw and fy <= cy <= fy + fh):
            raise ElementError("Element is outside its window (scrolled away?); use a screenshot.")
        return cx, cy
