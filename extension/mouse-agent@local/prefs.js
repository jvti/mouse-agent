// Mouse Agent's settings window, opened from the Extensions app.
//
// Most settings belong to the mouse-agent service and live in its own files (config.js);
// it reads them when it starts, so a banner offers to restart it. The shortcuts and the
// space-bar hold take effect at once.

import Adw from 'gi://Adw';
import Gdk from 'gi://Gdk';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Gtk from 'gi://Gtk';

import {ExtensionPreferences} from 'resource:///org/gnome/Shell/Extensions/js/extensions/prefs.js';

import * as Config from './config.js';
import {_, digits, isEnglish} from './i18n.js';
import {Looks} from './looks.js';
import {pluginsPage} from './pluginsPage.js';

Gio._promisify(Gio.Subprocess.prototype, 'communicate_utf8_async');
Gio._promisify(Gio.Subprocess.prototype, 'wait_async');

const AGENT = 'mouse-agent.service';
const OLLAMA = 'mouse-agent-ollama.service';
const POWER = GLib.build_filenamev([Config.APP_DIR, 'mouse-agent-power']);
// The services whose key also brings chat models (PRESETS in model_config.py).
const CHAT_SERVICES = ['GEMINI_API_KEY', 'GROQ_API_KEY', 'OPENROUTER_API_KEY'];
const POWER_KEYS = '/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/mouse-agent-power/';

// The English voice used while none is chosen: the first of Mouse Agent's gender (online_voice.py, english_default).
function englishDefault(voices, env) {
    const word = {male: '(مرد', female: '(زن'}[env.get('MOUSE_AGENT_GENDER', '')];
    return (voices.find(([, label]) => word && label.includes(word)) ?? voices[0])[0];
}

async function run(...argv) {
    const process = Gio.Subprocess.new(argv,
        Gio.SubprocessFlags.STDOUT_PIPE | Gio.SubprocessFlags.STDERR_SILENCE);
    const [out] = await process.communicate_utf8_async(null, null);
    return {ok: process.get_successful(), out: out?.trim() ?? ''};
}

export default class AgentPreferences extends ExtensionPreferences {
    fillPreferencesWindow(window) {
        // The window is in Persian, or English (MOUSE_AGENT_UI_LANGUAGE). Only this window's process, which ends with it.
        Gtk.Widget.set_default_direction(isEnglish() ? Gtk.TextDirection.LTR : Gtk.TextDirection.RTL);
        new Settings(window, this.getSettings(), this.path).build();
    }
}

class Settings {
    constructor(window, gsettings, folder) {
        this.window = window;
        this.ears = Config.speechServices('ears');
        this.voices = Config.speechServices('voices');
        this.looks = new Looks(folder);
        this.gsettings = gsettings;
        this.env = new Config.Env();
        this.stale = new Set(); // services that run with older settings than the files
        this.banners = [];
        this.keyWatchers = new Set(); // called when an API key or who uses it has changed
    }

    build() {
        this.window.set_default_size(680, 760);
        this.window.search_enabled = true;
        this.window.add(this.generalPage());
        this.window.add(this.modelsPage());
        this.window.add(this.voicePage());
        this.window.add(this.characterPage());
        this.window.add(pluginsPage(this));
        this.window.connect('close-request', () => {
            this.saveCharacter?.();
            this.looks.end();
            this.apply();
            return false;
        });
    }

    // ---- applying -------------------------------------------------------------

    changed(service = AGENT) {
        this.stale.add(service);
        this.banners.forEach(b => (b.revealed = true));
    }

    // try-restart leaves a stopped service stopped: Mouse Agent may be off on purpose. One shell
    // command for all of it, so it also finishes when the window closes meanwhile.
    apply() {
        if (!this.stale.size)
            return;
        // The agent loads the model as it starts, so the model server comes first.
        const server = `systemctl --user try-restart ${OLLAMA}
            if systemctl --user -q is-active ${OLLAMA}; then
                for _ in {1..40}; do (exec 3<>/dev/tcp/127.0.0.1/11434) 2>/dev/null && break; sleep 0.25; done
            fi`;
        const script = `${this.stale.has(OLLAMA) ? server : ''}\nsystemctl --user try-restart ${AGENT}`;
        this.stale.clear();
        this.banners.forEach(b => (b.revealed = false));
        run('bash', '-c', script)
            .then(({ok}) => this.toast(ok ? _('تنظیمات اعمال شد') : _('ری‌استارت سرویس ناموفق بود')))
            .catch(e => this.toast(e.message));
    }

    toast(title) {
        this.window.add_toast(new Adw.Toast({title: _(title), timeout: 3, use_markup: false}));
    }

    // ---- building blocks --------------------------------------------------------

    page(title, icon_name) {
        const page = new Adw.PreferencesPage({title: _(title), icon_name});
        const banner = new Adw.Banner({
            title: _('برای اعمال تغییرها، سرویس باید ری‌استارت شود؛ کار در حال اجرا قطع می‌شود'),
            button_label: _('اعمال'), revealed: this.stale.size > 0,
        });
        banner.connect('button-clicked', () => this.apply());
        this.banners.push(banner);
        page.set_banner(banner);
        return page;
    }

    // A row that opens a page of its own, for what is seldom changed. fill(page) builds it anew
    // each time.
    linkRow(title, subtitle, fill, icon = null) {
        const row = new Adw.ActionRow({title: _(title), subtitle: _(subtitle), use_markup: false, activatable: true});
        if (icon)
            row.add_prefix(new Gtk.Image({icon_name: icon}));
        row.add_suffix(new Gtk.Image({icon_name: 'go-next-symbolic'}));
        row.connect('activated', () => this.openPage(title, fill));
        return row;
    }

    openPage(title, fill) {
        const page = this.page(title, '');
        fill(page);
        const view = new Adw.ToolbarView({content: page});
        view.add_top_bar(new Adw.HeaderBar());
        this.window.push_subpage(new Adw.NavigationPage({title: _(title), child: view}));
    }

    group(page, title, description = '') {
        const group = new Adw.PreferencesGroup({title: _(title), description: _(description)});
        page.add(group);
        return group;
    }

    // One of [value, label] pairs. An unlisted current value is kept and shown as it is.
    choice(title, subtitle, options, value, onChange) {
        const list = options.some(([v]) => v === value) ? options : [...options, [value, value]];
        const row = new Adw.ComboRow({
            title: _(title), subtitle: _(subtitle),
            model: Gtk.StringList.new(list.map(([, label]) => _(label))),
            selected: list.findIndex(([v]) => v === value),
        });
        row.connect('notify::selected', () => {
            if (list[row.selected])
                onChange(list[row.selected][0]);
        });
        return row;
    }

    envChoice(key, fallback, title, subtitle, options, service = AGENT) {
        return this.choice(title, subtitle, options, this.env.get(key, fallback), value => {
            this.env.set(key, value === fallback ? null : value);
            this.changed(service);
        });
    }

