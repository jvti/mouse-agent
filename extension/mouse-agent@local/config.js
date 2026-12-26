// The files Mouse Agent's service reads its settings from, for prefs.js. The files stay the one
// place settings live, so editing them by hand keeps working.

import Gio from 'gi://Gio';
import GLib from 'gi://GLib';

import {_} from './i18n.js';

export const CONFIG_DIR = GLib.build_filenamev([GLib.get_user_config_dir(), 'mouse-agent']);
export const APP_DIR = GLib.build_filenamev([GLib.get_user_data_dir(), 'mouse-agent']);
// The user's own plugins, and which ones are switched off; looks.js and the service's registry.py read it.
export const PLUGIN_DIR = GLib.build_filenamev([CONFIG_DIR, 'plugins']);
export const PLUGIN_SETTINGS = 'plugins.json';
const path = name => GLib.build_filenamev([CONFIG_DIR, name]);

export function read(name) {
    try {
        const [, bytes] = GLib.file_get_contents(path(name));
        return new TextDecoder().decode(bytes);
    } catch (e) {
        if (e.matches?.(GLib.FileError, GLib.FileError.NOENT))
            return '';
        throw e; // unreadable is not the same as empty: saving over it would lose it
    }
}

export function write(name, text) {
    GLib.mkdir_with_parents(CONFIG_DIR, 0o755);
    // Through a temporary file, and only for the user: env holds API keys.
    GLib.file_set_contents_full(path(name), new TextEncoder().encode(text),
        GLib.FileSetContentsFlags.CONSISTENT, 0o600);
}

export const splitKeys = text => [...new Set(text.split(/[\s,،;]+/).filter(k => k))];

// ~/.config/mouse-agent/env, KEY=value lines read by systemd. Comments and order are kept.
export class Env {
    get(key, fallback = '') {
        const line = read('env').split('\n').findLast(l => l.startsWith(`${key}=`));
        if (line === undefined)
            return fallback;
        const value = line.slice(key.length + 1).trim();
        return value.replace(/^"(.*)"$/, '$1').replace(/^'(.*)'$/, '$1') || fallback;
    }

    // An API key's variable can hold several, separated by commas (the service's api_keys.py).
    keys(key) {
        return splitKeys(this.get(key));
    }

