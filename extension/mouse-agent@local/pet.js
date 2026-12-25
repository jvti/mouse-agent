// Mouse Agent as a desktop pet: where the orb is while it waits at the bottom of the screen, and what it
// does there. What it can do are the acts (plugins/acts, see looks.js). It walks a little and rests in
// between; after a long wait without work it starts to play. It stops for the user: when the pointer
// comes near it or near what it plays with, when it is dragged, and when it has something to say.

import Clutter from 'gi://Clutter';
import GLib from 'gi://GLib';
import St from 'gi://St';

import * as Main from 'resource:///org/gnome/shell/ui/main.js';

import {drawLayer} from './looks.js';
import {BODY, random, clamp, toolkit, walk} from './sketch.js';

const MARGIN = 10; // px from the sides of the screen; it stands on the edge at the bottom
const REST = [3, 12]; // seconds between acts
const PLAY_REST = [20, 50]; // and between two that aren't calm
const SHY = 80; // px; with the pointer this near the orb it stands still, to be clicked
const SCENE_SHY = 12; // px; this near a scene, the scene is in the way of the user's work
const SCENE_IN_MS = 350;
const SCENE_OUT_MS = 220;

const seconds = () => GLib.get_monotonic_time() / 1e6;

export class Pet {
    // x: where the orb is now; it comes down there, and catches its breath first.
    constructor(looks, orb, size, x) {
        Object.assign(this, {_looks: looks, _orb: orb, _size: size, _x: x});
        this.monitor = global.display.get_current_monitor();
        this._act = null; // what it does now
        this._restUntil = seconds() + REST[0];
        this._waitingSince = seconds(); // no work and nothing to say from here on
        this._playFrom = 0; // not before this, having played a moment ago
        this._played = null; // the last one, which doesn't come twice in a row
    }

    // True while the orb's place is exactly that of step(), not only on its way there.
    get exact() {
        return !!this._act;
    }

    // Where the orb belongs now, [x, y]. held: the user has it in their hand, by this many px from its
    // left; still: it may not go anywhere; busy: a task runs, so it doesn't play.
    step(px, py, {held = null, still = false, busy = false}) {
        const t = seconds();
        if (this.monitor >= Main.layoutManager.monitors.length) {
            this.stop();
            this.monitor = Main.layoutManager.primaryIndex;
        }
        if (held !== null) {
            this.stop();
            this.monitor = global.display.get_current_monitor(); // it can be taken to another screen
            this._x = px - held;
            this._restUntil = t + random(...REST);
        }
        still ||= global.display.get_monitor_in_fullscreen(this.monitor);
        if (held !== null || still || busy)
            this._waitingSince = t;
        const work = Main.layoutManager.getWorkAreaForMonitor(this.monitor);
        const {y, height} = Main.layoutManager.monitors[this.monitor];
        const area = {
            left: work.x + MARGIN, right: work.x + work.width - MARGIN,
            top: work.y + MARGIN, floor: y + height, // also where the window list or a dock is: it is before them
        };
        if (!this._act)
            this._x = clamp(this._x, area.left, area.right - this._size);
        if (held !== null || still || !St.Settings.get().enable_animations || this._inTheWay(px, py, area) ||
                this._act && (this._act.failed || this._act.floor !== area.floor || busy && !this._act.found.plugin.calm))
            this.stop();
        else if (!this._act && t >= this._restUntil)
            this._begin(t, area, busy);
        return this._act ? this._perform(t) : [this._x, area.floor - this._size];
    }

    _inTheWay(px, py, {floor}) {
        const [x, y] = this._act?.at ?? [this._x, floor - this._size];
        if (Math.hypot(px - x - this._size / 2, py - y - this._size / 2) < SHY)
            return true;
        if (!this._act?.scenes.length)
            return false;
        const {left, top, width, height} = this._act;
        return px > left - SCENE_SHY && px < left + width + SCENE_SHY && py > top - SCENE_SHY && py < top + height + SCENE_SHY;
    }

