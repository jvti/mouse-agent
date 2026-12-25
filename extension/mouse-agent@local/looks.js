// What Mouse Agent looks like and does with its body, as plugins, each a file of its own:
//
//   plugins/faces/<name>.js    how the orb is drawn: {title, glow(mood, gender, color), paint(cr, {w, h, t, mood, lively, gender, color})}
//   plugins/colors/<name>.js   a color of the orb: {title, for: 'female'/'male'/'', light: [r, g, b], deep: [r, g, b], glow: 'r, g, b'};
//                              one is chosen for each gender, and the face is given it as color
//   plugins/moods/<name>.js    how it moves in a mood: {title, lively, move(t, size, gender) => {scale, dy}}
//   plugins/acts/<name>.js     what it does while it waits: {title, calm, often, play(k) => a play}
//   plugins/themes/<name>.css  the colors of the boxes; the first comment in it is its title
//
// A play is {seconds, width, height, at(s) => {x, y, turn, opacity}, back(cr, s), front(cr, s)}: a scene
// of that size whose bottom is the floor, where the middle of the orb is at each second, how far it is
// turned and whether it is seen (opacity 0: hidden, in a cup say; its light would shine through), and what
// is drawn behind and before it. The orb itself stays the round ball that its face draws.
// k is the toolkit of sketch.js.
//
// gender is 'male', 'female' or '' (MOUSE_AGENT_GENDER in the service's env, set in the settings). Besides
// what a face or mood does with it, the orb itself moves slower and steadier as a man, and is a
// little smaller, lighter and quicker as a woman (BODIES).
//
// The user's own plugins are in ~/.config/mouse-agent/plugins, in folders of the same names; one with
// the name of a plugin here takes its place. plugins.json beside them says which are switched off, and
// what was chosen. Used by the extension and by the settings window, so there is no Shell in this file.

import Gio from 'gi://Gio';
import GLib from 'gi://GLib';

import * as Config from './config.js';
import clouds from './plugins/faces/clouds.js'; // there before the others are loaded, and if they fail

const KINDS = {faces: '.js', colors: '.js', moods: '.js', acts: '.js', themes: '.css'};
const PLAY_AFTER = 60; // seconds without work until it starts to play
const CHOSEN = {face: 'clouds', theme: 'dark', color_female: 'pink', color_male: 'navy', color_: 'sky'};
// size: of the orb; tempo: how fast its mood moves it; swing: how far.
export const BODIES = {
    male: {size: 1, tempo: 0.8, swing: 0.75},
    female: {size: 0.95, tempo: 1.12, swing: 1}, // sizes chosen by the user
    '': {size: 1, tempo: 1, swing: 1},
};

export const readGender = () => {
    const g = new Config.Env().get('MOUSE_AGENT_GENDER').toLowerCase();
    return g in BODIES ? g : '';
};

export class Looks {
    // changed: called when the plugins or the choices are not what they were.
    constructor(folder, changed = () => {}) {
        this._folders = [[`${folder}/plugins`, false], [Config.PLUGIN_DIR, true]];
        this._changed = changed;
        this._found = new Map(); // every plugin by its file
        this.all = []; // {id, kind, name, title, file, own, broken, plugin}
        this._readChoices();
        this.ready = this.refresh();
        this._monitor = Gio.File.new_for_path(Config.CONFIG_DIR).monitor_directory(Gio.FileMonitorFlags.WATCH_MOVES, null);
        this._monitor.connect('changed', (_, file, other) => {
            if ([file, other].some(f => [Config.PLUGIN_SETTINGS, 'env'].includes(f?.get_basename())))
                this.refresh();
        });
    }

    end() {
        this._monitor.cancel();
        this._changed = () => {};
    }

    // Looks for new files and reads the choices again. A file that was loaded before and has changed
    // since is only loaded again by a new process: after a logout, for the extension.
    async refresh() {
        this._readChoices();
        const all = new Map();
        const before = this.all;
        for (const [folder, own] of this._folders) {
            for (const [kind, ending] of Object.entries(KINDS)) {
                for (const name of namesIn(`${folder}/${kind}`, ending)) {
                    const file = `${folder}/${kind}/${name}${ending}`;
                    if (!this._found.has(file))
                        this._found.set(file, load({id: `${kind}/${name}`, kind, name, file, own}));
                    all.set(`${kind}/${name}`, this._found.get(file));
                }
            }
        }
        this.all = await Promise.all(all.values());
        if (this._choices !== this._shown || before.length !== this.all.length || before.some((p, i) => p !== this.all[i])) {
            this._shown = this._choices;
            this._changed();
        }
    }

    _readChoices() {
        const {off = [], looks = {}} = Config.loadPluginSettings();
        this.off = new Set(off);
        this.chosen = {...CHOSEN, ...looks};
        this.playAfter = looks.play_after === 0 ? Infinity : Number(looks.play_after) || PLAY_AFTER;
        this.gender = readGender();
        this.body = BODIES[this.gender];
        this._choices = JSON.stringify([[...this.off].sort(), this.chosen, this.gender]);
    }

