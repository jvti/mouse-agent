// Mouse Agent: the GNOME Shell half.
//
// Owns everything Wayland only lets the compositor do: the global shortcut,
// the prompt boxes next to the pointer, screenshots, and synthetic mouse/keyboard
// input. The Claude loop lives in the mouse-agent daemon, which drives this
// extension over D-Bus (object /org/mouseagent/Shell on org.gnome.Shell).
//
// Only the process owning org.mouseagent.Agent may call the input/screenshot
// methods, and only while a session is open. Appear (Mouse Agent's orb, which it shows on
// its own, rarely) and GetFocus (what the user is working in) also work outside one.
//
// Every box is a session of its own, with a number that goes along in the calls and signals
// about it. One box is open; the others are folded above or below it in the same stack.
//
// This file decides what is open, where, and who has the keyboard. The rest: boxView.js (the widgets
// of a box), orb.js (the orb), pet.js (what it does while it waits), looks.js (the plugins that make up
// its looks, in plugins/), handlers.js (the D-Bus methods), interface.js (their signatures), config.js
// and prefs.js (the settings window). stylesheet.css has the shapes; the colors are in plugins/themes.
//
// The extension stays enabled on the lock screen so the session, and a task running in it,
// survive it. While locked the overlay is hidden and the methods in LOCKED_OUT are refused,
// so nothing is shown on the lock screen or typed into its password field. Replies and
// questions wait for the unlock.

import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Meta from 'gi://Meta';
import Pango from 'gi://Pango';
import Shell from 'gi://Shell';
import St from 'gi://St';

import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import {getInputSourceManager} from 'resource:///org/gnome/shell/ui/status/keyboard.js';
import {Extension} from 'resource:///org/gnome/shell/extensions/extension.js';

import {alignTo, drawBox, fromTheRight, makeBox, scrollBox, setOutput} from './boxView.js';
import {makeHandlers} from './handlers.js';
import {_} from './i18n.js';
import {IFACE_XML} from './interface.js';
import {Looks} from './looks.js';
import {AgentOrb} from './orb.js';
import {Pet} from './pet.js';

const OBJECT_PATH = '/org/mouseagent/Shell';
// Logs every space press/release to the journal, to see why a hold isn't detected.
const VOICE_DEBUG = true;
const TYPING_MODIFIERS = Clutter.ModifierType.SHIFT_MASK | Clutter.ModifierType.CONTROL_MASK |
    Clutter.ModifierType.MOD1_MASK | Clutter.ModifierType.SUPER_MASK;
const CALL_KEY = 'hold-to-talk';
const NEW_BOX_KEY = 'new-box';
const MAX_BOXES = 6;
// A typed answer to the service's own question: yes or no, in Persian or English.
const YES = /^(آره|اره|آری|بله|باشه|اوکی|حتما|y|yes|yeah|yep|ok|okay|sure|غ)[\s.!،]*$/i;
const NO = /^(نه|نخیر|نمیخوام|بیخیال|لغو|n|no|nope|cancel)[\s.!،]*$/i;
const STACK_GAP = 8; // px between them, as in stylesheet.css
const PEEK_MS = 3000; // a running task reached with Ctrl+Tab keeps the keyboard this long
const NEAR = 60; // px; several boxes stay in place while the pointer is this near, to be clicked
const NOTICE_SECONDS = 14; // Mouse Agent's own words, opened but not answered, close after this
// What the agent's keys and clicks are refused with while the user writes in a box; the daemon
// waits and tries again.
const KEYBOARD_TAKEN = 'BoxHasKeyboard';
const AGENT_BUS_NAME = 'org.mouseagent.Agent';

// When the screen locks, GNOME disables the extensions not meant for the lock screen, and for
// each one also disables and at once re-enables those enabled after it. At login this one comes
// before them, but not once it has been turned off and on again. So with the screen locked
// disable() waits this long (s) for enable() before it ends anything.
const REENABLE_WAIT = 5;
// Mouse Agent's orb. It sits beside the pointer; while the agent drives the mouse it moves onto
// the pointer and hides the real one, until the agent has left the mouse alone this long (µs).
const ORB_SIZE = 34;
const ORB_BESIDE = 16; // px right of and above the pointer
const AGENT_HOLD = 1_200_000;
const PET_WORDS = 600; // characters of a reply shown above it; the box has all of it
const ORB_FULL_SIZE = 200; // urgent things are said full screen
const ORB_OFFSET = 26;
const ORB_IN_MS = 450;
const ORB_OUT_MS = 300;

const now = () => GLib.get_monotonic_time();

// The box gets out of the way while the user moves the pointer (µs).
const USER_STILL = 350_000; // still this long: the box comes back next to the pointer
const AGENT_MOVE = 200_000; // pointer motion this soon after the agent's MoveTo is the agent's
// px the pointer must go, from where it rested, to be the user's hand; a shaking hand or a knock
// on the desk is not. Larger while a task runs, so a nudge doesn't send the orb away.
const USER_MOVE = 3;
const USER_MOVE_WORKING = 40;
const USER_REST = 1_000_000; // µs the pointer keeps still before its place counts as where it rests

// Opening and closing animations (ms); the box grows from and shrinks toward the pointer.
const SHOW_MS = 170;
const HIDE_MS = 120;
const HIDDEN_SCALE = 0.92;


// Fades an actor in or out, scaling around pivot. onHidden runs once it is fully out.
function fade(actor, show, onHidden = null, pivot = [0, 0]) {
    actor.remove_all_transitions();
    actor.set_pivot_point(...pivot);
    if (show && actor.opacity === 0)
        actor.set_scale(HIDDEN_SCALE, HIDDEN_SCALE);
    actor.ease({
        opacity: show ? 255 : 0,
        scale_x: show ? 1 : HIDDEN_SCALE,
        scale_y: show ? 1 : HIDDEN_SCALE,
        duration: show ? SHOW_MS : HIDE_MS,
        mode: show ? Clutter.AnimationMode.EASE_OUT_QUAD : Clutter.AnimationMode.EASE_IN_QUAD,
        onComplete: () => {
            if (!show)
                onHidden?.();
        },
    });
}

export default class MouseAgentExtension extends Extension {
    enable() {
        if (this._disableTimeout) { // only GNOME's reshuffle at the lock; nothing was stopped
            GLib.source_remove(this._disableTimeout);
            this._disableTimeout = 0;
            return;
        }
        this._settings = this.getSettings();
        this._active = false; // there is at least one box
        this._boxes = []; // every box is a session of its own; from the top of the stack down
        this._front = null; // the open box, with the entry; the others are folded to a few lines
        this._lastId ??= 0;
        this._agentOwner = null;
        this._userSource = null; // the user's input source while the agent has the Latin one
        this._locked = Main.sessionMode.isLocked;
        this._models = []; // what Tab goes through, from the daemon
        this._model = null; // the last one chosen, which a new box starts with

        const seat = global.stage.context.get_backend().get_default_seat();
        this._pointer = seat.create_virtual_device(Clutter.InputDeviceType.POINTER_DEVICE);
        this._keyboard = seat.create_virtual_device(Clutter.InputDeviceType.KEYBOARD_DEVICE);

        this._looks = new Looks(this.path, () => this._dress());
        this._dress();

        this._dbus = Gio.DBusExportedObject.wrapJSObject(IFACE_XML, makeHandlers(this));
        this._dbus.export(Gio.DBus.session, OBJECT_PATH);

        this._agentWatch = Gio.bus_watch_name(
            Gio.BusType.SESSION, AGENT_BUS_NAME, Gio.BusNameWatcherFlags.NONE,
            (_conn, _name, owner) => {
                this._agentOwner = owner;
            },
            () => {
                this._agentOwner = null;
                this._hideLoading();
                this._vanish(true);
                // Turned off, restarted or crashed: the conversations were in the service, so
                // the boxes and the orb go with it.
                const unfinished = this._working();
                this._endAll();
                if (unfinished)
                    Main.notify(_('دستیار'), _('سرویس دستیار متوقف شد و کاری که در حال اجرا بود نیمه‌کاره ماند.'));
            });

        for (const [name, run] of [['toggle-session', () => this._toggle()], [NEW_BOX_KEY, () => this._newBox()]]) {
            Main.wm.addKeybinding(name, this._settings, Meta.KeyBindingFlags.IGNORE_AUTOREPEAT,
                Shell.ActionMode.NORMAL | Shell.ActionMode.OVERVIEW | Shell.ActionMode.POPUP, run);
        }

        // Ctrl+Space calls the waiting orb; at any other time the app gets it, as usual.
        Main.wm.addKeybinding(CALL_KEY, this._settings, Meta.KeyBindingFlags.IGNORE_AUTOREPEAT,
            Shell.ActionMode.NORMAL, () => this._callToTalk());
        this._filterId = global.window_manager.connect('filter-keybinding',
            (_wm, binding) => binding.get_name() === CALL_KEY && !this._canCall());

        this._sessionModeId = Main.sessionMode.connect('updated', () => this._onSessionMode());
    }

