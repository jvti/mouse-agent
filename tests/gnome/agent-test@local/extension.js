import GLib from 'gi://GLib';
import Gio from 'gi://Gio';
import Shell from 'gi://Shell';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import {Extension} from 'resource:///org/gnome/shell/extensions/extension.js';
const OUT = GLib.getenv('OUT');
const wait = ms => new Promise(r => GLib.timeout_add(0, ms, () => { r(); return false; }));
const until = async (f, ms = 25000) => { for (let t = 0; t < ms; t += 100) { if (f()) return true; await wait(100); } return false; };
const say = (...a) => console.log('TEST ' + a.map(x => typeof x === 'string' ? x : JSON.stringify(x)).join(' '));
async function shot(name) {
    const s = Gio.File.new_for_path(`${OUT}/${name}.png`).replace(null, false, 0, null);
    await new Shell.Screenshot().screenshot(false, s);
    s.close(null);
}
export default class T extends Extension {
    enable() { this.run().catch(e => say('FAIL', e.message, e.stack)).finally(() => say('END')); }
    disable() {}
    async run() {
        Gio._promisify(Shell.Screenshot.prototype, 'screenshot');
        await wait(2500);
        Main.overview.hide();
        await wait(800);
        const y = Main.extensionManager.lookup('mouse-agent@local').stateObj;
        const mod = await import(`file://${OUT}/steps.js`);
        await mod.run({y, wait, say, shot, until, Main, GLib});
    }
}