    // The plugins of a kind that work and are switched on.
    on(kind) {
        return this.all.filter(p => p.kind === kind && p.plugin && !p.broken && !this.off.has(p.id));
    }

    _find(kind, name) {
        return this.on(kind).find(p => p.name === name);
    }

    // Runs something with a plugin. One that fails is left out from then on.
    use(found, run) {
        try {
            return run(found.plugin);
        } catch (e) {
            found.broken = e.message;
            console.error(`mouse-agent: the plugin ${found.id} failed and is left out: ${e.message}\n${e.stack}`);
            return null;
        }
    }

    // ---- what the plugins do ------------------------------------------------------

    // The colors for this gender that are switched on, and the one chosen ({light, deep, glow}, or null).
    colorsFor(gender = this.gender) {
        return this.on('colors').filter(p => (p.plugin.for ?? '') === gender);
    }

    get color() {
        const all = this.colorsFor();
        const found = all.find(p => p.name === this.chosen[`color_${this.gender}`]) ?? all[0];
        return found?.plugin ?? null;
    }

    glow(mood) {
        const face = this._find('faces', this.chosen.face), color = this.color;
        return (face && this.use(face, p => p.glow?.(mood, this.gender, color))) ?? clouds.glow(mood, this.gender, color);
    }

    // gender and color: to draw it otherwise than it is now, as the settings do.
    paintFace(cr, w, h, t, mood, {gender = this.gender, color = this.color} = {}) {
        const how = {w, h, t, mood, lively: !!this._find('moods', mood)?.plugin.lively, gender, color};
        const face = this._find('faces', this.chosen.face);
        cr.save();
        if (!face || !this.use(face, p => (p.paint(cr, how), true)))
            clouds.paint(cr, how);
        cr.restore();
    }

    move(mood, t, size) {
        const found = this._find('moods', mood);
        const {size: grown, tempo, swing} = this.body;
        const {scale = 1, dy = 0} = (found && this.use(found, p => p.move(t * tempo, size, this.gender))) ?? {};
        return {scale: grown * (1 + (scale - 1) * swing), dy: dy * swing * grown};
    }

    // The stylesheet of the chosen theme.
    get theme() {
        return (this._find('themes', this.chosen.theme) ?? this._find('themes', CHOSEN.theme))?.file ?? null;
    }

    // A play of an act, or null if it can't be played.
    play(act, k) {
        return this.use(act, p => {
            const play = p.play(k);
            const {x, y} = play.at(0);
            if (![play.seconds, play.width, play.height, x, y].every(Number.isFinite))
                throw new Error('play() needs seconds, width, height and at(s) with numbers');
            return play;
        });
    }
}

// What is behind ('back') or before ('front') the orb in a play, drawn over w × h px. flipped: mirrored.
export function drawLayer(cr, play, layer, s, w, h, flipped = false) {
    cr.save();
    cr.scale(w / play.width, h / play.height);
    if (flipped) {
        cr.translate(play.width, 0);
        cr.scale(-1, 1);
    }
    play[layer]?.(cr, s);
    cr.restore();
}

function namesIn(folder, ending) {
    const names = [];
    try {
        const files = Gio.File.new_for_path(folder).enumerate_children('standard::name', Gio.FileQueryInfoFlags.NONE, null);
        for (let info; (info = files.next_file(null));) {
            const name = info.get_name();
            if (name.endsWith(ending) && !name.startsWith('.'))
                names.push(name.slice(0, -ending.length));
        }
    } catch {
        // no such folder
    }
    return names.sort();
}

async function load(found) {
    try {
        if (found.kind === 'themes') {
            const [, bytes] = GLib.file_get_contents(found.file);
            found.plugin = {title: /^\s*\/\*\s*(.*?)\s*\*\//s.exec(new TextDecoder().decode(bytes))?.[1]};
        } else {
            found.plugin = (await import(GLib.filename_to_uri(found.file, null))).default;
            if (found.kind === 'colors') {
                const {light, deep, glow} = found.plugin ?? {};
                const rgb = c => Array.isArray(c) && c.length === 3 && c.every(n => Number.isFinite(n) && n >= 0 && n <= 1);
                if (!rgb(light) || !rgb(deep) || !/^\s*\d+\s*,\s*\d+\s*,\s*\d+\s*$/.test(glow ?? ''))
                    throw new Error('it needs light and deep as [r, g, b] from 0 to 1, and glow as "r, g, b"');
            } else {
                const needed = {faces: 'paint', moods: 'move', acts: 'play'}[found.kind];
                if (typeof found.plugin?.[needed] !== 'function')
                    throw new Error(`it has no ${needed}()`);
            }
        }
    } catch (e) {
        found.plugin = null;
        found.broken = e.message;
        console.error(`mouse-agent: the plugin ${found.file} can't be loaded: ${e.message}`);
    }
    found.title = found.plugin?.title ?? found.name;
    return found;
}