    disable() {
        if (!Main.sessionMode.isLocked) {
            this._tearDown();
            return;
        }
        if (this._disableTimeout)
            GLib.source_remove(this._disableTimeout);
        this._disableTimeout = GLib.timeout_add_seconds(GLib.PRIORITY_DEFAULT, REENABLE_WAIT, () => {
            this._disableTimeout = 0;
            this._tearDown();
            return GLib.SOURCE_REMOVE;
        });
    }

    _tearDown() {
        this._vanish(false);
        this._hideLoading(false);
        Main.sessionMode.disconnect(this._sessionModeId);
        global.window_manager.disconnect(this._filterId);
        for (const name of [CALL_KEY, NEW_BOX_KEY, 'toggle-session'])
            Main.wm.removeKeybinding(name);
        this._endAll(false);
        Gio.bus_unwatch_name(this._agentWatch);
        this._dbus.unexport();
        this._dbus = null;
        this._pointer = null;
        this._keyboard = null;
        this._settings = null;
        this._looks.end();
        this._dress(null);
        this._looks = null;
    }

    // The colors of the chosen theme over the shapes of stylesheet.css, and the light of the chosen face.
    _dress(theme = this._looks.theme) {
        const styles = St.ThemeContext.get_for_stage(global.stage).get_theme();
        if (theme !== this._theme) {
            if (this._theme)
                styles.unload_stylesheet(Gio.File.new_for_path(this._theme));
            this._theme = null;
            try {
                if (theme && styles.load_stylesheet(Gio.File.new_for_path(theme)))
                    this._theme = theme;
            } catch (e) {
                console.error(`mouse-agent: the theme ${theme} can't be used: ${e.message}`);
            }
        }
        this._sessionOrb?.dress();
        this._appearOrb?.dress();
    }

    // ---- the screen lock ----------------------------------------------------------

    _onSessionMode() {
        const locked = Main.sessionMode.isLocked;
        if (locked === this._locked)
            return;
        this._locked = locked;
        if (this._loading)
            this._loading.visible = !locked;
        if (locked)
            this._vanish(false);
        if (!this._active)
            return;
        this._endDrag();
        this._hush();
        this._hideAside();
        if (locked) {
            this._stopFollowing();
            this._pet?.stop(false);
            this._userMovedAt = now(); // they left; nothing takes the keyboard when they are back
            // An open prompt on the lock screen would take commands without the password.
            // It is put away, draft and all; after the unlock the orb waits with it.
            this._letGoOfSpace();
            this._popModal();
            this._setAway(true);
            for (const box of this._boxes.filter(b => !b.started))
                this._closeBox(box);
        } else {
            this._startFollowing();
        }
        if (!this._active)
            return;
        this._ring.visible = !locked;
        this._syncStack();
        if (locked)
            return;
        for (const box of [...this._boxes]) {
            const [prompt, offer] = [box.pendingPrompt, box.pendingOffer];
            box.pendingPrompt = box.pendingOffer = null;
            if (prompt !== null)
                this._showPrompt(box, prompt);
            if (offer !== null)
                this._showOffer(box, offer);
        }
        if (!this._words)
            this._sayWaiting(); // a question from before the lock, still unanswered
    }

    // ---- sessions: opening and closing boxes ---------------------------------------

    _toggle() {
        if (this._locked)
            return;
        if (!this._active) {
            this._newBox();
            return;
        }
        if (!this._away) { // what Esc does, also with nobody typing
            this._closeBox(this._front);
            return;
        }
        // With the orb waiting, the shortcut calls it to the pointer, boxes, drafts and all.
        const ready = this._readyBox();
        if (ready) {
            this._setFront(ready);
            this._reclaim();
        } else if (this._boxes.length === 1) {
            this._closeBox(this._front); // stops its task
        } else {
            this._open();
        }
    }

    // The box that can be written in now: the open one, else the one used last.
    _readyBox() {
        const ready = this._boxes.filter(b => b.started && b.state === 'prompt');
        return ready.includes(this._front) ? this._front
            : ready.sort((a, b) => b.usedAt - a.usedAt)[0] ?? null;
    }

    // One more box beside those there are: another session, with a task of its own.
    // said: what Mouse Agent said by itself, which the user is answering.
    _newBox(said = null) {
        if (this._locked)
            return;
        const f = this._front;
        const blank = f && !said && f.state === 'prompt' && !f.task && !f.text && f.offer === null &&
            !this._hasDraft(f);
        if (!blank) {
            if (this._boxes.length >= MAX_BOXES) {
                const spare = this._boxes.findLast(b => !b.started);
                if (!spare) {
                    this._tooMany();
                    return;
                }
                this._closeBox(spare);
            }
            this._openOverlay();
            const box = this._makeBox(said);
            if (this._away)
                this._anchor = null; // the stack opens where the pointer is now
            this._addBox(box);
            this._setFront(box);
        }
        this._reclaim();
    }

    _tooMany() {
        const text = _('بیشتر از {count} کادر باز نمی‌شود؛ اول یکی را ببند.', {count: MAX_BOXES});
        if (this._away)
            this._say(text, 6, null);
        else
            Main.notify('Mouse Agent', text);
    }

    // What is there once however many boxes are open: the orb, and the stack for the boxes.
    _openOverlay() {
        if (this._active)
            return;
        this._active = true;
        this._looks.refresh(); // plugins the user has added since
        this._vanish(true);
        this._sessionOrb = new AgentOrb(ORB_SIZE, this._looks);
        this._ring = this._sessionOrb.actor;
        this._orbPos = null; // where the orb is drawn, eased towards its target each frame
        this._away = false; // the boxes are put away: the user has their mouse and keyboard back
        this._called = false; // opened by a click with only tasks running: stays while the pointer is near
        this._anchor = null; // where the pointer was when the boxes were placed: {x, y, monitor, top}
        this._calledToTalk = false;
        this._voiceBox = null; // the box being talked to
        this._pet = null; // pet.js, while the orb waits at the bottom
        this._drag = null; // the left button is down on the pet: {grab, at, x, y, dx, moved, box}
        this._agentActedAt = 0;
        this._ring.connect('button-press-event', (_, event) => this._onPetPressed(event, null));
        this._ring.connect('button-release-event', (_, event) => {
            if (!this._drag || event.get_button() !== Clutter.BUTTON_PRIMARY)
                return Clutter.EVENT_PROPAGATE;
            const {moved, box} = this._drag;
            this._endDrag();
            return moved ? Clutter.EVENT_STOP : this._onPetClicked(box);
        });
        // Space held for hold-ms turns the microphone on; a shorter press types a space.
        this._space = null; // null | 'pending' | 'typed' | 'recording', while space is down
        this._stack = new St.BoxLayout({
            style_class: 'mouse-agent-stack', orientation: Clutter.Orientation.VERTICAL,
            reactive: true, can_focus: true,
        });
        this._stack.connect('captured-event', (_actor, event) => this._onCaptured(event));
        Main.uiGroup.add_child(this._ring);
        Main.uiGroup.add_child(this._stack);

        this._lastPointer = null;
        this._restPointer = null; // where the pointer rests; the user's move is measured from here
        this._pointerMovedAt = 0;
        this._agentMovedAt = 0;
        this._userMovedAt = 0;
        this._stackHidden = false; // faded out while the user moves the pointer
        this._startFollowing();
        this._ring.opacity = 0;
        this._stack.opacity = 0;
        fade(this._ring, true, null, [0.5, 0.5]);
        fade(this._stack, true);
    }