    envSwitch(key, fallback, title, subtitle) {
        const row = new Adw.SwitchRow({title: _(title), subtitle: _(subtitle), active: this.env.get(key, fallback) !== '0'});
        row.connect('notify::active', () => {
            const value = row.active ? '1' : '0';
            this.env.set(key, value === fallback ? null : value);
            this.changed();
        });
        return row;
    }

    spin(title, subtitle, [lower, upper, step], value, onChange, digits = 0) {
        const row = new Adw.SpinRow({
            title: _(title), subtitle: _(subtitle), digits,
            adjustment: new Gtk.Adjustment({lower, upper, step_increment: step, page_increment: step * 5}),
        });
        row.value = value;
        row.connect('notify::value', () => onChange(Number(row.value.toFixed(digits))));
        return row;
    }

    envSpin(key, fallback, title, subtitle, range, {digits = 0, service = AGENT} = {}) {
        const current = Number(this.env.get(key, String(fallback)));
        return this.spin(title, subtitle, range, Number.isFinite(current) ? current : fallback, value => {
            this.env.set(key, value === fallback ? null : String(value));
            this.changed(service);
        }, digits);
    }

    // onApply returns why the text can't be used, or nothing.
    entry(title, text, onApply, password = false) {
        const row = new (password ? Adw.PasswordEntryRow : Adw.EntryRow)({title: _(title), text, show_apply_button: true});
        row.connect('apply', () => {
            const problem = onApply(row.text.trim());
            if (problem)
                this.toast(_(problem));
        });
        return row;
    }

    iconButton(icon_name, tooltip_text, onClick, css = 'flat') {
        const button = new Gtk.Button({icon_name, tooltip_text: _(tooltip_text), valign: Gtk.Align.CENTER, css_classes: [css]});
        button.connect('clicked', onClick);
        return button;
    }

    // ---- general ------------------------------------------------------------------

