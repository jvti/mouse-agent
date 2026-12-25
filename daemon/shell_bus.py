"""The GNOME extension as the service sees it, over D-Bus."""

from gi.repository import GLib, Gio
from i18n import tr

SHELL_BUS_NAME = "org.gnome.Shell"
OBJECT_PATH = "/org/mouseagent/Shell"
INTERFACE = "org.mouseagent.Shell"
AGENT_BUS_NAME = "org.mouseagent.Agent"


class Cancelled(Exception):
    pass


class ShellClient:
    """Thin synchronous wrapper over the extension's D-Bus interface."""

    def __init__(self, bus):
        self.bus = bus

    def call(self, method, signature=None, args=(), reply=None, timeout_ms=30_000):
        result = self.bus.call_sync(
            SHELL_BUS_NAME, OBJECT_PATH, INTERFACE, method,
            GLib.Variant(signature, args) if signature else None,
            GLib.VariantType(reply) if reply else None,
            Gio.DBusCallFlags.NONE, timeout_ms, None)
        return result.unpack() if result is not None else ()

    def status(self, text):
        try:
            self.call("SetStatus", "(s)", (text[:300],))
        except GLib.Error:
            pass


class BoxShell(ShellClient):
    """The extension as one session sees it: what is about a box goes to this session's own, and
    keys and clicks wait while the user is writing in any of them."""

    # The methods that take the box's number first.
    ABOUT_BOX = ("GetDisplay", "VoiceResult", "Offer", "SetStatus", "Finish", "FinishWithOutput", "Confirm", "Ask",
                 "SetModels", "SetUsage")
    TAKEN = "BoxHasKeyboard"  # the extension's refusal, KEYBOARD_TAKEN there

    def __init__(self, bus, box, cancel):
        super().__init__(bus)
        self.box = box  # None with an extension from before there were several boxes
        self.cancel = cancel

    def call(self, method, signature=None, args=(), reply=None, timeout_ms=30_000):
        if self.box is not None and method in self.ABOUT_BOX:
            signature, args = "(i" + (signature or "()")[1:], (self.box, *args)
        waiting = False
        while True:
            try:
                return super().call(method, signature, args, reply, timeout_ms)
            except GLib.Error as e:
                if self.TAKEN not in e.message:
                    raise
            if not waiting:
                waiting = True
                self.status(tr("⏸ صبر می‌کنم تا نوشتنت تمام شود"))
            if self.cancel.wait(0.3):
                raise Cancelled()