    _makeBox(said = null) {
        return makeBox({
            id: ++this._lastId, said, model: this._model, usedAt: now(),
            monitor: Main.layoutManager.monitors[global.display.get_current_monitor()],
        }, {
            press: (box, event) => {
                // St's buttons let the press through to here.
                if (box.close.contains(global.stage.get_event_actor(event)) ||
                        box === this._front && (this._grab || box.state === 'working'))
                    return Clutter.EVENT_PROPAGATE;
                this._activate(box);
                return Clutter.EVENT_STOP;
            },
            key: (box, event) => this._onEntryKey(box, event),
            close: box => this._closeBox(box),
            answerOffer: (box, yes) => this._answerOffer(box, yes),
            answerConfirm: (box, yes) => this._answerConfirm(box, yes),
        });
    }

    _draw(box) {
        drawBox(box, box === this._front, this._boxes.length > 1);
    }

    // On top of the others; the open box stays where it is.
    _addBox(box) {
        this._pinFront();
        this._boxes.unshift(box);
        this._stack.insert_child_at_index(box.actor, 0);
        fromTheRight(box);
        this._renderAll();
    }

    // Makes it the open one. Mouse Agent's own words become a session here, with a place to answer.
    _setFront(box) {
        const old = this._front;
        if (old === box)
            return;
        this._letGoOfSpace();
        this._clearPeek();
        this._front = box;
        box.fresh = false;
        box.usedAt = now();
        this._disarm(box);
        if (old && this._boxes.includes(old))
            this._armUnanswered(old);
        if (!box.started) {
            box.started = true;
            this._dbus.emit_signal('SessionStarted', new GLib.Variant('(is)', [box.id, box.said ?? '']));
        }
        if (this._asideBox === box)
            this._hideAside();
        if (old && this._anchor && this._stack.visible) { // it opens where it was folded
            this._anchor.top = box.actor.has_allocation()
                ? this._stack.y + box.actor.get_allocation_box().y1 : null;
        }
        this._renderAll();
    }

    // Closing a box ends its session, and the task in it.
    _closeBox(box, animate = true) {
        const at = this._boxes.indexOf(box);
        if (at < 0)
            return;
        if (this._boxes.length === 1) {
            this._endAll(animate);
            return;
        }
        const wasFront = box === this._front;
        if (wasFront) {
            this._letGoOfSpace();
            this._clearPeek();
        } else {
            this._pinFront();
        }
        this._boxes.splice(at, 1);
        this._forget(box);
        if (!wasFront) {
            this._renderAll();
            return;
        }
        const left = this._boxes.filter(b => b.started);
        if (!left.length) { // only things Mouse Agent said by itself: it goes on saying them, with no box
            const text = this._boxes[0].text;
            const locked = this._locked;
            this._endAll(false);
            if (!locked)
                this._appear(text, 'calm', NOTICE_SECONDS);
            return;
        }
        this._front = null;
        const next = this._readyBox();
        this._setFront(next ?? left.sort((a, b) => b.usedAt - a.usedAt)[0]);
        if (next && this._grab) {
            this._focusFront();
        } else {
            // Nothing left to write in. Not the next running task under the same Esc key.
            this._popModal();
            this._setAway(true);
        }
        this._syncMood();
        this._syncLayout();
    }

    // Everything of a box that was taken out of the stack.
    _forget(box) {
        this._disarm(box);
        if (this._voiceBox === box)
            this._voiceBox = null;
        if (this._wordsBox === box)
            this._hush();
        if (this._asideBox === box)
            this._hideAside();
        box.actor.destroy();
        if (box.started)
            this._dbus?.emit_signal('SessionEnded', new GLib.Variant('(i)', [box.id]));
    }

    _endAll(animate = true) {
        if (!this._active)
            return;
        this._cancelSpace();
        this._clearPeek();
        this._popModal();
        this._active = false;
        this._restoreLayout();
        this._endDrag();
        this._endPet(animate);
        this._hush();
        this._hideAside();
        this._stopFollowing();
        const [boxes, stack] = [this._boxes, this._stack];
        this._boxes = [];
        this._front = this._voiceBox = null;
        for (const box of boxes) {
            this._disarm(box);
            if (box.started)
                this._dbus?.emit_signal('SessionEnded', new GLib.Variant('(i)', [box.id]));
        }
        for (const actor of [this._ring, stack]) {
            if (animate && actor.opacity > 0) {
                actor.reactive = false;
                fade(actor, false, () => actor.destroy(), actor === this._ring ? [0.5, 0.5] : [0, 0]);
            } else {
                actor.destroy();
            }
        }
        this._ring = this._stack = this._sessionOrb = null;
    }

    // ---- what Mouse Agent says by itself, in a box of its own ------------------------------

    // Above the open box, or beside the waiting orb. It closes by itself unless it is answered.
    _addNotice(text, seconds) {
        const old = this._boxes.find(b => !b.started);
        if (old)
            this._closeBox(old); // one at a time; the new one is what matters now
        if (this._boxes.length >= MAX_BOXES) {
            this._say(text, seconds, null);
            return null;
        }
        const box = this._makeBox(text);
        this._addBox(box);
        this._arm(box, seconds);
        if (this._away)
            this._showAside(box);
        return box;
    }

    _hasDraft(box) {
        return box.entry.get_text().trim() !== '';
    }

    _arm(box, seconds) {
        this._disarm(box);
        box.expiry = GLib.timeout_add_seconds(GLib.PRIORITY_DEFAULT, Math.max(3, seconds), () => {
            box.expiry = 0;
            const open = box === this._front && !this._away;
            if (open || box.actor.hover || this._aside?.hover && this._asideBox === box)
                this._arm(box, 3); // it is being read
            else if (!this._hasDraft(box))
                this._closeBox(box);
            return GLib.SOURCE_REMOVE;
        });
    }

    _disarm(box) {
        if (box.expiry)
            GLib.source_remove(box.expiry);
        box.expiry = 0;
    }

    // Opened and left again without a word: it goes, like one never opened.
    _armUnanswered(box) {
        if (!box.answered)
            this._arm(box, NOTICE_SECONDS);
    }

    // Its words beside the waiting orb, next to a reply that may be above it.
    _showAside(box) {
        this._hideAside();
        this._asideBox = box;
        this._aside = this._wordsLabel(box.text);
        this._aside.track_hover = true;
        this._aside.connect('button-press-event', () => this._onPetClicked(box));
        Main.uiGroup.add_child(this._aside);
        this._placeAside();
        fade(this._aside, true, null, [0, 1]);
    }

    _hideAside() {
        const aside = this._aside;
        this._aside = this._asideBox = null;
        if (aside) {
            aside.reactive = false;
            fade(aside, false, () => aside.destroy(), [0, 1]);
        }
    }

    _placeAside() {
        const [ox, oy] = this._orbPos ?? global.get_pointer();
        const [, w] = this._aside.get_preferred_width(-1);
        const [, h] = this._aside.get_preferred_height(w);
        const m = this._petMonitor();
        let [left, right] = [ox - 16, ox + ORB_SIZE + 16]; // clear of its glow
        if (this._words) { // and of the words above it
            left = Math.min(left, this._words.x - 8);
            right = Math.max(right, this._words.x + this._words.width + 8);
        }
        const x = right + w + 8 <= m.x + m.width ? right : Math.max(m.x + 8, left - w);
        this._aside.set_position(Math.round(x), Math.round(Math.max(m.y + 8, oy + ORB_SIZE - h)));
        Main.uiGroup.set_child_above_sibling(this._aside, null);
    }

    // ---- keys -----------------------------------------------------------------------

