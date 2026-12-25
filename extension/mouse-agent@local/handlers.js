// What the service can ask of the extension: the methods of interface.js. ext is the extension.

import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Meta from 'gi://Meta';
import Shell from 'gi://Shell';
import St from 'gi://St';

import * as Main from 'resource:///org/gnome/shell/ui/main.js';

import {LOG_LINES} from './boxView.js';

Gio._promisify(Shell.Screenshot.prototype, 'screenshot');

const LOCKED_OUT = new Set([
    'Screenshot', 'MoveTo', 'Button', 'Click', 'Scroll', 'Key', 'TypeText', 'ActivateWindow',
    'WindowAction', 'Appear',
]);
// Methods the daemon may call with no session open.
const OUTSIDE_SESSION = new Set(['Appear', 'Vanish', 'GetFocus', 'SetMood', 'SetLoading']);

// xdotool-style names Claude uses -> Clutter keysym names.
const KEY_ALIASES = {
    ctrl: 'Control_L', control: 'Control_L', alt: 'Alt_L', shift: 'Shift_L',
    super: 'Super_L', meta: 'Super_L', cmd: 'Super_L', win: 'Super_L', windows: 'Super_L',
    enter: 'Return', return: 'Return', esc: 'Escape', escape: 'Escape',
    backspace: 'BackSpace', del: 'Delete', delete: 'Delete', ins: 'Insert', insert: 'Insert',
    space: 'space', tab: 'Tab', home: 'Home', end: 'End',
    pageup: 'Page_Up', page_up: 'Page_Up', pagedown: 'Page_Down', page_down: 'Page_Down',
    up: 'Up', down: 'Down', left: 'Left', right: 'Right',
    plus: 'plus', minus: 'minus', menu: 'Menu', print: 'Print', capslock: 'Caps_Lock',
};

const SCROLL_DIRECTIONS = {
    up: Clutter.ScrollDirection.UP,
    down: Clutter.ScrollDirection.DOWN,
    left: Clutter.ScrollDirection.LEFT,
    right: Clutter.ScrollDirection.RIGHT,
};

const now = () => GLib.get_monotonic_time();

const sleep = ms => new Promise(resolve => {
    GLib.timeout_add(GLib.PRIORITY_DEFAULT, ms, () => {
        resolve();
        return GLib.SOURCE_REMOVE;
    });
});

function keyvalFor(name) {
    const keysym = KEY_ALIASES[name.toLowerCase()] ?? name;
    const keyval = Clutter[`KEY_${keysym}`];
    if (keyval !== undefined)
        return keyval;
    if ([...name].length === 1)
        return Clutter.unicode_to_keysym(name.codePointAt(0));
    throw new Error(`Unknown key: ${name}`);
}

function parseCombo(combo) {
    if (combo === '+')
        return [Clutter.KEY_plus];
    return combo.split('+').filter(part => part !== '').map(keyvalFor);
}

