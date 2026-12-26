// The page of the settings window for plugins: what Mouse Agent can do and what it looks like, each with a
// switch. The service lists its own (config.js, loadPluginList); the looks are loaded here (looks.js),
// so what Mouse Agent does can be watched before it does it. ui is the Settings of prefs.js.

import Adw from 'gi://Adw';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Gtk from 'gi://Gtk';

import * as Config from './config.js';
import {_, digits} from './i18n.js';
import {drawLayer} from './looks.js';
import {BODY, toolkit} from './sketch.js';

// An icon for each of the service's folders of tools (registry.py, CATEGORIES).
const ICONS = {
    screen: 'video-display-symbolic', mouse: 'input-mouse-symbolic', keyboard: 'input-keyboard-symbolic',
    windows: 'focus-windows-symbolic', apps: 'view-app-grid-symbolic', telegram: 'mail-send-symbolic',
    files: 'folder-symbolic', commands: 'utilities-terminal-symbolic', memory: 'user-bookmarks-symbolic',
    later: 'alarm-symbolic', clipboard: 'edit-paste-symbolic', audio: 'audio-volume-high-symbolic',
    display: 'preferences-desktop-appearance-symbolic', network: 'network-wireless-symbolic', power: 'system-shutdown-symbolic',
    system: 'preferences-system-details-symbolic', packages: 'system-software-install-symbolic', dev: 'applications-engineering-symbolic',
    senses: 'view-reveal-symbolic', ears: 'audio-input-microphone-symbolic', voices: 'audio-speakers-symbolic',
    core: 'emblem-system-symbolic',
};
const STAGE_HEIGHT = 238; // px, the tallest act and a little more
const MOOD_SECONDS = 4; // how long a mood is shown

export function pluginsPage(ui) {
    const page = ui.page(_('پلاگین‌ها'), 'application-x-addon-symbolic');
    const looks = ui.group(page, _('ظاهر'), _('همان لحظه عوض می‌شود.'));
    looks.add(ui.linkRow(_('بازی‌های وقت بیکاری'), _('کارهایی که وقت بیکاری می‌کند'),
        p => fillActs(ui, p), 'applications-games-symbolic'));
    looks.add(ui.linkRow(_('رنگ گوی'), _('برای زن و مرد جدا'), p => fillColors(ui, p), 'applications-graphics-symbolic'));
    looks.add(ui.linkRow(_('حرکت‌ها'), _('وقتی فکر می‌کند، گوش می‌دهد یا حرف می‌زند'),
        p => fillMoods(ui, p), 'face-smile-symbolic'));
    ui.looks.ready.then(() => {
        looks.add(lookChoice(ui, _('پوستهٔ کادرها'), 'theme', 'themes'));
        if (ui.looks.on('faces').length > 1)
            looks.add(lookChoice(ui, _('چهره'), 'face', 'faces'));
    }).catch(e => console.error(e));

    const {categories, plugins, problems} = Config.loadPluginList();
    const tools = ui.group(page, _('کارهایی که بلد است'), plugins.length
        ? _('هر ابزار یک پلاگین است. خاموش و روشن کردنش از کادر بعدی اثر دارد.')
        : _('فهرست ابزارها وقتی سرویس دستیار یک بار روشن شود اینجا می‌آید.'));
    for (const [folder, name] of Object.entries(categories)) {
        const here = plugins.filter(p => p.category === folder);
        if (!here.length)
            continue;
        const row = ui.linkRow(name, '', p => fillTools(ui, p, here, count), ICONS[folder] ?? 'application-x-addon-symbolic');
        const count = () => {
            const off = Config.loadPluginSettings().off;
            const still = here.filter(p => off.includes(p.id)).length;
            row.subtitle = [_('{count} پلاگین', {count: digits(here.length)}),
                ...still ? [_('{count} خاموش', {count: digits(still)})] : [],
                ...here.some(p => p.settings?.length) ? [_('تنظیمات')] : []].join(' · ');
        };
        count();
        tools.add(row);
    }

    const own = ui.group(page, _('پلاگین‌های خودت'), _('فایلش را در این پوشه بگذار؛ راهنمایش در README دستیار است.'));
    const folder = new Adw.ActionRow({title: _('پوشهٔ پلاگین‌ها'), subtitle: Config.PLUGIN_DIR, activatable: true});
    folder.add_suffix(new Gtk.Image({icon_name: 'folder-open-symbolic'}));
    folder.connect('activated', () => {
        GLib.mkdir_with_parents(Config.PLUGIN_DIR, 0o755);
        Gio.AppInfo.launch_default_for_uri(GLib.filename_to_uri(Config.PLUGIN_DIR, null), null);
    });
    own.add(folder);
    const broken = (file, why) => own.add(new Adw.ActionRow({
        title: _('کار نمی‌کند: {file}', {file: GLib.path_get_basename(file)}), subtitle: why, use_markup: false, css_classes: ['warning'],
    }));
    problems.forEach(({file, why}) => broken(file, why));
    ui.looks.ready.then(() => ui.looks.all.filter(p => p.broken).forEach(p => broken(p.file, p.broken))).catch(() => {});
    return page;
}