    // Everything while the stack has the keyboard comes through here first, before the entry or
    // the input method (IBus) sees it; otherwise the input method types a held space and the
    // hold is never seen.
    _onCaptured(event) {
        const type = event.type();
        if ((type === Clutter.EventType.BUTTON_PRESS || type === Clutter.EventType.SCROLL) &&
                this._grab && !this._insideStack(event)) {
            this._releaseToUser(type === Clutter.EventType.BUTTON_PRESS ? event.get_button() : 0);
            return Clutter.EVENT_STOP;
        }
        if (type !== Clutter.EventType.KEY_PRESS && type !== Clutter.EventType.KEY_RELEASE)
            return Clutter.EVENT_PROPAGATE;
        const key = event.get_key_symbol();
        const mods = event.get_state() & TYPING_MODIFIERS;
        if (type === Clutter.EventType.KEY_PRESS) {
            if ((key === Clutter.KEY_Tab || key === Clutter.KEY_ISO_Left_Tab) &&
                    mods & Clutter.ModifierType.CONTROL_MASK) {
                this._cycleBox(key === Clutter.KEY_Tab && !(mods & Clutter.ModifierType.SHIFT_MASK) ? 1 : -1);
                return Clutter.EVENT_STOP;
            }
            if (key === Clutter.KEY_Escape && this._front.state === 'working') {
                this._closeBox(this._front);
                return Clutter.EVENT_STOP;
            }
        }
        if (this._front.state !== 'prompt' || !this._front.entry.visible)
            return Clutter.EVENT_PROPAGATE;
        const isSpace = this._isSpace(event);
        if (VOICE_DEBUG && isSpace)
            console.log(`mouse-agent: space ${type === Clutter.EventType.KEY_PRESS ? 'press' : 'release'} ` +
                `sym=${key} code=${event.get_key_code()} ` +
                `state=${event.get_state()} flags=${event.get_flags()} space=${this._space}`);
        if (type === Clutter.EventType.KEY_RELEASE) {
            if (!isSpace || this._space === null)
                return Clutter.EVENT_PROPAGATE;
            if (this._space === 'pending')
                this._typeSpace();
            else if (this._space === 'recording')
                this._stopVoice();
            this._space = null;
            return Clutter.EVENT_STOP;
        }
        if (isSpace && this._space === 'recording')
            return Clutter.EVENT_STOP; // repeats, with Ctrl down or not
        if (isSpace && this._space === null && mods === Clutter.ModifierType.CONTROL_MASK) {
            this._space = 'recording'; // the key that calls the orb; it types nothing, so at once
            this._startVoice();
            return Clutter.EVENT_STOP;
        }
        if (isSpace && !mods) {
            // Typed on release unless held. Repeats of a held key arrive as more presses.
            if (this._space === null) {
                this._space = 'pending';
                this._spaceTimer = GLib.timeout_add(GLib.PRIORITY_DEFAULT, this._settings.get_int('hold-ms'), () => {
                    this._spaceTimer = 0;
                    this._space = 'recording';
                    this._startVoice();
                    return GLib.SOURCE_REMOVE;
                });
            }
            return Clutter.EVENT_STOP;
        }
        if (this._space === 'pending') {
            // Fast typing: the next key came before space was let go; keep the order.
            this._typeSpace();
            this._space = 'typed';
        }
        return Clutter.EVENT_PROPAGATE;
    }

    _onEntryKey(box, event) {
        const key = event.get_key_symbol();
        if (key === Clutter.KEY_Return || key === Clutter.KEY_KP_Enter) {
            if (event.get_state() & Clutter.ModifierType.SHIFT_MASK)
                return Clutter.EVENT_PROPAGATE; // inserts '\n'
            this._submit(box);
            return Clutter.EVENT_STOP;
        }
        if (key === Clutter.KEY_Escape) {
            if (box.offer !== null)
                this._answerOffer(box, false);
            else if (box.confirming)
                this._answerConfirm(box, false); // Esc once more closes the box
            else
                this._closeBox(box);
            return Clutter.EVENT_STOP;
        }
        if ((key === Clutter.KEY_Page_Up || key === Clutter.KEY_Page_Down) &&
                scrollBox(box, key === Clutter.KEY_Page_Down ? 1 : -1))
            return Clutter.EVENT_STOP;
        if (key === Clutter.KEY_Tab || key === Clutter.KEY_ISO_Left_Tab) {
            if (box.confirming) // the model can't change now
                return Clutter.EVENT_STOP;
            this._cycleModel(box, key === Clutter.KEY_Tab ? 1 : -1);
            return Clutter.EVENT_STOP;
        }
        return Clutter.EVENT_PROPAGATE;
    }

    // By keysym, or by the physical key (evdev 57 + 8) when the layout or input method maps it
    // to something else.
    _isSpace(event) {
        return event.get_key_symbol() === Clutter.KEY_space || event.get_key_code() === 65;
    }

    _typeSpace() {
        if (this._spaceTimer) {
            GLib.source_remove(this._spaceTimer);
            this._spaceTimer = 0;
        }
        const ct = this._front.entry.clutter_text;
        ct.delete_selection();
        ct.insert_unichar(' ');
    }

    // Ctrl+Tab / Ctrl+Shift+Tab: the next or previous box.
    _cycleBox(step) {
        if (this._boxes.length < 2)
            return;
        const i = this._boxes.indexOf(this._front);
        this._setFront(this._boxes[(i + step + this._boxes.length) % this._boxes.length]);
        this._focusFront();
        if (this._front.state !== 'working')
            return;
        // A running task is only looked at. The keyboard stays here a moment, for the next
        // Ctrl+Tab or an Esc; longer, and the tasks would be kept from the mouse and keyboard.
        this._peek = GLib.timeout_add(GLib.PRIORITY_DEFAULT, PEEK_MS, () => {
            this._peek = 0;
            this._called = true;
            this._popModal();
            return GLib.SOURCE_REMOVE;
        });
    }

    _clearPeek() {
        if (this._peek)
            GLib.source_remove(this._peek);
        this._peek = 0;
    }

    // A click on a box in the stack.
    _activate(box) {
        this._setFront(box);
        if (box.state === 'prompt') {
            this._reclaim();
        } else {
            this._popModal();
            this._open();
        }
    }

    // ---- voice ------------------------------------------------------------------------

    // The daemon records while space is held, then sends the text back with VoiceResult.
    _startVoice() {
        const box = this._voiceBox = this._front;
        box.voiceMessage = box.text;
        this._calledToTalk = false; // this recording began with Ctrl+Space in another app
        this._sessionOrb.setMood('listening');
        this._setText(box, '🎤 …');
        this._dbus.emit_signal('VoiceStart', new GLib.Variant('(i)', [box.id]));
    }

    _stopVoice() {
        this._sessionOrb.setMood('thinking');
        if (this._voiceBox)
            this._setText(this._voiceBox, '🎤 ⋯');
        this._dbus.emit_signal('VoiceStop', null);
    }

    // Space let go from here on is not seen, so a recording would never end.
    _letGoOfSpace() {
        if (this._space === 'recording')
            this._stopVoice();
        this._cancelSpace();
    }

    _cancelSpace() {
        if (this._spaceTimer)
            GLib.source_remove(this._spaceTimer);
        this._spaceTimer = 0;
        this._space = null;
    }

    _heard(box, text, error, send) {
        this._syncMood();
        const called = this._calledToTalk;
        this._calledToTalk = false;
        if (box.state !== 'prompt')
            return;
        if (called && !text) {
            // Nothing was said: perhaps the key was meant for the app. Back to it.
            this._setText(box, box.voiceMessage ?? '');
            if (this._grab && this._front === box)
                this._releaseToUser(0);
            if (this._away && !this._waitingBox())
                this._say(`🎤 ${error}`, 6, box);
            return;
        }
        this._setText(box, error ? `🎤 ${error}` : box.voiceMessage ?? '');
        if (!text)
            return;
        const current = box.entry.get_text();
        const gap = current && !/\s$/.test(current) ? ' ' : '';
        box.entry.set_text(current + gap + text);
        box.entry.clutter_text.set_cursor_position(-1);
        if (send)
            this._submit(box);
        else
            this._render(box);
    }

    // ---- what a box shows ---------------------------------------------------------------

    // Tab / Shift+Tab: the next or previous model. The daemon confirms with SetModels.
    _cycleModel(box, step) {
        if (box.state !== 'prompt' || this._models.length < 2)
            return;
        const i = Math.max(0, this._models.indexOf(box.model));
        box.usage = {text: '', high: false}; // the daemon sends the new model's
        box.model = this._model = this._models[(i + step + this._models.length) % this._models.length];
        this._render(box);
        this._dbus.emit_signal('SetModel', new GLib.Variant('(is)', [box.id, box.model]));
    }

    _setText(box, text) {
        box.text = text;
        this._render(box);
    }

    _renderAll() {
        this._boxes.forEach(box => this._draw(box));
        this._place();
    }

    _render(box) {
        this._draw(box);
        this._place();
    }

    _working(except = null) {
        return this._boxes.some(b => b !== except && b.state === 'working');
    }

    _syncMood() {
        this._sessionOrb?.setMood(this._working() ? 'thinking' : 'idle');
    }

    // ---- replies and questions ------------------------------------------------------------

