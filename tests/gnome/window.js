// Opens Mouse Agent's settings window without GNOME's Extensions app and goes through it, for settings.js.
// gjs -m window.js <folder for the screenshots> <folder of the extension>
import Adw from 'gi://Adw?version=1';
import Gdk from 'gi://Gdk?version=4.0';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import GIRepository from 'gi://GIRepository?version=3.0';
import Gtk from 'gi://Gtk?version=4.0';

const [out, folder] = ARGV;
const wait = ms => new Promise(resolve => GLib.timeout_add(GLib.PRIORITY_DEFAULT, ms, () => (resolve(), false)));
for (const path of ['/usr/lib64/gnome-shell', '/usr/lib/gnome-shell']) {
    GIRepository.Repository.dup_default().prepend_search_path(`${path}/girepository-1.0`);
    GIRepository.Repository.dup_default().prepend_library_path(path);
}
Gio.Resource.load('/usr/share/gnome-shell/org.gnome.Shell.Extensions.src.gresource')._register();
Adw.init();
const loop = GLib.MainLoop.new(null, false);

function* below(widget) {
    for (let child = widget.get_first_child(); child; child = child.get_next_sibling()) {
        yield child;
        yield* below(child);
    }
}

async function main() {
    const metadata = JSON.parse(new TextDecoder().decode(GLib.file_get_contents(`${folder}/metadata.json`)[1]));
    const {default: Preferences} = await import(GLib.filename_to_uri(`${folder}/prefs.js`, null));
    // The rows are found by their Persian titles, or their English in an English window.
    const {_} = await import(GLib.filename_to_uri(`${folder}/i18n.js`, null));
    const prefs = new Preferences({...metadata, dir: Gio.File.new_for_path(folder), path: folder});
    const window = new Adw.PreferencesWindow();
    await prefs.fillPreferencesWindow(window);
    window.present();
    const shot = async name => {
        const picture = new Gtk.WidgetPaintable({widget: window});
        let node = null;
        for (let i = 0; !node && i < 50; i++) { // nothing until it is drawn the first time
            await wait(100);
            const snapshot = new Gtk.Snapshot();
            picture.snapshot(snapshot, window.get_width(), window.get_height());
            node = snapshot.to_node();
        }
        window.get_renderer().render_texture(node, null).save_to_png(`${out}/page-${name}.png`);
    };
    const rows = (type, within = window) => [...below(within)].filter(w => w instanceof type && w.get_mapped());
    const pages = [...below(window)].filter(w => w instanceof Adw.PreferencesPage && w.title);
    let n = 0;
    for (const page of pages) {
        window.set_visible_page(page);
        await wait(500);
        await shot(`${++n}`);
        const links = rows(Adw.ActionRow, page).filter(r => r.activatable && r.get_activatable_widget() === null &&
            [...below(r)].some(w => w instanceof Gtk.Image && w.icon_name === 'go-next-symbolic'));
        print(`page ${page.title}: ${rows(Adw.PreferencesRow, page).length} rows, ${links.length} links`);
        for (const [i, link] of links.entries()) {
            link.emit('activated');
            await wait(700);
            if (i < 4 || link.title === _('تلگرام')) // and the settings a plugin declares itself
                await shot(`${n}-${i + 1}`);
            const open = [...below(window)].filter(w => w instanceof Adw.NavigationPage && w.get_mapped() && w.title === link.title);
            print(`  ${link.title} (${link.subtitle}): ${open.length ? rows(Adw.PreferencesRow, open[0]).length : 'NOT OPEN'} rows`);
            window.pop_subpage();
            await wait(350);
        }
    }
    const button = title => [...below(window)].find(w => w instanceof Adw.PreferencesRow && w.title === _(title));
    // API keys: another one for the same service, several pasted at once, one twice, and one removed.
    const env = () => new TextDecoder().decode(GLib.file_get_contents(`${GLib.get_user_config_dir()}/mouse-agent/env`)[1])
        .split('\n').filter(l => l.includes('GEMINI')).join('|');
    const keys = () => rows(Adw.PasswordEntryRow).filter(r => r.title.includes('Gemini'));
    const enter = async (row, text) => {
        row.text = text;
        row.emit('apply');
        await wait(300);
    };
    button('کلیدهای API').emit('activated');
    await wait(600);
    await enter(keys()[0], 'k1');
    keys().at(-1).more.emit('clicked');
    await wait(300);
    await enter(keys()[1], 'k2, k3');
    print(`keys: ${env()}; ${keys().map(r => `${r.title}=${r.text}${r.more.visible ? '+' : ''}`).join('; ')}`);
    await shot('keys');
    await enter(keys()[2], 'k1');
    print(`the same twice: ${env()}`);
    await enter(keys()[0], '');
    print(`one removed: ${env()}; ${keys().length} rows`);
    window.pop_subpage();
    await wait(400);
    button('بازی‌های وقت بیکاری').emit('activated');
    await wait(600);
    const chair = [...below(window)].find(w => w instanceof Adw.SwitchRow && w.title === _('نشستن روی صندلی'));
    chair.active = false;
    button('شروع بازی').selected = 2;
    window.pop_subpage();
    await wait(400);
    button('کلیپ‌بورد').emit('activated');
    await wait(500);
    const first = [...below(window)].find(w => w instanceof Adw.SwitchRow && w.get_mapped() && w.title.toLowerCase().includes(_('کلیپ‌بورد').toLowerCase()));
    first.active = false;
    await wait(300);
    print(`switched off: ${first.title} ${first.subtitle}; now ${button('کلیپ‌بورد').subtitle}`);
    window.pop_subpage();
    // A woman: the online voices become women's too.
    button('جنسیت').selected = 2;
    await wait(300);
    print(`gender: ${new TextDecoder().decode(GLib.file_get_contents(`${GLib.get_user_config_dir()}/mouse-agent/env`)[1])
        .split('\n').filter(l => /GENDER|VOICE=/.test(l)).join('|')}`);
    // The voice page shows the new voices at once, without reopening the window.
    print(`voice rows: ${[...below(window)].filter(w => w instanceof Adw.ComboRow && [_('صدا'), _('جنسیت'), _('صدای انگلیسی')].includes(w.title))
        .map(w => `${w.title}=${w.model.get_string(w.selected)}`).join('|')}`);
    button('پوستهٔ کادرها').selected = 1;
    await wait(400);
    print(new TextDecoder().decode(GLib.file_get_contents(`${GLib.get_user_config_dir()}/mouse-agent/plugins.json`)[1]).replace(/\s+/g, ' '));
    window.close();
    await wait(200);
}

main().catch(e => print(`FAIL ${e.message}\n${e.stack}`)).finally(() => loop.quit());
loop.run();