// Changes what is in plugins.json, as it is now.
function save(change) {
    const settings = Config.loadPluginSettings();
    change(settings);
    Config.savePluginSettings(settings);
}

// A switch for one plugin.
function pluginSwitch({id, title, name, own}, subtitle, onChange = () => {}) {
    const row = new Adw.SwitchRow({
        title: own ? _('{title} (مال خودت)', {title: _(title)}) : _(title) || name, subtitle, use_markup: false,
        active: !Config.loadPluginSettings().off.includes(id),
    });
    row.connect('notify::active', () => {
        save(settings => {
            settings.off = settings.off.filter(other => other !== id);
            if (!row.active)
                settings.off.push(id);
        });
        onChange();
    });
    return row;
}

function fillTools(ui, page, plugins, onChange) {
    plugins.filter(p => p.settings?.length).forEach(p => fillSettings(ui, page, p));
    const group = ui.group(page, plugins.some(p => p.settings?.length) ? _('روشن و خاموش') : '');
    for (const plugin of plugins) {
        const subtitle = plugin.missing.length ? `${plugin.name} · ${_('نصب نیست: {list}', {list: plugin.missing.join(_('، '))})}` : plugin.name;
        if (plugin.core) {
            const row = new Adw.ActionRow({title: _(plugin.title), subtitle, use_markup: false});
            row.add_suffix(new Gtk.Label({label: _('همیشه روشن'), css_classes: ['dim-label']}));
            group.add(row);
        } else {
            group.add(pluginSwitch(plugin, subtitle, onChange));
        }
    }
}

// ---- a plugin's own settings (plugin.py, Settings) --------------------------------------------

// Runs a status or an action of the plugin in a process of its own; what was typed goes on stdin,
// so a password isn't in the arguments.
async function pluginSetting(plugin, id, value) {
    const process = Gio.Subprocess.new([Config.PYTHON, Config.PLUGIN_SETTING_RUNNER, plugin.path, plugin.category, id],
        Gio.SubprocessFlags.STDIN_PIPE | Gio.SubprocessFlags.STDOUT_PIPE | Gio.SubprocessFlags.STDERR_SILENCE);
    const [out] = await process.communicate_utf8_async(value, null);
    try {
        return JSON.parse(out);
    } catch {
        return {say: out?.trim() || _('کار نکرد')};
    }
}