    // The reply, or a question before a command runs (box.confirming).
    _showPrompt(box, message) {
        if (this._locked) {
            box.pendingPrompt = message;
            return;
        }
        const mayGrab = this._userMovedAt <= box.submittedAt;
        this._endOffer(box);
        box.state = 'prompt';
        box.text = message;
        box.entry.set_text('');
        this._syncMood();
        this._syncLayout();
        // A question stays up until it is answered; the rest, long enough to be read.
        this._present(box, mayGrab, this._promptWords(box), box.confirming ? 0 : Math.min(90, 6 + message.length / 14));
    }

    _finish(box, message, output) {
        box.confirming = false;
        box.command = '';
        box.log = [];
        setOutput(box, output);
        this._showPrompt(box, message);
    }

    // Before a command runs.
    _ask(box, question, command) {
        box.confirming = true;
        box.command = command;
        this._showPrompt(box, question);
    }

    // The same above the orb, where there are no buttons and no room for an output.
    _promptWords(box) {
        const more = box.confirming ? _('(برای جواب، روی من کلیک کن)')
            : box.output ? _('(برای دیدن خروجی، روی من کلیک کن)') : null;
        return more ? `${box.text}\n${more}` : box.text;
    }

    // Shows a box that has something for the user, taking the keyboard only when they have been
    // waiting for it. When they are busy elsewhere the orb says it where it is instead.
    _present(box, mayGrab, words, seconds) {
        box.fresh = box !== this._front;
        this._render(box);
        if (this._grab) { // the user is writing, here or in another box
            if (box === this._front) {
                this._clearPeek();
                this._focusFront();
            }
            return;
        }
        // Never while another task may need the keyboard: it would wait for this box to be left.
        if (mayGrab && !this._working(box)) {
            this._setFront(box);
            this._reclaim();
            return;
        }
        // Beside the pointer, as the open session, but without the keyboard: the user may be
        // writing somewhere else. A click on it gives it the keyboard. Over a film or a game it
        // waits with the orb instead.
        if (!global.display.focus_window?.is_fullscreen()) {
            this._setFront(box);
            this._showBeside(box, words, seconds);
            return;
        }
        const front = this._front;
        if (!this._away && front !== box && front.state === 'working') // the stack is being watched
            return;
        if (front !== box && front.offer === null && !front.confirming && !this._hasDraft(front))
            this._setFront(box); // the orb stands for the latest one
        this._setAway(true);
        this._say(words, seconds, box);
    }

    // The stack comes to the pointer with box open, and stays while the pointer is near.
    // When the pointer goes away before it was clicked, the orb keeps saying it.
    _showBeside(box, words, seconds) {
        this._hush();
        this._hideAside();
        const wasAway = this._away;
        this._setAway(false);
        this._called = true;
        if (!wasAway) { // already beside the pointer: it moves to where the pointer is now
            this._anchor = null;
            this._place();
        }
        box.beside = {words, until: seconds > 0 ? now() + seconds * 1e6 : 0};
    }

    _showOffer(box, question) {
        this._endOffer(box);
        if (this._locked) {
            box.pendingOffer = question || null;
            return;
        }
        if (!question)
            return;
        const mayGrab = this._userMovedAt <= box.submittedAt && box.state === 'working';
        if (box.state === 'working') { // the box can be used, but only to answer
            box.offerStopsTask = true;
            box.state = 'prompt';
            box.text = '';
            this._syncMood();
            this._syncLayout();
        }
        box.offer = question;
        this._present(box, mayGrab, this._offerWords(box), 0);
    }

    // Above the orb, with the reply that may still be there being read; a click opens the box
    // with the buttons.
    _offerWords(box) {
        const reply = this._wordsBox === box ? this._words?.text : '';
        return `${box.offer}\n${_('(برای جواب، روی من کلیک کن)')}${reply ? `\n\n${reply}` : ''}`;
    }

    // Puts the question away, answered or not.
    _endOffer(box) {
        if (box.offer === null)
            return;
        box.offer = null;
        box.offerStopsTask = false;
        if (this._wordsBox === box)
            this._hush();
        this._render(box);
    }

    _answerOffer(box, yes) {
        if (box.offer === null)
            return;
        const stoppedTask = box.offerStopsTask;
        this._endOffer(box);
        if (stoppedTask)
            this._startWorking(box, yes ? _('↳ بله، محلی') : _('↳ نه'));
        else if (this._grab)
            this._focusFront();
        this._dbus.emit_signal('OfferAnswer', new GLib.Variant('(ib)', [box.id, yes]));
    }

    _waitingBox() {
        return this._boxes.find(b => b.offer !== null || b.confirming && b.state === 'prompt') ?? null;
    }

    // A question that still waits for an answer, said again once the orb is silent.
    _sayWaiting() {
        const box = this._away && !this._locked ? this._waitingBox() : null;
        if (box)
            this._say(box.offer !== null ? this._offerWords(box) : this._promptWords(box), 0, box);
    }

    // As if it were written in the box, which the service reads as the answer.
    _answerConfirm(box, yes) {
        if (!box.confirming || box.state !== 'prompt')
            return;
        box.entry.set_text(yes ? _('آره') : _('نه'));
        this._submit(box);
    }

    _submit(box) {
        const text = box.entry.get_text().trim();
        if (!text) {
            this._answerOffer(box, true); // Enter in an empty box, if there is a question; else nothing
            return;
        }
        if (box.offer !== null && YES.test(text)) {
            box.entry.set_text('');
            this._answerOffer(box, true);
            return;
        }
        if (box.offer !== null && (NO.test(text) || box.offerStopsTask)) {
            // A task waits for this answer and can't take a command now: anything else is a no,
            // and what was written stays in the entry for when it is done.
            if (!box.offerStopsTask || NO.test(text))
                box.entry.set_text('');
            this._answerOffer(box, false);
            return;
        }
        if (!this._agentOwner) {
            this._setText(box, '⚠ Agent service is not running.\nsystemctl --user start mouse-agent');
            return;
        }
        if (box.offer !== null) { // writing on instead is a no
            this._endOffer(box);
            this._dbus.emit_signal('OfferAnswer', new GLib.Variant('(ib)', [box.id, false]));
        }
        // An answer to "shall I run this?" carries on the same task, and its log.
        if (!box.confirming) {
            box.task = text;
            box.log = [];
        }
        box.answered = true;
        const line = box.confirming ? `↳ ${text}` : null;
        box.confirming = false;
        box.entry.set_text('');
        this._startWorking(box, line);
        this._dbus.emit_signal('Command', new GLib.Variant('(is)', [box.id, text]));
    }

    // The box shows the task and its steps from here on. line: one more step.
    _startWorking(box, line) {
        if (box === this._front)
            this._popModal();
        if (this._wordsBox === box)
            this._hush();
        box.state = 'working';
        box.beside = null;
        box.command = '';
        setOutput(box, '');
        box.submittedAt = now();
        if (line)
            box.log.push(line);
        this._syncMood();
        this._syncLayout();
        this._render(box);
    }

    // ---- the keyboard -----------------------------------------------------------------------

    // Opens the stack beside the pointer with the keyboard in the open box.
    _reclaim() {
        if (this._front)
            this._front.beside = null; // it is being looked at
        this._hush();
        this._setAway(false);
        if (!this._grab) {
            this._prevFocus = global.display.focus_window;
            this._grab = Main.pushModal(this._stack, {actionMode: Shell.ActionMode.POPUP});
        }
        this._syncLayout();
        this._focusFront();
    }

    _focusFront() {
        const box = this._front;
        if (box.entry.visible)
            box.entry.grab_key_focus();
        else
            this._stack.grab_key_focus();
    }

    // Mutter drops virtual keyvals the current layout doesn't have. On a Persian layout that
    // is every Latin letter, including the v of the ctrl+v that pastes non-ASCII text. So tasks
    // run on the Latin one, except while the user is writing in a box.
    _syncLayout() {
        if (!this._working() || this._grab) {
            this._restoreLayout();
            return;
        }
        const manager = getInputSourceManager();
        const latin = Object.values(manager.inputSources)
            .find(source => source.type === 'xkb' && source.id.split('+')[0] === 'us');
        if (!latin || latin === manager.currentSource)
            return;
        this._userSource = manager.currentSource;
        latin.activate(false);
    }

    _restoreLayout() {
        this._userSource?.activate(false);
        this._userSource = null;
    }