    // Chooses an act and a place for it, and sets out for that place.
    _begin(t, area, busy) {
        this._restUntil = t + random(...REST); // if there is nothing to do
        const play = !busy && t - this._waitingSince >= this._looks.playAfter && t >= this._playFrom;
        const acts = this._looks.on('acts').filter(({plugin}) => plugin.calm || play);
        const fresh = acts.filter(act => act.plugin.calm || act !== this._played);
        const found = choose(fresh.length ? fresh : acts);
        if (!found)
            return;
        // Mirrored half of the time; more often towards the side with more room.
        const size = this._size, scale = size / BODY;
        const [leftRoom, rightRoom] = [this._x - area.left, area.right - size - this._x];
        const flipped = Math.random() < leftRoom / Math.max(1, leftRoom + rightRoom);
        const [room, behind] = (flipped ? [leftRoom, rightRoom] : [rightRoom, leftRoom]).map(px => Math.max(0, px) / scale);
        const show = this._looks.play(found, toolkit(flipped, room, behind));
        if (!show)
            return;
        const width = show.width * scale, height = show.height * scale;
        if (width > area.right - area.left + 1 || height > area.floor - area.top)
            return; // too big for this screen
        const start = (flipped ? show.width - show.at(0).x : show.at(0).x) * scale - size / 2;
        const left = clamp(this._x - start, area.left, Math.max(area.left, area.right - width));
        this._act = {
            found, show, flipped, scale, left, width, height, top: area.floor - height, floor: area.floor,
            from: this._x, to: left + start, setOut: t, begun: 0, s: 0, scenes: [], at: null, drawn: 0, failed: false,
        };
    }

    _perform(t) {
        const act = this._act;
        // Every second call: the orb and what is drawn around it move together, 30 times a second.
        if (act.at && (act.skip = !act.skip))
            return act.at;
        if (!act.begun) {
            const {x, hop, done} = walk(t - act.setOut, act.from, act.to);
            act.at = [x, act.floor - this._size - hop];
            if (!done)
                return act.at;
            act.begun = t;
            this._setScene(act);
        }
        act.s = t - act.begun;
        if (act.s >= act.show.seconds) {
            this._rest(t);
            return [this._x, act.floor - this._size];
        }
        const pose = this._looks.use(act.found, () => act.show.at(act.s));
        if (!pose || !Number.isFinite(pose.x + pose.y)) {
            act.failed = true;
            return act.at;
        }
        this._orb.pose({turn: (pose.turn ?? 0) * (act.flipped ? -1 : 1), opacity: clamp(pose.opacity ?? 1)});
        act.scenes.forEach(scene => scene.queue_repaint());
        const x = act.flipped ? act.show.width - pose.x : pose.x;
        act.at = [act.left + x * act.scale - this._size / 2, act.top + pose.y * act.scale - this._size / 2];
        return act.at;
    }

    // One picture behind the orb and one before it. Clicks go through them to the windows.
    _setScene(act) {
        for (const layer of ['back', 'front']) {
            if (!act.show[layer])
                continue;
            const scene = new St.DrawingArea({
                name: layer, reactive: false, opacity: 0, width: Math.ceil(act.width), height: Math.ceil(act.height),
                x: Math.round(act.left), y: Math.round(act.top),
            });
            scene.connect('repaint', () => {
                const cr = scene.get_context();
                this._looks.use(act.found, () => drawLayer(cr, act.show, layer, act.s, ...scene.get_surface_size(), act.flipped));
                act.failed ||= !!act.found.broken;
                cr.$dispose();
            });
            Main.uiGroup.add_child(scene);
            scene.ease({opacity: 255, duration: SCENE_IN_MS, mode: Clutter.AnimationMode.EASE_OUT_QUAD});
            act.scenes.push(scene);
        }
    }

    // Around the orb's actor, which was just raised above the others.
    raise(actor) {
        for (const scene of this._act?.scenes ?? []) {
            if (scene.name === 'back')
                Main.uiGroup.set_child_below_sibling(scene, actor);
            else
                Main.uiGroup.set_child_above_sibling(scene, actor);
        }
    }

    _rest(t) {
        const {found} = this._act;
        this.stop();
        this._restUntil = t + random(...REST);
        if (!found.plugin.calm) {
            this._played = found;
            this._playFrom = t + random(...PLAY_REST);
        }
    }

    // Leaves what it is doing and drops to the floor where it is.
    stop(animate = true) {
        const act = this._act;
        if (!act)
            return;
        this._act = null;
        this._orb.pose(null);
        if (act.at)
            this._x = act.at[0];
        this._restUntil = seconds() + random(...REST);
        for (const scene of act.scenes) {
            scene.remove_all_transitions();
            if (animate)
                scene.ease({opacity: 0, duration: SCENE_OUT_MS, onStopped: () => scene.destroy()});
            else
                scene.destroy();
        }
    }
}

// One of the acts, the ones with a higher "often" more often.
function choose(acts) {
    const often = act => act.plugin.often ?? 1;
    let left = Math.random() * acts.reduce((sum, act) => sum + often(act), 0);
    return acts.find(act => (left -= often(act)) < 0) ?? acts.at(-1);
}