function fillSettings(ui, page, plugin) {
    let group = null;
    const rows = {}; // id -> row, for what a result shows, hides or fills in
    const here = () => (group ??= ui.group(page, plugin.title));
    const result = r => {
        if (r.say)
            ui.toast(r.say);
        for (const [id, text] of Object.entries(r.status ?? {})) {
            if (rows[id])
                rows[id].subtitle = _(text);
        }
        (r.show ?? []).forEach(id => rows[id] && (rows[id].visible = true));
        (r.hide ?? []).forEach(id => rows[id] && (rows[id].visible = false));
    };
    const act = (id, value = '') => pluginSetting(plugin, id, value).then(result).catch(e => ui.toast(e.message));
    const statuses = [];
    for (const item of plugin.settings) {
        const {kind, env, title = '', subtitle = ''} = item;
        let row = null;
        if (kind === 'group') {
            group = ui.group(page, title, item.text ?? '');
            continue;
        } else if (kind === 'text' || kind === 'secret') {
            row = ui.entry(title, ui.env.get(env), value => {
                if (value && item.pattern && !new RegExp(item.pattern).test(value))
                    return _(item.problem ?? 'این مقدار جور نیست');
                if (value)
                    ui.env.set(env, value);
                else
                    ui.env.drop(env);
                ui.changed();
                statuses.forEach(id => act(id));
                return null;
            }, kind === 'secret');
        } else if (kind === 'choice') {
            row = ui.envChoice(env, item.default ?? '', title, subtitle, item.options ?? []);
        } else if (kind === 'switch') {
            row = ui.envSwitch(env, item.default ?? '1', title, subtitle);
        } else if (kind === 'number') {
            row = ui.envSpin(env, item.default ?? 0, title, subtitle, [item.min ?? 0, item.max ?? 100, item.step ?? 1]);
        } else if (kind === 'status') {
            row = new Adw.ActionRow({title: _(title), subtitle: '…', use_markup: false});
            statuses.push(item.id);
        } else if (kind === 'action' && item.input) {
            row = ui.entry(title, '', value => {
                act(item.id, value);
                if (item.input === 'secret')
                    row.text = '';
                return null;
            }, item.input === 'secret');
        } else if (kind === 'action') {
            row = new Adw.ButtonRow({title: _(title)});
            if (item.danger)
                row.add_css_class('destructive-action');
            row.connect('activated', () => act(item.id));
        }
        if (!row)
            continue;
        if (item.hidden)
            row.visible = false;
        if (item.id)
            rows[item.id] = row;
        here().add(row);
    }
    statuses.forEach(id => act(id));
}

// ---- looks --------------------------------------------------------------------------------

function lookChoice(ui, title, setting, kind) {
    return ui.choice(title, '', ui.looks.on(kind).map(p => [p.name, _(p.title)]), ui.looks.chosen[setting],
        value => save(settings => (settings.looks[setting] = value)));
}

function fillActs(ui, page) {
    const stage = new Stage(ui.looks);
    ui.group(page, '').add(stage.widget);
    const when = ui.group(page, '');
    const after = Config.loadPluginSettings().looks.play_after ?? 60;
    when.add(ui.choice(_('شروع بازی'), _('بعد از این مدت بدون کار؛ با نزدیک شدن موس یا شروع کار، دست می‌کشد'), [
        ['30', _('بعد از ۳۰ ثانیه')], ['60', _('بعد از ۱ دقیقه')], ['300', _('بعد از ۵ دقیقه')], ['900', _('بعد از ۱۵ دقیقه')],
        ['0', _('هیچ‌وقت')]], String(after), value => save(settings => (settings.looks.play_after = Number(value)))));
    const group = ui.group(page, _('چه کارهایی بکند'));
    ui.looks.ready.then(() => {
        const often = act => act.plugin.often ?? 1;
        const acts = ui.looks.all.filter(p => p.kind === 'acts' && p.plugin).sort((a, b) => often(b) - often(a));
        for (const act of acts) {
            const row = pluginSwitch(act, act.plugin.calm ? _('کنار کار هم') : '');
            row.add_prefix(ui.iconButton('media-playback-start-symbolic', _('ببین'), () => stage.play(act)));
            group.add(row);
        }
        const first = acts.filter(act => !act.plugin.calm);
        stage.play(first[Math.floor(Math.random() * first.length)]);
    }).catch(e => console.error(e));
}