    _popModal() {
        if (!this._grab)
            return;
        this._clearPeek();
        Main.popModal(this._grab);
        this._grab = null;
        this._syncLayout();
        if (this._locked) {
            // The lock screen has the keyboard now: its password field must keep it.
            const focus = global.stage.get_key_focus();
            if (focus && this._stack.contains(focus))
                global.stage.set_key_focus(null);
            this._prevFocus = null;
            return;
        }
        // Otherwise the shell keeps key focus on the hidden entry and the next click on a
        // window is spent taking focus back instead of reaching the app.
        global.stage.set_key_focus(null);
        // Another task may have opened a window meanwhile; then that one keeps the focus.
        const window = global.display.focus_window ?? this._prevFocus;
        if (window && !window.is_override_redirect?.())
            window.activate(global.get_current_time());
        this._prevFocus = null;
    }

    // ---- put away, and called back ------------------------------------------------------------

    _setAway(away) {
        const front = this._front;
        const going = away && !this._away && front;
        if (going)
            this._armUnanswered(front);
        this._away = away;
        if (away)
            this._called = false;
        else
            this._hideAside();
        this._syncStack();
        // What came beside the pointer and wasn't looked at goes on above the orb.
        const beside = front?.beside;
        if (going && beside && this._boxes.includes(front)) {
            front.beside = null;
            const left = beside.until ? Math.round((beside.until - now()) / 1e6) : 0;
            if (!beside.until || left > 2)
                this._say(beside.words, left, front);
        }
    }

    // The boxes are shown beside the pointer, or not at all while the orb is a pet.
    _syncStack() {
        if (!this._away) {
            this._endDrag();
            this._endPet();
        }
        const visible = !this._locked && !this._away;
        if (visible === this._stack.visible)
            return;
        this._stack.visible = visible;
        this._stack.remove_all_transitions();
        this._stack.set_scale(1, 1);
        this._stack.opacity = 255;
        this._stackHidden = false;
        this._anchor = null;
        if (visible)
            this._place();
    }

    // Opens the stack: to write, or only to look at the tasks that run.
    _open() {
        if (this._front.state === 'prompt') {
            this._reclaim();
            return;
        }
        this._hush();
        this._setAway(false);
        this._called = true;
    }

    // Left button down on the orb or its words: a click if it comes up in place, else a drag.
    _onPetPressed(event, box) {
        if (!this._away || this._drag)
            return Clutter.EVENT_PROPAGATE;
        if (event.get_button() !== Clutter.BUTTON_PRIMARY)
            return this._onPetClicked(box);
        const [x, y] = event.get_coords();
        // The orb gets the motion and the release wherever the pointer goes.
        this._drag = {grab: global.stage.grab(this._ring), at: now(), x, y, dx: x - this._orbPos[0], moved: false, box};
        return Clutter.EVENT_STOP;
    }

    _endDrag() {
        const drag = this._drag;
        this._drag = null;
        drag?.grab.dismiss();
    }

    // Called: the boxes open beside the pointer, and the orb comes along. box: whose words
    // were clicked; on the orb itself, whose words are above it.
    _onPetClicked(box) {
        if (!this._away)
            return Clutter.EVENT_PROPAGATE;
        box ??= this._wordsBox;
        if (box && this._boxes.includes(box))
            this._setFront(box);
        this._open();
        return Clutter.EVENT_STOP;
    }

    _canCall() {
        return this._active && this._away && !this._locked && !this._grab && !!this._agentOwner &&
            !!this._readyBox() && !global.display.focus_window?.is_fullscreen();
    }

    // The orb comes to the pointer with its boxes and listens until space is let go.
    _callToTalk() {
        const box = this._readyBox();
        if (!box)
            return;
        this._setFront(box);
        this._reclaim();
        if (!box.entry.visible) // a question with buttons comes first
            return;
        this._space = 'recording'; // its release now reaches the box
        this._startVoice();
        this._calledToTalk = true;
    }

    // Where the orb belongs now while it waits.
    _petStep(px, py) {
        const drag = this._drag;
        this._pet ??= new Pet(this._looks, this._sessionOrb, ORB_SIZE, this._orbPos?.[0] ?? px);
        if (drag && !drag.moved && Math.hypot(px - drag.x, py - drag.y) > St.Settings.get().drag_threshold)
            drag.moved = true;
        return this._pet.step(px, py, {
            held: drag?.moved ? drag.dx : null,
            still: !!(drag || this._words || this._aside),
            busy: this._working(),
        });
    }

    _endPet(animate = true) {
        this._pet?.stop(animate);
        this._pet = null;
    }

    // Words above the orb, where it is. seconds 0: until it is called.
    // box: whose words they are; a click on them opens it.
    _say(text, seconds, box) {
        this._hush();
        text = text.trim();
        if (!text || this._locked || !this._ring)
            return;
        this._words = this._wordsLabel(text);
        this._wordsBox = box;
        this._words.connect('button-press-event', (_, event) => this._onPetPressed(event, box));
        Main.uiGroup.add_child(this._words);
        this._placeWords();
        fade(this._words, true, null, [0.5, 1]);
        if (seconds > 0) {
            this._wordsTimeout = GLib.timeout_add(GLib.PRIORITY_DEFAULT, seconds * 1000, () => {
                this._wordsTimeout = 0;
                this._hush();
                this._sayWaiting();
                return GLib.SOURCE_REMOVE;
            });
        }
    }

    _wordsLabel(text) {
        const chars = [...text.trim()];
        const label = new St.Label({
            style_class: 'agent-words', reactive: true, opacity: 0,
            text: chars.length > PET_WORDS
                ? `${chars.slice(0, PET_WORDS).join('').replace(/\s+\S*$/, '')} …\n${_('(بقیه‌اش: روی من کلیک کن)')}` : chars.join(''),
        });
        const ct = label.clutter_text;
        ct.line_wrap = true;
        ct.line_wrap_mode = Pango.WrapMode.WORD_CHAR;
        ct.ellipsize = Pango.EllipsizeMode.NONE;
        alignTo(label, text);
        return label;
    }

    _petMonitor() {
        return Main.layoutManager.monitors[this._pet?.monitor ?? global.display.get_current_monitor()] ??
            Main.layoutManager.primaryMonitor;
    }

    _placeWords() {
        const [ox, oy] = this._orbPos ?? global.get_pointer();
        const [, w] = this._words.get_preferred_width(-1);
        const [, h] = this._words.get_preferred_height(w);
        const m = this._petMonitor();
        const x = Math.max(m.x + 8, Math.min(ox + (ORB_SIZE - w) / 2, m.x + m.width - w - 8));
        // Clear of its glow and hops.
        const y = oy - h - 22 >= m.y + 8 ? oy - h - 22 : oy + ORB_SIZE + 12;
        this._words.set_position(Math.round(x), Math.round(y));
        Main.uiGroup.set_child_above_sibling(this._words, null);
    }

    _hush() {
        if (this._wordsTimeout)
            GLib.source_remove(this._wordsTimeout);
        this._wordsTimeout = 0;
        const words = this._words;
        this._words = this._wordsBox = null;
        if (words) {
            words.reactive = false;
            fade(words, false, () => words.destroy(), [0.5, 1]);
        }
    }

    // The agent is about to use the pointer: what it clicks may be under the orb or its words.
    _letThrough() {
        this._endDrag();
        this._agentActedAt = now();
        this._syncReactive();
    }

    _syncReactive() {
        const free = now() - this._agentActedAt > AGENT_HOLD;
        this._ring.reactive = this._away && free;
        for (const label of [this._words, this._aside]) {
            if (label)
                label.reactive = this._away && free;
        }
        // Nor may it press a folded box, or the cross on one.
        const open = free || !!this._grab;
        if (open === this._stack.reactive)
            return;
        this._stack.reactive = open;
        for (const box of this._boxes)
            box.actor.reactive = box.close.reactive = open;
    }

    // Over one of the boxes; the gaps between them belong to what is below.
    _insideStack(event) {
        const [ex, ey] = event.get_coords();
        return this._boxes.some(({actor}) => {
            const [bx, by] = actor.get_transformed_position();
            const [bw, bh] = actor.get_transformed_size();
            return ex >= bx && ey >= by && ex <= bx + bw && ey <= by + bh;
        });
    }