    generalPage() {
        const page = this.page(_('عمومی'), 'preferences-system-symbolic');

        const main = this.group(page, _('دستیار'));
        main.add(this.powerRow());
        main.add(this.entry(_('اسم'), this.env.get('MOUSE_AGENT_NAME', isEnglish() ? 'Mouse Agent' : 'دستیار'), name => {
            const clean = name.replace(/["'\\]/g, '').replace(/\s+/g, ' ').trim();
            if (!clean || clean.length > 30)
                return _('اسم باید بین ۱ تا ۳۰ حرف باشد');
            this.env.set('MOUSE_AGENT_NAME', clean === 'دستیار' || clean === 'Mouse Agent' ? null : clean);
            this.changed();
            return null;
        }));
        main.add(this.envChoice('MOUSE_AGENT_LANGUAGE', 'fa', 'زبان گفت‌وگو', 'شنیدن، جواب‌ها و صدا به این زبان', [
            ['fa', 'فارسی'], ['en', 'English'], ['auto', 'هر دو: به زبانی که با او حرف می‌زنی']]));
        main.add(this.choice('زبان برنامه', 'جعبه، تنظیمات و حرف‌های خودش', [
            ['', 'مثل زبان گفت‌وگو'], ['fa', 'فارسی'], ['en', 'English']],
        this.env.get('MOUSE_AGENT_UI_LANGUAGE', ''), value => {
            this.env.set('MOUSE_AGENT_UI_LANGUAGE', value || null);
            this.changed();
            this.toast('پنجرهٔ تنظیمات را ببند و دوباره باز کن تا به زبان تازه باشد');
        }));
        this.defaultGroup = main;
        this.refreshDefaultModel();

        const more = this.group(page, '');
        const keys = this.linkRow(_('کلیدهای API'), '', p => this.fillKeys(p), 'dialog-password-symbolic');
        const showKeys = () => {
            const missing = this.keyList().filter(k => k.users.length && !this.env.get(k.key));
            const ready = this.keyList().filter(k => this.env.get(k.key));
            keys.subtitle = missing.length ? _('وارد نشده: {list}', {list: missing.map(k => _(k.label)).join(_('، '))})
                : ready.length ? _('وارد شده: {list}', {list: ready.map(k => _(k.label)).join(_('، '))}) : _('برای سرویس‌های آنلاین');
        };
        showKeys();
        this.keyWatchers.add(showKeys);
        more.add(keys);
        more.add(this.linkRow(_('میانبرها و میکروفون'), _('باز کردن، خاموش کردن، حرف زدن با فاصله'),
            p => this.fillShortcuts(p), 'input-keyboard-symbolic'));
        more.add(this.linkRow(_('پیشرفته'), _('تعداد قدم‌ها، تصویر صفحه، پوشهٔ تنظیمات'),
            p => this.fillAdvanced(p), 'applications-system-symbolic'));
        return page;
    }

    // ---- API keys -------------------------------------------------------------------

    // Every key there can be: {label, key, voice, users}; users is what it is for now.
    keyList() {
        const models = Object.entries(this.models());
        const list = Config.KEY_SERVICES.map(service => ({...service}));
        const add = (label, key, voice) => {
            if (key && !list.some(k => k.key === key))
                list.push({label, key, voice});
        };
        Object.values(this.ears).forEach(({label, key, name}) => add(label, key, name));
        Object.values(this.voices).forEach(({label, key}) => add(label, key));
        models.forEach(([name, {api_key_env: key}]) => add(name, key));
        const hears = this.ears[this.env.get('MOUSE_AGENT_STT', 'model')]?.key;
        const speaks = this.voices[this.env.get('MOUSE_AGENT_TTS', 'piper')]?.key;
        return list.map(k => ({...k, users: [
            ...models.filter(([, m]) => m.api_key_env === k.key).map(([name]) => _('مدل {name}', {name})),
            ...hears === k.key ? [_('شنیدن')] : [],
            ...speaks === k.key ? [_('حرف زدن')] : [],
        ]}));
    }

    keysChanged() {
        this.keyWatchers.forEach(show => show());
    }

    fillKeys(page) {
        const group = this.group(page, '',
            _('هر کلید را یک بار اینجا وارد کن؛ هر جا لازم باشد، از همین استفاده می‌شود: مدل، شنیدن و حرف زدن. ') +
            _('با + می‌توانی چند کلید بدهی تا سهمیهٔ هرکدام تمام شد، بعدی جایش بیاید. ') +
            _('سهمیهٔ Gemini مال پروژهٔ Google است، نه کلید؛ پس هر کلید باید از پروژهٔ جدایی باشد.'));
        const services = this.keyList().map(service => ({...service, rows: []}));
        let shown = [];
        // The same rows in their new order, so what is typed but not applied yet stays.
        const arrange = () => {
            shown.forEach(row => group.remove(row));
            shown = services.flatMap(({label, users, rows}) => rows.map((row, i) => {
                const name = i ? _('کلید {n} {label}', {n: digits(i + 1), label: _(label)}) : _('کلید {label}', {label: _(label)});
                row.title = !i && users.length ? `${name} (${users.join(_('، '))})` : name;
                row.more.visible = i === rows.length - 1 && !!row.saved;
                return row;
            }));
            shown.forEach(row => group.add(row));
        };
        const add = (service, saved) => {
            const {label, key, voice, rows} = service;
            const row = this.entry('', saved, value => {
                const [first = '', ...rest] = Config.splitKeys(value); // several can be pasted at once
                const others = rows.filter(r => r !== row).map(r => r.saved);
                if (first && others.includes(first))
                    return _('این کلید قبلاً هست');
                row.saved = first;
                if (row.text !== first)
                    row.text = first;
                rest.filter(k => !others.includes(k)).forEach(k => add(service, k));
                if (!first && rows.length > 1)
                    rows.splice(rows.indexOf(row), 1);
                const keys = rows.map(r => r.saved).filter(k => k);
                if (keys.length)
                    this.env.set(key, keys.join(','));
                else
                    this.env.drop(key);
                this.changed();
                this.keysChanged();
                // Not while the row is still telling that it was applied.
                GLib.idle_add(GLib.PRIORITY_DEFAULT_IDLE, () => {
                    arrange();
                    return GLib.SOURCE_REMOVE;
                });
                return null;
            }, true);
            row.saved = saved;
            if (voice) {
                row.add_suffix(this.tryKeyButton(label, voice,
                    () => rows.filter(r => r.saved).indexOf(row) + 1));
            }
            row.more = this.iconButton('list-add-symbolic', _('یک کلید دیگر برای {label}', {label: _(label)}), () => {
                add(service, '');
                arrange();
                rows.at(-1).grab_focus();
            });
            row.add_suffix(row.more);
            rows.push(row);
        };
        for (const service of services) {
            const keys = this.env.keys(service.key);
            (keys.length ? keys : ['']).forEach(k => add(service, k));
        }
        arrange();
        this.fillModelPicks(page);
    }

    // Under the keys: the chat models of each service that has one, ticked when they are in Tab. The list comes from
    // the service itself (model_config.py models), when its row is opened.
    fillModelPicks(page) {
        const group = this.group(page, _('مدل‌ها در Tab'),
            _('مدل‌های چت هر سرویس؛ هر کدام را تیک بزنی، با Tab در جعبه می‌آید، و برداشتن تیک آن را از فهرست برمی‌دارد. ') +
            _('بعد «اعمال» را بزن.'));
        for (const {label, key} of this.keyList().filter(k => CHAT_SERVICES.includes(k.key))) {
            const row = new Adw.ExpanderRow({title: _('مدل‌های {label}', {label: _(label)}), use_markup: false,
                subtitle: this.env.get(key) ? _('برای دیدن فهرست، باز کن') : _('اول کلیدش را بالا وارد کن')});
            let loading = false;
            row.connect('notify::expanded', () => {
                if (row.expanded && !loading && !row.loaded) {
                    loading = true;
                    this.loadModelPicks(row, key).finally(() => (loading = false));
                }
            });
            group.add(row);
        }
    }

    async loadModelPicks(row, key) {
        row.subtitle = _('در حال گرفتن فهرست از خود سرویس…');
        const {out} = await run(Config.PYTHON, Config.MODEL_CONFIG, 'models', key)
            .catch(e => ({out: JSON.stringify({error: e.message})}));
        let list;
        try {
            list = JSON.parse(out);
        } catch {
            list = {error: out || _('کار نکرد')};
        }
        if (list.error) {
            row.subtitle = list.error; // opened again, it tries again
            return;
        }
        row.loaded = true;
        row.subtitle = _('{count} مدل چت', {count: digits(list.models.length)});
        const inTab = (models, id) => Object.entries(models).find(([, m]) => m.base_url === list.entry.base_url && m.model === id);
        for (const id of list.models) {
            const pick = new Adw.ActionRow({title: id, subtitle: id === list.best ? _('پیشنهادی') : '', use_markup: false});
            const check = new Gtk.CheckButton({active: !!inTab(this.models(), id), valign: Gtk.Align.CENTER});
            check.connect('toggled', () => {
                const models = this.models();
                if (this.modelsBroken)
                    return;
                const found = inTab(models, id);
                if (check.active === !!found)
                    return;
                if (found) {
                    if (found[0] === this.env.get('MOUSE_AGENT_MODEL', 'sonnet')) {
                        this.toast(_('این مدل پیش‌فرض دستیار است؛ اول مدل پیش‌فرض را عوض کن'));
                        check.active = true;
                        return;
                    }
                    delete models[found[0]];
                } else {
                    models[this.modelName(id, list.name, models)] = {...list.entry, model: id};
                }
                Config.saveModels(models);
                this.modelsChanged();
            });
            pick.add_suffix(check);
            pick.activatable_widget = check;
            row.add_row(pick);
        }
    }

    // A short name for Tab: the model's own («gpt-oss-120b»), with the service after it when that is taken.
    modelName(id, service, models) {
        const base = id.split('/').pop().replace(/:free$/, '').toLowerCase().replace(/[^a-z0-9_.-]+/g, '-').replace(/^[^a-z0-9]+/, '');
        for (const name of [base, `${base}-${service}`, ...[2, 3, 4, 5].map(n => `${base}-${service}-${n}`)]) {
            if (!Config.modelNameProblem(name, models))
                return name;
        }
        return `${service}-${Date.now()}`;
    }

    // Has the service hear a recorded sample, with the key as it is saved. place() is which of the
    // service's keys it is, from 1; 0: not saved yet.
    tryKeyButton(label, voice, place) {
        const button = this.iconButton('media-playback-start-symbolic', _('امتحان کلید'), async () => {
            const number = place();
            if (!number) {
                this.toast(_('اول کلید را وارد و تأیید کن'));
                return;
            }
            button.sensitive = false;
            this.toast(_('در حال امتحان کلید {label}…', {label: _(label)}));
            try {
                const {ok, out} = await run(Config.PYTHON, Config.ONLINE_VOICE, 'check', voice, String(number));
                this.toast(ok ? _('کلید کار می‌کند؛ نمونهٔ صدا را شنید: {out}', {out}) : _('کار نکرد: {error}', {error: out}));
            } catch (e) {
                this.toast(e.message);
            }
            button.sensitive = true;
        });
        return button;
    }

    // Says whether the key is there, and opens the page where all of them are.
    keyRow(variable) {
        const row = this.linkRow(_('کلیدهای API'), '', page => this.fillKeys(page));
        row.showKey = key => {
            const service = this.keyList().find(k => k.key === key);
            const count = this.env.keys(key).length, there = count > 0;
            row.title = _('کلید {label}', {label: _(service?.label ?? '')});
            row.subtitle = there ? count > 1 ? _('{count} کلید وارد شده', {count: digits(count)}) : _('وارد شده') : _('وارد نشده؛ برای وارد کردن اینجا بزن');
            if (there)
                row.remove_css_class('warning');
            else
                row.add_css_class('warning');
        };
        row.showKey(variable);
        return row;
    }

    // ---- shortcuts --------------------------------------------------------------------

    fillShortcuts(page) {
        const keys = this.group(page, _('میانبرها'), _('این‌ها بلافاصله عوض می‌شوند.'));
        const power = new Gio.Settings({
            schema_id: 'org.gnome.settings-daemon.plugins.media-keys.custom-keybinding', path: POWER_KEYS,
        });
        const open = {
            get: () => this.gsettings.get_strv('toggle-session')[0] ?? '',
            set: accel => this.gsettings.set_strv('toggle-session', accel ? [accel] : []),
        };
        const off = {get: () => power.get_string('binding'), set: accel => power.set_string('binding', accel)};
        const another = {
            get: () => this.gsettings.get_strv('new-box')[0] ?? '',
            set: accel => this.gsettings.set_strv('new-box', accel ? [accel] : []),
        };
        keys.add(this.shortcutRow(_('باز و بسته کردن کادر'), open, [off, another]));
        keys.add(this.shortcutRow(_('یک کادر دیگر، برای یک کار هم‌زمان'), another, [open, off]));
        keys.add(this.shortcutRow(_('خاموش / روشن کردن کامل'), off, [open, another]));
        const mic = this.group(page, _('حرف زدن با کلید فاصله'));
        mic.add(this.spin(_('مکث فاصله برای ضبط صدا'), _('چند میلی‌ثانیه نگه داشتن کلید فاصله، میکروفون را روشن کند'),
            [150, 1500, 50], this.gsettings.get_int('hold-ms'), ms => this.gsettings.set_int('hold-ms', ms)));
        const talk = new Adw.SwitchRow({
            title: _('صدا زدن با Ctrl + فاصله'),
            subtitle: _('وقتی پایین صفحه منتظر است، در هر برنامه‌ای Ctrl + فاصله را نگه دار تا بیاید کنار موس و گوش بدهد'),
            active: this.gsettings.get_strv('hold-to-talk').length > 0,
        });
        talk.connect('notify::active', () => this.gsettings.set_strv('hold-to-talk', talk.active ? ['<Control>space'] : []));
        mic.add(talk);
    }

    powerRow() {
        const row = new Adw.SwitchRow({title: _('روشن'), subtitle: _('خاموش که باشد، حافظهٔ گرافیک هم آزاد می‌شود')});
        let ours = true; // the switch is being set from the real state, not by the user
        const refresh = async () => {
            const {out} = await run('systemctl', '--user', 'is-active', AGENT);
            ours = true;
            row.active = out === 'active';
            ours = false;
        };
        row.connect('notify::active', async () => {
            if (ours)
                return;
            row.sensitive = false;
            try {
                await run(POWER, row.active ? 'on' : 'off');
                if (row.active) { // it has just started, with the files as they are now
                    this.stale.clear();
                    this.banners.forEach(b => (b.revealed = false));
                }
            } catch (e) {
                this.toast(e.message);
            }
            await refresh();
            row.sensitive = true;
        });
        refresh().catch(e => this.toast(e.message));
        return row;
    }

    refreshDefaultModel() {
        if (this.defaultRow)
            this.defaultGroup.remove(this.defaultRow);
        const options = [
            ...Object.entries(this.models()).map(([name, m]) => [name.toLowerCase(), `${name} (${m.model})`]),
            ...Config.CLAUDE_MODELS.map(name => [name, `${name} (Claude)`]),
        ];
        this.defaultRow = this.envChoice('MOUSE_AGENT_MODEL', 'sonnet', _('مدل پیش‌فرض'),
            _('بعد از خاموش و روشن کردن با این شروع می‌کند؛ بقیهٔ وقت‌ها با آخرین مدلی که جواب داده'), options);
        this.defaultGroup.add(this.defaultRow);
    }

    shortcutRow(title, own, others) {
        const row = new Adw.ActionRow({title, activatable: true});
        const label = new Gtk.Label({css_classes: ['dim-label'], valign: Gtk.Align.CENTER});
        const show = () => {
            const [ok, key, mods] = Gtk.accelerator_parse(own.get());
            label.label = ok && key ? Gtk.accelerator_get_label(key, mods) : _('ندارد');
        };
        show();
        row.add_suffix(label);
        row.connect('activated', () => this.captureShortcut(title, accel => {
            if (accel && others.some(other => accel === other.get())) {
                this.toast(_('این کلید برای کار دیگرِ همین برنامه است'));
                return;
            }
            own.set(accel);
            show();
        }));
        return row;
    }

    captureShortcut(title, onDone) {
        const dialog = new Adw.AlertDialog({
            heading: title,
            body: _('کلیدهای جدید را بزنید.\nاگر چیزی ثبت نشد، آن کلید از قبل جای دیگری استفاده شده.\nبرای برداشتن میانبر، Backspace را بزنید.'),
        });
        dialog.add_response('cancel', _('انصراف'));
        const keys = new Gtk.EventControllerKey({propagation_phase: Gtk.PropagationPhase.CAPTURE});
        keys.connect('key-pressed', (_c, keyval, keycode, state) => {
            const mods = state & Gtk.accelerator_get_default_mod_mask();
            if (!mods && keyval === Gdk.KEY_Escape)
                return Gdk.EVENT_PROPAGATE;
            if (!mods && keyval === Gdk.KEY_BackSpace) {
                onDone('');
                dialog.close();
                return Gdk.EVENT_STOP;
            }
            const key = this.latinKey(keyval, keycode);
            const plain = mods & ~Gdk.ModifierType.SHIFT_MASK;
            const isFunction = key >= Gdk.KEY_F1 && key <= Gdk.KEY_F12;
            // A bare letter as a global shortcut would take that letter away everywhere.
            if (!Gtk.accelerator_valid(key, mods) || (!plain && !isFunction))
                return Gdk.EVENT_STOP;
            onDone(Gtk.accelerator_name(key, mods));
            dialog.close();
            return Gdk.EVENT_STOP;
        });
        dialog.add_controller(keys);
        dialog.present(this.window);
    }

    // On the Persian layout a key gives a Persian letter; shortcuts are kept by the Latin one.
    latinKey(keyval, keycode) {
        const lower = Gdk.keyval_to_lower(keyval);
        if (lower < 0x80 || lower >= 0xfe00 && lower <= 0xffff)
            return lower;
        const [ok, keys, keyvals] = Gdk.Display.get_default().map_keycode(keycode);
        const latin = ok ? keyvals.find((k, i) => keys[i].level === 0 && k > 0x20 && k < 0x80) : undefined;
        return latin ?? lower;
    }

    characterGroup(page) {
        const group = this.group(page, _('اخلاق و لحن'),
            _('به زبان خودت بنویس چطور رفتار کند؛ مثلاً «رسمی‌تر حرف بزن» یا «بیشتر شوخی کن». از پیام بعدی اثر دارد.'));
        const view = new Gtk.TextView({
            wrap_mode: Gtk.WrapMode.WORD_CHAR, height_request: 90,
            top_margin: 10, bottom_margin: 10, left_margin: 12, right_margin: 12, accepts_tab: false,
        });
        view.buffer.text = Config.read('character.txt').trim();
        let timer = 0;
        this.saveCharacter = () => {
            if (!timer)
                return;
            GLib.source_remove(timer);
            timer = 0;
            Config.write('character.txt', `${view.buffer.text.trim()}\n`);
        };
        view.buffer.connect('changed', () => {
            if (timer)
                GLib.source_remove(timer);
            timer = GLib.timeout_add(GLib.PRIORITY_DEFAULT, 800, () => {
                this.saveCharacter();
                return GLib.SOURCE_REMOVE;
            });
        });
        group.add(new Gtk.Frame({child: view}));
    }

    notesGroup(page) {
        const group = this.group(page, _('چیزهایی که یادش مانده'), _('در هر گفت‌وگو این‌ها را می‌داند.'));
        let rows = [];
        const show = () => {
            rows.forEach(r => group.remove(r));
            rows = Config.loadNotes().map(note => {
                const row = new Adw.ActionRow({title: note, use_markup: false});
                row.add_suffix(this.iconButton('user-trash-symbolic', _('فراموش کن'), () => {
                    Config.saveNotes(Config.loadNotes().filter(n => n !== note));
                    show();
                }));
                return row;
            });
            const add = this.entry(_('یادداشت جدید'), '', text => {
                const note = text.replace(/\s+/g, ' ');
                const notes = Config.loadNotes();
                if (note && !notes.includes(note))
                    Config.saveNotes([...notes, note]);
                // Not while the row is still handling its own signal.
                GLib.idle_add(GLib.PRIORITY_DEFAULT, () => {
                    show();
                    return GLib.SOURCE_REMOVE;
                });
                return null;
            });
            rows.push(add);
            rows.forEach(r => group.add(r));
        };
        show();
    }

    // ---- voice ----------------------------------------------------------------------

    voicePage() {
        const page = this.page(_('صدا'), 'audio-speakers-symbolic');
        const voices = Config.loadVoices();
        const group = this.group(page, _('حرف زدن'), voices.length
            ? _('در حالت آنلاین، متن جواب‌ها به آن سرویس فرستاده می‌شود.')
            : _('صدای محلی نصب نیست؛ install.sh را اجرا کنید.'));
        let tts = this.env.get('MOUSE_AGENT_TTS', 'piper');
        const speakers = Object.entries(this.voices);
        const rows = {piper: voices.length ? this.voiceRows(voices) : []};
        // Mouse Agent also talks English: a voice for that too.
        const english = this.env.get('MOUSE_AGENT_LANGUAGE', 'fa') !== 'fa';
        const piperEn = Config.loadVoices('en');
        if (english && piperEn.length)
            rows.piper.push(this.englishPiperRow(piperEn));
        speakers.forEach(([id, service]) => (rows[id] = this.speakerRows(id, service, english)));
        group.add(this.choice(_('تبدیل متن به صدا'), '', [
            ['piper', _('محلی')], ...speakers.map(([id, {label}]) => [id, _('{label} (آنلاین)', {label: _(label)})])], tts, value => {
            tts = value;
            this.env.set('MOUSE_AGENT_TTS', value === 'piper' ? null : value);
            this.keysChanged();
            this.changed();
        }));
        Object.values(rows).flat().forEach(r => group.add(r));
        group.add(this.envSpin('MOUSE_AGENT_SPEED', 1, _('سرعت حرف زدن'), _('۱ یعنی سرعت عادی'), [0.5, 2, 0.05], {digits: 2}));
        group.add(this.envChoice('MOUSE_AGENT_SPEAK', 'auto', _('خواندن جواب‌ها'), '', [
            ['auto', _('به تشخیص خود مدل')], ['voice', _('بعد از فرمان صوتی')], ['always', _('همیشه')], ['never', _('هیچ‌وقت')]]));

        const hear = this.group(page, _('شنیدن'),
            _('در حالت آنلاین، صدای تو به آن سرویس فرستاده می‌شود.'));
        let stt = this.env.get('MOUSE_AGENT_STT', 'model');
        const listeners = Object.entries(this.ears);
        hear.add(this.choice(_('تبدیل صدا به متن'),
            _('محلی (خودکار): Gemma وقتی مدل اصلی هم باشد، وگرنه Whisper'), [
                ['model', _('محلی (خودکار)')], ['whisper', _('همیشه Whisper (محلی)')],
                ...listeners.map(([id, {label}]) => [id, _('{label} (آنلاین)', {label: _(label)})])], stt, value => {
                stt = value;
                this.env.set('MOUSE_AGENT_STT', value === 'model' ? null : value);
                this.env.set('MOUSE_AGENT_STT_MODEL', null); // it belonged to the other service
                this.keysChanged();
                this.changed();
            }));

        hear.add(this.envSwitch('MOUSE_AGENT_VOICE_SEND', '0', _('ارسال فوری فرمان صوتی'), _('بدون زدن Enter')));

        // Each group points to the key its service needs, until it is there.
        const speakKey = this.keyRow('GEMINI_API_KEY'), hearKey = this.keyRow('GEMINI_API_KEY');
        group.add(speakKey);
        hear.add(hearKey);
        const show = () => {
            Object.entries(rows).forEach(([id, list]) => list.forEach(r => (r.visible = id === tts)));
            for (const [row, key] of [[speakKey, this.voices[tts]?.key], [hearKey, this.ears[stt]?.key]]) {
                row.visible = !!key && !this.env.get(key);
                if (row.visible)
                    row.showKey(key);
            }
        };
        show();
        this.keyWatchers.add(show);
        return page;
    }

    // An online speaker's model, when it has several, and voice, with a button to hear them.
    speakerRows(id, service, english = false) {
        const {voices, voice_setting: voiceKey, models, model_setting: modelKey} = service;
        const rows = [];
        if (models?.length)
            rows.push(this.envChoice(modelKey, models[0][0], _('مدل'), '', models));
        if (voices?.length) // else it has only one
            rows.push(this.speakerVoiceRow(id, service, voiceKey, voices, voices[0][0], _('صدا')));
        const {voices_en: voicesEn, voice_setting_en: keyEn} = service;
        if (english && voicesEn?.length && keyEn)
            rows.push(this.speakerVoiceRow(id, service, keyEn, voicesEn, englishDefault(voicesEn, this.env), _('صدای انگلیسی'), true));
        return rows;
    }

    // One voice of an online speaker, with a button to hear it.
    speakerVoiceRow(id, {file, models, model_setting: modelKey}, voiceKey, voices, fallback, title, english = false) {
        const row = this.envChoice(voiceKey, fallback, title, '', voices);
        const button = this.iconButton('media-playback-start-symbolic', _('پخش نمونه'), async () => {
            button.sensitive = false;
            this.player?.force_exit();
            const sample = GLib.build_filenamev([GLib.get_user_runtime_dir(), `mouse-agent-sample.${file}`]);
            try {
                const {ok, out} = await run(Config.PYTHON, Config.ONLINE_VOICE, 'say', id,
                    this.env.get(voiceKey, fallback), models?.length ? this.env.get(modelKey, models[0][0]) : '-', sample,
                    ...english ? ['en'] : []);
                if (ok)
                    this.player = Gio.Subprocess.new(['pw-play', sample], Gio.SubprocessFlags.STDERR_SILENCE);
                else
                    this.toast(_('کار نکرد: {error}', {error: out}));
            } catch (e) {
                this.toast(e.message);
            }
            button.sensitive = true;
        });
        row.add_suffix(button);
        return row;
    }

    // The local English voice, for English replies.
    englishPiperRow(voices) {
        const key = 'MOUSE_AGENT_PIPER_VOICE_EN';
        const fallback = englishDefault(voices.map(v => [v.id, `(${v.gender === 'male' ? 'مرد' : 'زن'})`]), this.env);
        const row = this.envChoice(key, fallback, _('صدای انگلیسی'), '', voices.map(v => [v.id, v.label]));
        row.add_suffix(this.iconButton('media-playback-start-symbolic', _('پخش نمونه'), () => {
            this.player?.force_exit();
            const voice = voices.find(v => v.id === this.env.get(key, fallback)) ?? voices[0];
            if (!GLib.file_test(voice.sample, GLib.FileTest.EXISTS)) {
                this.toast('این صدا نمونه ندارد');
                return;
            }
            this.player = Gio.Subprocess.new(['pw-play', voice.sample], Gio.SubprocessFlags.STDERR_SILENCE);
        }));
        return row;
    }

    voiceRows(voices) {
        const genders = [['female', _('زن')], ['male', _('مرد')], ['other', _('نامشخص')]]
            .filter(([g]) => voices.some(v => v.gender === g));
        const saved = this.env.get('MOUSE_AGENT_PIPER_VOICE', 'fa_IR-gyro-medium');
        let current = voices.find(v => v.id === saved) ?? voices[0];
        let row = null, shown = [], filling = false;

        const pick = voice => {
            current = voice;
            this.env.set('MOUSE_AGENT_PIPER_VOICE', voice.id);
            this.changed();
        };
        const gender = this.choice(_('جنسیت'), '', genders, current.gender, value => {
            fill(value);
            pick(shown[0]);
        });
        row = new Adw.ComboRow({title: _('صدا')});
        const fill = value => {
            filling = true;
            shown = voices.filter(v => v.gender === value);
            row.model = Gtk.StringList.new(shown.map(v => v.label));
            row.selected = Math.max(0, shown.indexOf(current));
            filling = false;
        };
        fill(current.gender);
        row.connect('notify::selected', () => {
            if (!filling && shown[row.selected] && shown[row.selected] !== current)
                pick(shown[row.selected]);
        });
        row.add_suffix(this.iconButton('media-playback-start-symbolic', _('پخش نمونه'), () => {
            this.player?.force_exit();
            if (!GLib.file_test(current.sample, GLib.FileTest.EXISTS)) {
                this.toast(_('این صدا نمونه ندارد'));
                return;
            }
            try {
                this.player = Gio.Subprocess.new(['pw-play', current.sample], Gio.SubprocessFlags.STDERR_SILENCE);
            } catch (e) {
                this.toast(e.message);
            }
        }));
        return [gender, row];
    }

    // Each voice that is not of this gender ('male' or 'female') becomes the first one that is, for the
    // local voice and every online one. Returns the names of the new voices.
    matchVoices(gender) {
        const word = {male: 'مرد', female: 'زن'}[gender];
        const changed = [];
        const piper = Config.loadVoices();
        const now = piper.find(v => v.id === this.env.get('MOUSE_AGENT_PIPER_VOICE', 'fa_IR-gyro-medium'));
        const local = piper.find(v => v.gender === gender);
        if (local && now?.gender !== gender) {
            this.env.set('MOUSE_AGENT_PIPER_VOICE', local.id);
            changed.push(local.label);
        }
        const english = Config.loadVoices('en');
        const localEn = english.find(v => v.gender === gender);
        if (localEn && english.find(v => v.id === this.env.get('MOUSE_AGENT_PIPER_VOICE_EN', ''))?.gender !== gender) {
            this.env.set('MOUSE_AGENT_PIPER_VOICE_EN', localEn.id);
            changed.push(localEn.label);
        }
        const lists = Object.values(this.voices).flatMap(s => [
            {voices: s.voices, voice_setting: s.voice_setting},
            {voices: s.voices_en, voice_setting: s.voice_setting_en, english: true}]);
        for (const {voices, voice_setting: key, english: en} of lists) {
            if (!voices?.length || !key || (en && !this.env.get(key)))
                continue;
            const of = ([, label]) => label.includes(`(${word}`);
            const current = voices.find(([id]) => id === this.env.get(key, voices[0][0]));
            const fit = voices.find(of);
            if (fit && !(current && of(current))) {
                this.env.set(key, fit[0]);
                changed.push(fit[1]);
            }
        }
        return changed;
    }

    // ---- models -----------------------------------------------------------------------

    // A broken models.json is reported and left alone rather than replaced.
    models() {
        try {
            this.modelsBroken = false;
            return Config.loadModels();
        } catch (e) {
            this.modelsBroken = true;
            this.toast(_('models.json خوانده نشد: {error}', {error: e.message}));
            return {};
        }
    }

    updateModel(name, change) {
        const models = this.models();
        if (this.modelsBroken || !models[name])
            return;
        change(models[name]);
        Config.saveModels(models);
        this.changed();
    }

    modelsPage() {
        const page = this.page(_('مدل‌ها'), 'applications-science-symbolic');

        this.modelGroup = this.group(page, _('مدل‌ها'), _('محلی (Ollama) یا هر سرویس سازگار با OpenAI. برای تنظیم، روی هرکدام بزن.'));
        this.modelGroup.set_header_suffix(this.iconButton('list-add-symbolic', _('مدل جدید'), () => this.addModel()));
        this.modelRows = [];
        this.showModels();

        const claude = this.group(page, 'Claude', _('آنلاین، با اشتراک Claude Code؛ کلید لازم ندارد. قبل از اجرای دستور فقط وقتی می‌پرسد که درخواستت صوتی باشد.'));
        claude.add(this.envChoice('MOUSE_AGENT_EFFORT', 'low', _('میزان فکر کردن'), _('بیشتر یعنی دقیق‌تر و کندتر'),
            ['low', 'medium', 'high', 'xhigh', 'max'].map(e => [e, e])));

        const local = this.group(page, '');
        local.add(this.linkRow(_('حافظهٔ مدل محلی'), _('ماندن در حافظه، کش، طول گفت‌وگو'),
            p => this.fillLocalServer(p), 'drive-harddisk-symbolic'));
        return page;
    }

    fillLocalServer(page) {
        const stay = this.group(page, _('ماندن در حافظه'));
        stay.add(this.envChoice('MOUSE_AGENT_KEEP_ALIVE', '-1', _('ماندن مدل در حافظه'),
            _('بار کردن دوباره‌اش حدود ۱۵ ثانیه طول می‌کشد'), [
                ['-1', _('همیشه')], ['5m', _('تا ۵ دقیقه بیکاری')], ['10m', _('تا ۱۰ دقیقه بیکاری')],
                ['30m', _('تا ۳۰ دقیقه بیکاری')], ['1h', _('تا ۱ ساعت بیکاری')]], OLLAMA));
        stay.add(this.envSpin('MOUSE_AGENT_SWAP_MINUTES', 2, _('جابه‌جایی مدل‌ها بعد از چند دقیقه بیکاری'),
            _('مدل محلیِ بی‌استفاده تا این مدت بعد از آخرین کار با دستیار در حافظه می‌ماند'), [0, 120, 1]));
        const size = this.group(page, _('اندازه'));
        size.add(this.envSpin('MOUSE_AGENT_CACHE_RAM', 512, _('سقف کش در رم (مگابایت)'),
            _('پیام‌های قبلی را نگه می‌دارد تا جواب سریع‌تر شود'), [0, 8192, 128], {service: OLLAMA}));
        size.add(this.envSpin('MOUSE_AGENT_CONTEXT', 16384, _('طول حافظهٔ گفت‌وگو (توکن)'),
            _('بیشتر یعنی VRAM بیشتر'), [8192, 65536, 2048], {service: OLLAMA}));
    }

    showModels() {
        this.modelRows.forEach(r => this.modelGroup.remove(r));
        this.modelRows = Object.entries(this.models()).map(([name, model]) => this.linkRow(name,
            `${Config.isLocal(model) ? _('محلی') : _('آنلاین')} · ${model.model ?? ''}`, page => this.fillModel(page, name)));
        this.modelRows.forEach(r => this.modelGroup.add(r));
    }

    fillModel(page, name) {
        const model = this.models()[name];
        if (!model)
            return;
        const main = this.group(page, '');
        const text = (group, title, key) => group.add(this.entry(title, model[key] ?? '', value => {
            if (!value)
                return _('خالی نمی‌تواند باشد');
            if (key === 'base_url' && !/^https?:\/\/\S+$/.test(value))
                return _('نشانی باید با http:// یا https:// شروع شود');
            this.updateModel(name, m => {
                m[key] = value;
                if (key === 'base_url')
                    this.setKeyVariable(name, m);
            });
            this.modelsChanged();
            return null;
        }));
        const toggle = (group, title, subtitle, isOn, set) => {
            const s = new Adw.SwitchRow({title, subtitle, active: isOn});
            s.connect('notify::active', () => this.updateModel(name, m => set(m, s.active)));
            group.add(s);
        };
        toggle(main, _('قبل از اجرای دستور بپرسد'), _('با خاموش کردنش، بدون تأیید تو دستور ترمینال اجرا می‌کند'),
            model.confirm_commands ?? true, (m, on) => (m.confirm_commands = on));
        main.add(this.choice(_('فکر کردن'), _('کمتر یعنی سریع‌تر'), [
            ['', _('پیش‌فرض سرور')], ['none', _('بدون فکر')], ['low', _('کم')], ['medium', _('متوسط')], ['high', _('زیاد')]],
        model.extra?.reasoning_effort ?? '', value => this.updateModel(name, m => {
            m.extra = {...m.extra};
            if (value)
                m.extra.reasoning_effort = value;
            else
                delete m.extra.reasoning_effort;
        })));
        const key = this.keyRow(model.api_key_env);
        const showKey = () => {
            const variable = this.models()[name]?.api_key_env;
            key.visible = !!variable;
            if (variable)
                key.showKey(variable);
        };
        showKey();
        this.keyWatchers.add(showKey);
        main.add(key);

        const server = this.group(page, _('مدل و سرور'));
        text(server, _('شناسهٔ مدل'), 'model');
        text(server, _('نشانی سرور'), 'base_url');
        server.add(this.entry(_('مدل‌های جایگزین وقتی شلوغ است (با ویرگول جدا کن)'), (model.fallbacks ?? []).join(', '), value => {
            const ids = value.split(/[,،\s]+/).filter(id => id);
            this.updateModel(name, m => {
                if (ids.length)
                    m.fallbacks = ids;
                else
                    delete m.fallbacks;
            });
            return null;
        }));

        const fine = this.group(page, _('تنظیم دقیق'));
        fine.add(this.spin(_('خلاقیت (temperature)'), _('کمتر یعنی دقیق‌تر و یکنواخت‌تر'), [0, 2, 0.1],
            model.extra?.temperature ?? 1, value => this.updateModel(name, m => {
                m.extra = {...m.extra, temperature: value};
            }), 1));
        toggle(fine, _('تصویر را می‌فهمد'), _('برای دیدن صفحه'), model.vision ?? true, (m, on) => (m.vision = on));
        toggle(fine, _('مختصات ۰ تا ۱۰۰۰'), _('برای Gemma و Gemini روشن باشد، وگرنه جای کلیک‌ها غلط می‌شود'),
            model.coordinates === '0-1000', (m, on) => (m.coordinates = on ? '0-1000' : 'pixels'));

        const end = this.group(page, '');
        const remove = new Adw.ButtonRow({title: _('حذف از فهرست'), css_classes: ['destructive-action']});
        remove.connect('activated', () => this.removeModel(name));
        end.add(remove);
    }

    // A model uses the key of its service; one on a server nobody knows gets a key of its own.
    setKeyVariable(name, model) {
        const key = Config.keyFor(name, model);
        if (key)
            model.api_key_env = key;
        else
            delete model.api_key_env;
    }

    addModel() {
        const dialog = new Adw.AlertDialog({heading: _('مدل جدید')});
        const fields = new Adw.PreferencesGroup();
        const name = new Adw.EntryRow({title: _('اسم کوتاه (انگلیسی)')});
        const model = new Adw.EntryRow({title: _('شناسهٔ مدل، مثل gemma4:e4b')});
        const url = new Adw.EntryRow({title: _('نشانی سرور'), text: 'http://localhost:11434/v1'});
        const problem = new Gtk.Label({css_classes: ['error'], wrap: true});
        [name, model, url].forEach(r => fields.add(r));
        const box = new Gtk.Box({orientation: Gtk.Orientation.VERTICAL, spacing: 12});
        box.append(fields);
        box.append(problem);
        dialog.set_extra_child(box);
        dialog.add_response('cancel', _('انصراف'));
        dialog.add_response('add', _('اضافه کن'));
        dialog.set_response_appearance('add', Adw.ResponseAppearance.SUGGESTED);
        const check = () => {
            const id = name.text.trim().toLowerCase();
            problem.label = id ? Config.modelNameProblem(id, this.models()) ?? '' : '';
            dialog.set_response_enabled('add', !!id && !problem.label && !!model.text.trim() &&
                /^https?:\/\/\S+$/.test(url.text.trim()));
        };
        [name, model, url].forEach(r => r.connect('changed', check));
        check();
        dialog.connect('response', (_d, response) => {
            const models = this.models();
            if (response !== 'add' || this.modelsBroken)
                return;
            const id = name.text.trim().toLowerCase();
            models[id] = {base_url: url.text.trim(), model: model.text.trim()};
            this.setKeyVariable(id, models[id]);
            Config.saveModels(models);
            this.modelsChanged();
        });
        dialog.set_focus(name);
        dialog.present(this.window);
    }

    removeModel(name) {
        const dialog = new Adw.AlertDialog({
            heading: _('حذف {name}؟', {name}),
            body: _('فقط از این فهرست حذف می‌شود؛ فایل خود مدل پاک نمی‌شود.'),
        });
        dialog.add_response('cancel', _('انصراف'));
        dialog.add_response('remove', _('حذف'));
        dialog.set_response_appearance('remove', Adw.ResponseAppearance.DESTRUCTIVE);
        dialog.connect('response', (_d, response) => {
            const models = this.models();
            if (response !== 'remove' || !models[name])
                return;
            const variable = models[name].api_key_env;
            delete models[name];
            Config.saveModels(models);
            if (variable && !Config.isSharedKey(variable) && !Object.values(models).some(m => m.api_key_env === variable))
                this.env.drop(variable);
            // The default has to be a model that exists.
            if (this.env.get('MOUSE_AGENT_MODEL') === name.toLowerCase())
                this.env.set('MOUSE_AGENT_MODEL', Object.keys(models)[0]?.toLowerCase() ?? null);
            this.modelsChanged();
            this.window.pop_subpage(); // the removed model's own
        });
        dialog.present(this.window);
    }

    modelsChanged() {
        this.showModels();
        this.refreshDefaultModel();
        this.keysChanged();
        this.changed();
    }

    // ---- character ----------------------------------------------------------------------

    characterPage() {
        const page = this.page(_('شخصیت'), 'avatar-default-symbolic');
        const who = this.group(page, _('مرد یا زن'),
            _('مرد: رک‌تر و کم‌حرف‌تر، گوی بزرگ‌تر و آبی تیره با حرکت آرام. زن: گرم‌تر و پراحساس‌تر، گوی ظریف‌تر و صورتی با برق کوچک.'));
        who.add(this.choice(_('جنسیت'), _('صدا هم با آن جور می‌شود'), [['', _('نامشخص')], ['male', _('مرد')], ['female', _('زن')]],
            this.env.get('MOUSE_AGENT_GENDER'), value => {
                this.env.set('MOUSE_AGENT_GENDER', value || null);
                const matched = value ? this.matchVoices(value) : [];
                if (matched.length)
                    this.toast(_('صدا عوض شد: {list}', {list: matched.map(m => _(m)).join(_('، '))}));
                this.changed();
            }));
        this.characterGroup(page);

        const alone = this.group(page, _('حرف زدن خودجوش'), _('وقتی خودش چیزی را می‌بیند و می‌گوید، مثل کم شدن باتری.'));
        const on = this.envSwitch('MOUSE_AGENT_LIFE', '1', _('خودش هم حرف بزند'), '');
        const rest = [
            this.envSwitch('MOUSE_AGENT_LIFE_VOICE', '1', _('با صدا بگوید'), _('خاموش: فقط نوشته')),
            this.envSwitch('MOUSE_AGENT_GREET', '1', _('سلام اول روز'), ''),
            this.envSpin('MOUSE_AGENT_LIFE_BUDGET', 4, _('حداکثر در روز'), _('هشدارهای فوری حساب نمی‌شوند'), [0, 50, 1]),
        ];
        const show = () => rest.forEach(r => (r.visible = on.active));
        on.connect('notify::active', show);
        show();
        [on, ...rest].forEach(r => alone.add(r));

        const memory = this.group(page, '');
        memory.add(this.linkRow(_('چیزهایی که یادش مانده'), _('دیدن، اضافه کردن و پاک کردن یادداشت‌ها'),
            p => this.notesGroup(p), 'user-bookmarks-symbolic'));
        return page;
    }

    // ---- advanced -----------------------------------------------------------------------

    fillAdvanced(page) {
        const work = this.group(page, _('انجام کارها'));
        work.add(this.envSwitch('MOUSE_AGENT_TALK', '1', _('جواب سریع به گپ'),
            _('اول بدون ابزار جواب می‌دهد و فقط کارها را به عامل می‌سپارد؛ برای مدل‌های غیر Claude')));
        work.add(this.envSpin('MOUSE_AGENT_MAX_STEPS', 60, _('حداکثر قدم‌های هر کار'), '', [5, 300, 5]));

        const screen = this.group(page, _('تصویر صفحه برای مدل'), _('بزرگ‌تر یعنی دقیق‌تر و پرمصرف‌تر.'));
        screen.add(this.envSpin('MOUSE_AGENT_MAX_WIDTH', 1024, _('عرض'), '', [640, 3840, 64]));
        screen.add(this.envSpin('MOUSE_AGENT_MAX_HEIGHT', 640, _('ارتفاع'), '', [360, 2160, 40]));

        const upgrade = this.group(page, _('خودارتقایی'),
            _('دستیار لاگ خودش را بررسی می‌کند و Opus کدش را بهتر می‌کند. همیشه قبل از شروع، در کادر خودش اجازه می‌گیرد.'));
        upgrade.add(this.envSpin('MOUSE_AGENT_UPGRADE_DAYS', 3, _('هر چند روز یک بار بپرسد'),
            _('۰: فقط وقتی گیج شده یا خودت بخواهی'), [0, 60, 1]));
        upgrade.add(this.envChoice('MOUSE_AGENT_UPGRADE_FINDER', 'sonnet', _('چه مدلی مشکل‌ها را پیدا کند'),
            _('کد را همیشه Opus می‌نویسد'), [['sonnet', _('Sonnet (کم‌مصرف‌تر)')], ['opus', _('Opus (دقیق‌تر)')]]));
        upgrade.add(this.envSwitch('MOUSE_AGENT_UPGRADE_AUTO_INSTALL', '0', _('نصب بدون پرسش دوباره'),
            _('خاموش: نتیجه را نشان می‌دهد و قبل از نصب هم می‌پرسد')));

        const files = this.group(page, _('فایل‌ها'));
        const row = new Adw.ActionRow({title: _('پوشهٔ تنظیمات'), subtitle: Config.CONFIG_DIR, activatable: true});
        row.add_suffix(new Gtk.Image({icon_name: 'folder-open-symbolic'}));
        row.connect('activated', () => Gio.AppInfo.launch_default_for_uri(GLib.filename_to_uri(Config.CONFIG_DIR, null), null));
        files.add(row);
    }
}