// A list of colors for each gender, each with the orb in it; the one of the gender set now is used at once.
function fillColors(ui, page) {
    ui.looks.ready.then(() => {
        const now = ui.looks.gender;
        for (const [gender, name] of [['female', 'زن'], ['male', 'مرد'], ['', 'بدون جنسیت']]) {
            const colors = ui.looks.colorsFor(gender);
            if (!colors.length)
                continue;
            const group = ui.group(page, _('رنگ {gender}', {gender: _(name)}), gender === now ? _('جنسیت دستیار الان همین است.') : '');
            const chosen = ui.looks.chosen[`color_${gender}`];
            const picked = colors.some(c => c.name === chosen) ? chosen : colors[0].name;
            let first = null;
            for (const color of colors) {
                const row = new Adw.ActionRow({title: color.own ? _('{title} (مال خودت)', {title: _(color.title)}) : _(color.title), use_markup: false});
                const orb = new Gtk.DrawingArea({content_width: 40, content_height: 40, valign: Gtk.Align.CENTER});
                orb.set_draw_func((_, cr, w, h) => {
                    ui.looks.paintFace(cr, w, h, GLib.get_monotonic_time() / 1e6, 'idle', {gender, color: color.plugin});
                    cr.$dispose();
                });
                orb.add_tick_callback(() => {
                    orb.queue_draw();
                    return GLib.SOURCE_CONTINUE;
                });
                row.add_prefix(orb);
                const pick = new Gtk.CheckButton({group: first, active: color.name === picked, valign: Gtk.Align.CENTER});
                first ??= pick;
                pick.connect('toggled', () => {
                    if (pick.active)
                        save(settings => (settings.looks[`color_${gender}`] = color.name));
                });
                row.add_suffix(pick);
                row.activatable_widget = pick;
                group.add(row);
            }
        }
    }).catch(e => console.error(e));
}

function fillMoods(ui, page) {
    const stage = new Stage(ui.looks, 110);
    ui.group(page, '').add(stage.widget);
    const group = ui.group(page, '', _('خاموش یعنی در آن حالت تکان نمی‌خورد.'));
    ui.looks.ready.then(() => {
        for (const mood of ui.looks.all.filter(p => p.kind === 'moods' && p.plugin)) {
            const row = pluginSwitch(mood, '');
            row.add_prefix(ui.iconButton('media-playback-start-symbolic', _('ببین'), () => stage.show(mood)));
            group.add(row);
        }
    }).catch(e => console.error(e));
}

// A little floor on which Mouse Agent shows an act or a mood.
class Stage {
    constructor(looks, height = STAGE_HEIGHT) {
        this._looks = looks;
        this._act = this._play = this._mood = null;
        this._began = 0;
        this.widget = new Gtk.DrawingArea({content_height: height, hexpand: true, css_classes: ['card'], overflow: Gtk.Overflow.HIDDEN});
        this.widget.set_draw_func((_, cr, w, h) => {
            this._draw(cr, w, h);
            cr.$dispose();
        });
        this.widget.add_tick_callback(() => {
            this.widget.queue_draw();
            return GLib.SOURCE_CONTINUE;
        });
    }

    _now() {
        return GLib.get_monotonic_time() / 1e6;
    }

    play(act) {
        if (!act)
            return;
        this._act = act;
        this._play = this._looks.play(act, toolkit(false, 400));
        this._began = this._now();
    }

    show(mood) {
        this._mood = mood;
        this._began = this._now();
    }

    _draw(cr, w, h) {
        const t = this._now(), s = t - this._began;
        const floor = h - 14;
        cr.setSourceRGBA(0.5, 0.62, 0.74, 1); // some of what Mouse Agent plays with is white
        cr.paint();
        if (this._play && s < this._play.seconds && !this._act.broken) {
            const play = this._play;
            cr.translate((w - play.width) / 2, floor - play.height);
            const layer = name => this._looks.use(this._act, () => drawLayer(cr, play, name, s, play.width, play.height));
            layer('back');
            const pose = this._looks.use(this._act, () => play.at(s));
            if (pose)
                this._body(cr, t, 'idle', pose);
            layer('front');
            return;
        }
        const mood = this._mood && s < MOOD_SECONDS ? this._mood : null;
        const {scale = 1, dy = 0} = (mood && this._looks.use(mood, p => p.move(t, BODY))) ?? {};
        this._body(cr, t, mood?.name ?? 'idle', {x: w / 2, y: floor - BODY / 2 + dy, scale});
    }

    _body(cr, t, mood, {x, y, scale = 1, turn = 0, opacity = 1}) {
        cr.save();
        cr.pushGroup();
        cr.translate(x, y);
        cr.rotate(turn * Math.PI / 180);
        cr.scale(scale, scale);
        cr.translate(-BODY / 2, -BODY / 2);
        this._looks.paintFace(cr, BODY, BODY, t, mood);
        cr.popGroupToSource();
        cr.paintWithAlpha(Math.max(0, Math.min(opacity, 1)));
        cr.restore();
    }
}