    // A click outside the boxes: the user wants their mouse. Let go, and pass the click on.
    _releaseToUser(button) {
        this._letGoOfSpace();
        this._popModal();
        this._setAway(true);
        this._letThrough(); // the click passed on, and the user's next ones, while the orb leaves
        this._sayWaiting();
        if (button) {
            // Once the user's own button is up: Mutter drops a press of a button already held.
            const held = Clutter.ModifierType.BUTTON1_MASK | Clutter.ModifierType.BUTTON2_MASK |
                Clutter.ModifierType.BUTTON3_MASK;
            let tries = 0;
            GLib.timeout_add(GLib.PRIORITY_DEFAULT, 10, () => {
                if (global.get_pointer()[2] & held && ++tries < 60)
                    return GLib.SOURCE_CONTINUE;
                this._pointer?.notify_button(now(), button, Clutter.ButtonState.PRESSED);
                this._pointer?.notify_button(now(), button, Clutter.ButtonState.RELEASED);
                return GLib.SOURCE_REMOVE;
            });
        }
    }

    _startFollowing() {
        this._followId ||= GLib.timeout_add(GLib.PRIORITY_DEFAULT, 16, () => {
            this._follow();
            return GLib.SOURCE_CONTINUE;
        });
    }

    _stopFollowing() {
        if (this._followId)
            GLib.source_remove(this._followId);
        this._followId = 0;
    }

    _follow() {
        const [x, y, buttons] = global.get_pointer();
        // A release that never reached the orb must not leave it holding the mouse.
        if (this._drag && !(buttons & Clutter.ModifierType.BUTTON1_MASK) && now() - this._drag.at > 200_000)
            this._endDrag();
        // Beside the pointer; behind it while the agent drives it. The pointer must stay visible:
        // while it is hidden, Mutter (seen in 51) gives windows no clicks or scrolling.
        const driving = this._working() && !this._grab && now() - this._agentMovedAt < AGENT_HOLD && !this._locked;
        const half = ORB_SIZE / 2;
        const pet = this._away;
        if (driving)
            this._pet?.stop();
        const still = this._isStill() && this._anchor;
        const [bx, by] = still ? [this._anchor.x, this._anchor.y] : [x, y];
        const target = driving ? [x - half, y - half]
            : pet ? this._petStep(x, y)
                : [bx + (this._orbLeft ? -ORB_SIZE - ORB_BESIDE : ORB_BESIDE), by - ORB_SIZE - ORB_BESIDE / 2];
        const k = driving ? 0.75 : pet ? this._pet.exact ? 1 : 0.1 : 0.35;
        this._orbPos = this._orbPos
            ? [this._orbPos[0] + (target[0] - this._orbPos[0]) * k, this._orbPos[1] + (target[1] - this._orbPos[1]) * k]
            : target;
        if (pet && this._drag?.moved)
            this._orbPos[0] = target[0]; // in the user's hand it doesn't lag
        this._ring.set_position(Math.round(this._orbPos[0]), Math.round(this._orbPos[1]));
        Main.uiGroup.set_child_above_sibling(this._ring, null);
        this._pet?.raise(this._ring);
        if (this._words)
            this._placeWords();
        if (this._aside)
            this._placeAside();
        this._syncReactive();
        // Not over a film or a game, unless it has something to say.
        this._ring.visible = !this._locked && !(pet && !driving && !this._words && !this._aside && !this._drag && this._pet &&
            global.display.get_monitor_in_fullscreen(this._pet.monitor));

        // The user moving the pointer hides the boxes; they come back where the pointer stops.
        // Several stay while the pointer is near, so it can reach them. With only tasks running the user has gone
        // on, and the orb waits at the bottom.
        const last = this._lastPointer;
        this._lastPointer = [x, y];
        if (last && (x !== last[0] || y !== last[1]))
            this._pointerMovedAt = now();
        if (!this._restPointer || now() - this._agentMovedAt <= AGENT_MOVE ||
                now() - this._pointerMovedAt > USER_REST)
            this._restPointer = [x, y];
        const far = this._working() ? USER_MOVE_WORKING : USER_MOVE;
        const moved = Math.hypot(x - this._restPointer[0], y - this._restPointer[1]) > far;
        if (moved)
            this._restPointer = [x, y];
        // A result not yet clicked stays beside the pointer wherever it goes: it waits while the
        // pointer comes near to click it, and trails it when it goes further. A click anywhere
        // else lets it go to the orb.
        const pressed = buttons & (Clutter.ModifierType.BUTTON1_MASK | Clutter.ModifierType.BUTTON2_MASK |
            Clutter.ModifierType.BUTTON3_MASK);
        const newPress = pressed && !this._pressedBefore;
        this._pressedBefore = !!pressed;
        if (!this._away && !this._grab && !this._locked && this._front?.beside) {
            if (newPress && !this._onStack(x, y) && !this._onOrb(x, y)) {
                this._front.beside = null;
                this._setAway(true);
                return;
            }
            if (!this._nearStack(x, y) && now() - this._agentMovedAt > AGENT_MOVE) {
                this._anchor = null;
                this._place();
            }
            return;
        }
        if (moved && !this._away && now() - this._agentMovedAt > AGENT_MOVE) {
            this._userMovedAt = now();
            if (!this._grab) {
                if (!(this._called || this._boxes.length > 1) || !this._nearStack(x, y))
                    this._setAway(true);
                return;
            }
            if (!this._stackHidden && (!this._isStill() ||
                    this._front.offer === null && !this._nearStack(x, y))) {
                this._stackHidden = true;
                fade(this._stack, false); // not hide(): that would take key focus from the prompt
            }
        }
        if (this._stackHidden) {
            if (now() - this._userMovedAt < USER_STILL)
                return;
            this._stackHidden = false;
            this._anchor = null;
            this._place();
            fade(this._stack, true);
            return;
        }
        // The prompt stays put while the user types; status boxes trail the agent's pointer.
        if (!this._away && !this._grab && !this._isStill())
            this._place();
    }

    _onStack(x, y) {
        const {x: sx, y: sy, width, height} = this._stack;
        return this._stack.visible && x >= sx && x <= sx + width && y >= sy && y <= sy + height;
    }

    _onOrb(x, y) {
        const {x: rx, y: ry, width, height} = this._ring;
        return this._ring.visible && x >= rx && x <= rx + width && y >= ry && y <= ry + height;
    }

    _nearStack(x, y) {
        const {x: sx, y: sy, width, height} = this._stack;
        return Math.hypot(Math.max(sx - x, 0, x - sx - width), Math.max(sy - y, 0, y - sy - height)) < NEAR;
    }

    // With several boxes, or one with buttons or an output to scroll, the stack stays where it is so the
    // pointer can reach them; several follow it once it goes away from them (see _follow). Not while the agent is using the pointer.
    _isStill() {
        if (this._stackHidden || !this._grab && now() - this._agentMovedAt < AGENT_HOLD)
            return false;
        return this._boxes.length > 1 || this._called || this._front.offer !== null ||
            this._front.state === 'prompt' && (this._front.confirming || this._front.output !== '');
    }

    // The open box keeps its place on the screen when the boxes around it change.
    _pinFront() {
        const actor = this._front?.actor;
        if (actor && this._anchor && this._stack.visible && actor.has_allocation())
            this._anchor.top = this._stack.y + actor.get_allocation_box().y1;
    }

    _place() {
        if (!this._front || this._away || this._locked)
            return;
        if (!this._anchor || !this._isStill()) {
            const [x, y] = global.get_pointer();
            this._anchor = {x, y, monitor: global.display.get_current_monitor(), top: null};
        }
        const {x: px, y: py, monitor} = this._anchor;
        const m = Main.layoutManager.monitors[monitor] ?? Main.layoutManager.primaryMonitor;
        const [, w] = this._stack.get_preferred_width(-1);
        const [, h] = this._stack.get_preferred_height(w);
        const many = this._boxes.length > 1;
        // Beside the pointer. Several are taller than the room below it, so never under it.
        const right = px + 20 + w + 8 <= m.x + m.width;
        const left = many && !right && px - 20 - w >= m.x;
        const x = left ? px - 20 - w : Math.min(px + 20, m.x + m.width - w - 8);
        this._orbLeft = many && !left;
        const heights = this._boxes.map(({actor}) => actor.get_preferred_height(w)[1]);
        const at = this._boxes.indexOf(this._front);
        const above = heights.slice(0, at).reduce((sum, n) => sum + n + STACK_GAP, 0);
        // With no room below the pointer, above the orb rather than under it.
        const below = py + 20 + heights[at] + 8 <= m.y + m.height;
        const top = this._anchor.top ?? (below ? py + 20 : py - ORB_SIZE - ORB_BESIDE / 2 - heights[at] - 14);
        const y = many ? Math.min(top - above, m.y + m.height - h - 8) : top;
        this._stack.set_position(Math.round(Math.max(m.x, x)), Math.round(Math.max(m.y + (many ? 8 : 0), y)));
        Main.uiGroup.set_child_above_sibling(this._stack, null);
    }