    // null turns the setting off: its line becomes a comment, and the service's default holds.
    set(key, value) {
        const lines = read('env').replace(/\n+$/, '').split('\n');
        const active = l => l.startsWith(`${key}=`);
        const commented = l => l.startsWith(`# ${key}=`);
        // What systemd would read differently from how it was typed.
        const clean = value === null ? null : String(value).replace(/["'\\\n\r]/g, '').trim();
        const at = lines.some(active) ? lines.findLastIndex(active) : lines.findLastIndex(commented);
        if (clean === null || clean === '') {
            write('env', `${lines.map(l => active(l) ? `# ${l}` : l).join('\n')}\n`);
            return;
        }
        if (at >= 0)
            lines[at] = `${key}=${clean}`;
        else
            lines.push(`${key}=${clean}`);
        write('env', `${lines.filter((l, i) => i === at || at < 0 || !active(l)).join('\n')}\n`);
    }

    // Removes every trace of it, for API keys.
    drop(key) {
        write('env', read('env').split('\n').filter(l => !l.startsWith(`${key}=`) && !l.startsWith(`# ${key}=`)).join('\n'));
    }
}

export const CLAUDE_MODELS = ['opus', 'sonnet', 'haiku'];
const TAKEN = [...CLAUDE_MODELS, 'low', 'medium', 'high', 'xhigh', 'max', 'status', 'model', 'effort'];

export function loadModels() {
    const text = read('models.json');
    return text.trim() ? JSON.parse(text) : {};
}

export function saveModels(models) {
    write('models.json', `${JSON.stringify(models, null, 2)}\n`);
}

// Why a name can't be used for a new model, or null.
export function modelNameProblem(name, models) {
    if (!/^[a-z0-9][a-z0-9_.-]*$/.test(name))
        return _('فقط حروف کوچک انگلیسی، عدد و - . _');
    if (TAKEN.includes(name))
        return _('این اسم رزرو شده');
    return name in models ? _('این اسم قبلاً هست') : null;
}

// {off: [ids], looks: {face, theme, play_after}}; what can't be read counts as nothing chosen.
export function loadPluginSettings() {
    try {
        const {off, looks} = JSON.parse(read(PLUGIN_SETTINGS) || '{}');
        return {off: Array.isArray(off) ? off.map(String) : [], looks: looks && typeof looks === 'object' ? looks : {}};
    } catch {
        return {off: [], looks: {}};
    }
}

export function savePluginSettings(settings) {
    write(PLUGIN_SETTINGS, `${JSON.stringify(settings, null, 2)}\n`);
}

// What the service has found, from its registry.py: {categories: {folder: name}, problems: [{file, why}],
// plugins: [...]}. Empty when it has never run.
export function loadPluginList() {
    const file = GLib.build_filenamev([GLib.get_user_state_dir(), 'mouse-agent', 'plugins.json']);
    try {
        const [, bytes] = GLib.file_get_contents(file);
        return JSON.parse(new TextDecoder().decode(bytes));
    } catch {
        return {categories: {}, problems: [], plugins: []};
    }
}

// The plugins for hearing ('ears') or speaking ('voices') that can be used, by name.
export function speechServices(category) {
    const off = loadPluginSettings().off;
    return Object.fromEntries(loadPluginList().plugins
        .filter(p => p.category === category && !p.missing.length && !off.includes(p.id))
        .map(p => [p.name, {...p, label: p.label || p.title}]));
}

const keyVariable = name => `MOUSE_AGENT_KEY_${name.toUpperCase().replace(/[^A-Z0-9]/g, '_')}`;

export function loadNotes() {
    return read('memory.txt').split('\n').map(l => l.trim()).filter(l => l);
}

export function saveNotes(notes) {
    write('memory.txt', notes.map(n => `${n}\n`).join(''));
}

// Tries an online voice plugin (say, check); see its first lines.
export const PYTHON = GLib.build_filenamev([APP_DIR, 'venv', 'bin', 'python']);
export const ONLINE_VOICE = GLib.build_filenamev([APP_DIR, 'online_voice.py']);
export const MODEL_CONFIG = GLib.build_filenamev([APP_DIR, 'model_config.py']);
export const PLUGIN_SETTING_RUNNER = GLib.build_filenamev([APP_DIR, 'plugin_settings.py']);

// The services whose key has one place, whoever uses it: models, hearing or speaking.
// voice: the plugin that can try the key (plugins/ears). A plugin's own service comes after these.
export const KEY_SERVICES = [
    {label: 'Gemini', key: 'GEMINI_API_KEY', host: 'generativelanguage.googleapis.com', voice: 'gemini'},
    {label: 'ElevenLabs', key: 'ELEVENLABS_API_KEY', host: 'api.elevenlabs.io', voice: 'elevenlabs'},
    {label: 'Groq', key: 'GROQ_API_KEY', host: 'api.groq.com', voice: 'groq'},
    {label: 'OpenRouter', key: 'OPENROUTER_API_KEY', host: 'openrouter.ai'},
];
export const isSharedKey = variable => KEY_SERVICES.some(s => s.key === variable);

const hostOf = url => /^https?:\/\/(?:[^/@]*@)?(\[[^\]]*\]|[^/:]+)/.exec(url)?.[1].toLowerCase() ?? '';
export const isLocal = model => ['localhost', '127.0.0.1', '[::1]'].includes(hostOf(model.base_url ?? ''));

// The variable that holds a model's key, going by its server; null when it needs none.
export function keyFor(name, model) {
    if (isLocal(model))
        return null;
    return KEY_SERVICES.find(s => s.host === hostOf(model.base_url ?? ''))?.key ?? keyVariable(name);
}

// The voices that are downloaded, with who is speaking.
const VOICES = {
    'fa_IR-mana-medium': ['مانا', 'female'],
    'fa_IR-amir-medium': ['امیر', 'male'],
    'fa_IR-gyro-medium': ['گایرو', 'male'],
    'fa_IR-ganji-medium': ['گنجی', 'male'],
    'fa_IR-reza_ibrahim-medium': ['رضا', 'male'],
    'en_US-lessac-medium': ['Lessac', 'female'],
    'en_US-ryan-medium': ['Ryan', 'male'],
};

// A voice's name and who speaks: [label, 'female' | 'male' | 'other'].
export const voiceName = id => VOICES[id] ?? [id, 'other'];

// lang: "fa" for the Persian ones, "en" for the English ones.
export function loadVoices(lang = 'fa') {
    const folder = GLib.build_filenamev([APP_DIR, 'voice-models', 'piper']);
    const found = [];
    try {
        const files = Gio.File.new_for_path(folder)
            .enumerate_children('standard::name', Gio.FileQueryInfoFlags.NONE, null);
        for (let info; (info = files.next_file(null));) {
            const name = info.get_name();
            if (!name.startsWith(`${lang}_`) || !name.endsWith('.onnx'))
                continue;
            const id = name.slice(0, -5);
            const [label, gender] = VOICES[id] ?? [id, 'other'];
            found.push({id, label: _(label), gender, sample: GLib.build_filenamev([folder, `${id}.sample.wav`])});
        }
    } catch {
        return []; // voice isn't installed
    }
    const order = Object.keys(VOICES);
    const rank = v => order.includes(v.id) ? order.indexOf(v.id) : order.length;
    return found.sort((a, b) => rank(a) - rank(b) || a.id.localeCompare(b.id));
}