export function makeHandlers(ext) {
    const methods = {
        GetDisplay: id => {
            const m = ext._boxOf(id).monitor;
            return new GLib.Variant('(iiiiii)',
                [m.x, m.y, m.width, m.height, global.stage.width, global.stage.height]);
        },
        Screenshot: async path => {
            // Keep our own overlay out of what Claude sees. (Opacity, not hide():
            // hiding the boxes would take key focus away from the prompt.)
            ext._shooting = (ext._shooting ?? 0) + 1; // two tasks can look at the same time
            ext._pet?.stop(false);
            for (const actor of [ext._ring, ext._stack, ext._words, ext._aside, ext._loading]) {
                actor?.remove_all_transitions();
                actor?.set_scale(1, 1);
                actor?.set_opacity(0);
            }
            try {
                const file = Gio.File.new_for_path(path);
                const stream = file.replace(null, false, Gio.FileCreateFlags.NONE, null);
                await new Shell.Screenshot().screenshot(true, stream);
                stream.close(null);
            } finally {
                if (--ext._shooting === 0) {
                    for (const actor of [ext._ring, ext._words, ext._aside, ext._loading])
                        actor?.set_opacity(255);
                    ext._stack?.set_opacity(ext._stackHidden ? 0 : 255);
                }
            }
            return null;
        },
        PointerPosition: () => new GLib.Variant('(ii)', global.get_pointer().slice(0, 2)),
        MoveTo: (x, y) => {
            ext._needKeyboard();
            ext._agentMovedAt = now();
            ext._letThrough();
            ext._pointer.notify_absolute_motion(now(), x, y);
            return null;
        },
        Button: (button, pressed) => {
            if (pressed)
                ext._needKeyboard();
            ext._letThrough();
            ext._pointer.notify_button(now(), button,
                pressed ? Clutter.ButtonState.PRESSED : Clutter.ButtonState.RELEASED);
            return null;
        },
        Click: async (button, count) => {
            ext._needKeyboard();
            ext._letThrough();
            for (let i = 0; i < count; i++) {
                ext._pointer.notify_button(now(), button, Clutter.ButtonState.PRESSED);
                ext._pointer.notify_button(now(), button, Clutter.ButtonState.RELEASED);
                if (i < count - 1)
                    await sleep(40);
            }
            return null;
        },
        Scroll: async (direction, amount) => {
            const dir = SCROLL_DIRECTIONS[direction];
            if (dir === undefined)
                throw new Error(`Bad scroll direction: ${direction}`);
            ext._needKeyboard();
            ext._letThrough();
            for (let i = 0; i < amount; i++) {
                ext._pointer.notify_discrete_scroll(now(), dir, Clutter.ScrollSource.WHEEL);
                await sleep(15);
            }
            return null;
        },
        Key: (combo, mode) => {
            const keyvals = parseCombo(combo);
            if (mode !== 'release')
                ext._needKeyboard();
            if (mode !== 'release')
                keyvals.forEach(k => ext._keyboard.notify_keyval(now(), k, Clutter.KeyState.PRESSED));
            if (mode !== 'press')
                keyvals.reverse().forEach(k => ext._keyboard.notify_keyval(now(), k, Clutter.KeyState.RELEASED));
            return null;
        },
        TypeText: async text => {
            ext._needKeyboard();
            // Keyvals only reach apps when the current layout has them, so
            // anything beyond ASCII (Persian, emoji, ...) goes through the clipboard.
            if (/^[\x20-\x7e\n\t]*$/.test(text)) {
                for (const ch of text) {
                    while (ext._grab) // the user is writing in a box; the rest comes after
                        await sleep(100);
                    if (ext._locked)
                        throw new Error('The screen is locked');
                    const k = ch === '\n' ? Clutter.KEY_Return
                        : ch === '\t' ? Clutter.KEY_Tab : Clutter.unicode_to_keysym(ch.codePointAt(0));
                    ext._keyboard.notify_keyval(now(), k, Clutter.KeyState.PRESSED);
                    ext._keyboard.notify_keyval(now(), k, Clutter.KeyState.RELEASED);
                    await sleep(8);
                }
            } else {
                St.Clipboard.get_default().set_text(St.ClipboardType.CLIPBOARD, text);
                await sleep(50);
                methods.Key('ctrl+v', 'tap');
            }
            return null;
        },
        ListWindows: () => {
            const types = [Meta.WindowType.NORMAL, Meta.WindowType.DIALOG, Meta.WindowType.MODAL_DIALOG];
            // Topmost first.
            const windows = global.display.sort_windows_by_stacking(global.display.list_all_windows())
                .reverse()
                .filter(w => types.includes(w.get_window_type()) && !w.is_skip_taskbar())
                .map(w => {
                    const f = w.get_frame_rect(), b = w.get_buffer_rect();
                    return {
                        id: String(w.get_id()),
                        title: w.get_title() ?? '',
                        app: w.get_wm_class() ?? '',
                        pid: w.get_pid(),
                        x11: w.get_client_type() === Meta.WindowClientType.X11,
                        focused: w.has_focus(),
                        minimized: w.minimized,
                        frame: [f.x, f.y, f.width, f.height],
                        buffer: [b.x, b.y, b.width, b.height],
                    };
                });
            return new GLib.Variant('(s)', [JSON.stringify({overview: Main.overview.visible, windows})]);
        },
        ActivateWindow: id => {
            ext._needKeyboard();
            const win = global.display.list_all_windows().find(w => String(w.get_id()) === id);
            if (!win)
                throw new Error(`No window with id ${id}`);
            Main.activateWindow(win);
            return null;
        },
        // Mutter does these the same way on Wayland and X11.
        WindowAction: (id, action, geometry) => {
            const win = global.display.list_all_windows().find(w => String(w.get_id()) === id);
            if (!win)
                throw new Error(`No window with id ${id}`);
            // Mutter 49 dropped the flags argument of maximize()/unmaximize().
            const flags = win.set_maximize_flags ? [] : [Meta.MaximizeFlags.BOTH];
            switch (action) {
            case 'close':
                win.delete(global.get_current_time());
                break;
            case 'minimize':
                win.minimize();
                break;
            case 'maximize':
                win.maximize(...flags);
                break;
            case 'unmaximize':
                win.unmaximize(...flags);
                break;
            case 'fullscreen':
                win.make_fullscreen();
                break;
            case 'unfullscreen':
                win.unmake_fullscreen();
                break;
            case 'move_resize': {
                if (geometry.length !== 4)
                    throw new Error('move_resize needs [x, y, width, height]');
                if (win.get_maximize_flags?.() || win.is_maximized?.() || win.get_maximized?.())
                    win.unmaximize(...flags);
                const [x, y, w, h] = geometry;
                win.move_resize_frame(true, x, y, Math.max(w, 50), Math.max(h, 50));
                break;
            }
            default:
                throw new Error(`Unknown window action: ${action}`);
            }
            return null;
        },
        GetClipboard: () => new Promise(resolve => {
            St.Clipboard.get_default().get_text(St.ClipboardType.CLIPBOARD,
                (_clip, text) => resolve(new GLib.Variant('(s)', [text ?? ''])));
        }),
        SetClipboard: text => {
            St.Clipboard.get_default().set_text(St.ClipboardType.CLIPBOARD, text);
            return null;
        },
        VoiceResult: (id, text, error, send) => {
            ext._heard(ext._boxOf(id), text, error, send);
            return null;
        },
        SetStatus: (id, text) => {
            const box = ext._boxOf(id);
            if (box.state === 'working') {
                box.log.push(text);
                box.log.splice(0, box.log.length - LOG_LINES);
                ext._render(box);
            }
            return null;
        },
        Finish: (id, message) => {
            const box = ext._boxOf(id);
            ext._finish(box, message, '');
            return null;
        },
        FinishWithOutput: (id, message, output) => {
            ext._finish(ext._boxOf(id), message, output);
            return null;
        },
        Confirm: (id, question) => { // a service from before Ask
            ext._ask(ext._boxOf(id), question, '');
            return null;
        },
        Ask: (id, question, command) => {
            ext._ask(ext._boxOf(id), question, command);
            return null;
        },
        Appear: (text, mood, seconds) => {
            ext._appear(text, mood, seconds);
            return null;
        },
        Offer: (id, question) => {
            ext._showOffer(ext._boxOf(id), question);
            return null;
        },
        SetLoading: (text, done) => {
            ext._showLoading(text, done);
            return null;
        },
        SetMood: mood => {
            if (mood === 'idle')
                ext._syncMood();
            else
                ext._sessionOrb?.setMood(mood);
            ext._appearOrb?.setMood(mood === 'idle' && ext._appearAlert ? 'alert' : mood);
            return null;
        },
        Vanish: () => {
            ext._hush();
            ext._hideAside();
            ext._vanish(true);
            return null;
        },
        GetFocus: () => {
            const win = global.display.focus_window;
            let info = null;
            if (win) {
                const app = Shell.WindowTracker.get_default().get_window_app(win);
                info = {
                    app: app?.get_name() ?? '', wm_class: win.get_wm_class() ?? '',
                    title: win.get_title() ?? '', fullscreen: win.is_fullscreen(),
                };
            }
            return new GLib.Variant('(s)', [JSON.stringify(info)]);
        },
        SetModels: (id, names, current) => {
            const box = ext._boxOf(id);
            ext._models = names;
            box.model = ext._model = current;
            ext._render(box);
            return null;
        },
        SetUsage: (id, text, high) => {
            const box = ext._boxOf(id);
            box.usage = {text, high};
            ext._render(box);
            return null;
        },
    };

    const handlers = {};
    for (const [name, fn] of Object.entries(methods)) {
        handlers[`${name}Async`] = async (params, invocation) => {
            try {
                if (invocation.get_sender() !== ext._agentOwner)
                    throw new Error('Caller is not the mouse-agent service');
                if (!ext._active && !OUTSIDE_SESSION.has(name))
                    throw new Error('No active session');
                if (ext._locked && LOCKED_OUT.has(name))
                    throw new Error('The screen is locked');
                invocation.return_value(await fn(...params));
            } catch (e) {
                invocation.return_error_literal(Gio.DBusError, Gio.DBusError.FAILED, e.message);
            }
        };
    }
    return handlers;
}