    // ---- models being loaded -----------------------------------------------------

    // A badge under the top bar, also outside a session. It takes no clicks. done: the last
    // word, which goes away by itself.
    _showLoading(text, done) {
        if (!this._loading) {
            this._loading = new St.BoxLayout({style_class: 'mouse-agent-loading', reactive: false, opacity: 0});
            this._loadingDots = [0, 1, 2].map(() => new St.Widget({
                style_class: 'mouse-agent-busy-dot', y_align: Clutter.ActorAlign.CENTER,
            }));
            this._loadingDots.forEach((dot, i) => {
                this._loading.add_child(dot);
                dot.opacity = 70;
                dot.ease({
                    opacity: 255, duration: 420, delay: i * 140,
                    repeatCount: -1, autoReverse: true, mode: Clutter.AnimationMode.EASE_IN_OUT_SINE,
                });
            });
            this._loadingText = new St.Label({y_align: Clutter.ActorAlign.CENTER});
            this._loading.add_child(this._loadingText);
            this._loading.visible = !this._locked;
            Main.uiGroup.add_child(this._loading);
            fade(this._loading, true, null, [0.5, 0]);
        }
        this._loadingText.text = text;
        this._loadingDots.forEach(dot => (dot.visible = !done));
        const area = Main.layoutManager.getWorkAreaForMonitor(Main.layoutManager.primaryIndex);
        const [, w] = this._loading.get_preferred_width(-1);
        this._loading.set_position(Math.round(area.x + (area.width - w) / 2), area.y + 12);
        Main.uiGroup.set_child_above_sibling(this._loading, null);
        if (this._loadingTimeout)
            GLib.source_remove(this._loadingTimeout);
        // Loading never takes this long; the service may have died without a word.
        this._loadingTimeout = GLib.timeout_add_seconds(GLib.PRIORITY_DEFAULT, done ? 3 : 600, () => {
            this._loadingTimeout = 0;
            this._hideLoading();
            return GLib.SOURCE_REMOVE;
        });
    }

    _hideLoading(animate = true) {
        if (this._loadingTimeout)
            GLib.source_remove(this._loadingTimeout);
        this._loadingTimeout = 0;
        const badge = this._loading;
        const dots = this._loadingDots;
        this._loading = this._loadingText = this._loadingDots = null;
        if (!badge)
            return;
        const end = () => {
            dots.forEach(dot => dot.remove_all_transitions());
            badge.destroy();
        };
        if (animate)
            fade(badge, false, end, [0.5, 0]);
        else
            end();
    }

    // ---- the orb: Mouse Agent showing itself -------------------------------------------

    _appear(text, mood, seconds) {
        this._vanish(false);
        if (mood === 'alert') {
            this._appearFull(text, seconds);
            return;
        }
        if (this._active) {
            this._addNotice(text, seconds);
            return;
        }
        const [px] = global.get_pointer();
        const m = Main.layoutManager.monitors[global.display.get_current_monitor()];
        const box = new St.BoxLayout({style_class: 'agent-presence', reactive: true, opacity: 0});
        const words = new St.Label({style_class: 'agent-words', text, y_align: Clutter.ActorAlign.CENTER});
        words.clutter_text.line_wrap = true;
        words.clutter_text.line_wrap_mode = Pango.WrapMode.WORD_CHAR;
        words.clutter_text.ellipsize = Pango.EllipsizeMode.NONE;
        alignTo(words, text);
        const orb = new AgentOrb(ORB_SIZE + 10, this._looks);
        this._appearOrb = orb;
        this._appearAlert = false;
        const button = new St.Button({child: orb.actor, can_focus: false, y_align: Clutter.ActorAlign.CENTER});
        Main.uiGroup.add_child(box);
        // Orb first, words after it; on the right side of the screen the other way round,
        // so the words never run off the edge.
        const flip = px > m.x + m.width / 2;
        box.add_child(flip ? words : button);
        box.add_child(flip ? button : words);
        const [, natW] = box.get_preferred_width(-1);
        const [, natH] = box.get_preferred_height(natW);
        const x = flip ? px - ORB_OFFSET - natW : px + ORB_OFFSET;
        // At the bottom, where it waits; only a click brings it to the pointer.
        box.set_position(
            Math.max(m.x + 8, Math.min(x, m.x + m.width - natW - 8)),
            Math.max(m.y + 8, m.y + m.height - natH - 8));
        box.set_pivot_point(flip ? 1 : 0, 1);
        box.set_scale(0.6, 0.6);
        box.ease({
            scale_x: 1, scale_y: 1, opacity: 255, duration: ORB_IN_MS,
            mode: Clutter.AnimationMode.EASE_OUT_BACK,
        });
        // A click answers: a box opens with what Mouse Agent said.
        button.connect('clicked', () => {
            this._vanish(true);
            this._newBox(text);
        });
        this._orb = box;
        this._hideAfter(seconds, () => box.hover);
    }

    // Urgent: the screen dims, a big orb in the middle with the words under it. A click
    // anywhere closes it.
    _appearFull(text, seconds) {
        const m = Main.layoutManager.primaryMonitor;
        const backdrop = new St.Widget({
            style_class: 'agent-backdrop', reactive: true, opacity: 0,
            x: m.x, y: m.y, width: m.width, height: m.height,
            layout_manager: new Clutter.BinLayout(),
        });
        const column = new St.BoxLayout({
            orientation: Clutter.Orientation.VERTICAL, style_class: 'agent-full',
            x_align: Clutter.ActorAlign.CENTER, y_align: Clutter.ActorAlign.CENTER,
        });
        const orb = new AgentOrb(ORB_FULL_SIZE, this._looks);
        orb.setMood('alert');
        this._appearOrb = orb;
        this._appearAlert = true;
        orb.actor.x_align = Clutter.ActorAlign.CENTER;
        const words = new St.Label({style_class: 'agent-full-words', text, x_align: Clutter.ActorAlign.CENTER});
        words.clutter_text.line_wrap = true;
        words.clutter_text.line_wrap_mode = Pango.WrapMode.WORD_CHAR;
        column.add_child(orb.actor);
        column.add_child(words);
        backdrop.add_child(column);
        Main.uiGroup.add_child(backdrop);
        backdrop.ease({opacity: 255, duration: ORB_IN_MS, mode: Clutter.AnimationMode.EASE_OUT_CUBIC});
        backdrop.connect('button-press-event', () => {
            this._vanish(true);
            return Clutter.EVENT_STOP;
        });
        this._orb = backdrop;
        this._hideAfter(Math.max(seconds, 10) * 2, () => false);
    }

    _hideAfter(seconds, keep) {
        this._orbTimeout = GLib.timeout_add_seconds(GLib.PRIORITY_DEFAULT, Math.max(seconds, 3), () => {
            this._orbTimeout = 0;
            if (keep())
                this._hideAfter(3, keep);
            else
                this._vanish(true);
            return GLib.SOURCE_REMOVE;
        });
    }

    _vanish(animate) {
        if (this._orbTimeout) {
            GLib.source_remove(this._orbTimeout);
            this._orbTimeout = 0;
        }
        const box = this._orb;
        this._orb = null;
        this._appearOrb = null;
        if (!box)
            return;
        if (!animate) {
            box.destroy();
            return;
        }
        box.reactive = false;
        box.remove_all_transitions();
        box.ease({
            ...(box.style_class === 'agent-backdrop' ? {} : {scale_x: 0.6, scale_y: 0.6}),
            opacity: 0, duration: ORB_OUT_MS,
            mode: Clutter.AnimationMode.EASE_IN_CUBIC,
            onComplete: () => box.destroy(),
        });
    }

    // ---- D-Bus API ------------------------------------------------------------

    _boxOf(id) {
        const box = this._boxes.find(b => b.id === id);
        if (!box)
            throw new Error('No active session');
        return box;
    }

    // Keys and clicks would go to the box the user is writing in.
    _needKeyboard() {
        if (this._grab)
            throw new Error(KEYBOARD_TAKEN);
    }
}
