// The settings window: every page and subpage opens, and the switches of the plugins are kept.
// The window is driven by window.js, in a process of its own. Screenshots: page-*.png.
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';

export async function run({y, wait, say, until}) {
    await until(() => y._agentOwner);
    await wait(1500); // the service writes its list of plugins as it starts
    const out = GLib.getenv('OUT');
    const process = Gio.Subprocess.new(['gjs', '-m', `${out}/window.js`, out, y.path],
        Gio.SubprocessFlags.STDOUT_PIPE | Gio.SubprocessFlags.STDERR_MERGE);
    let text = null;
    process.communicate_utf8_async(null, null, (_, result) => (text = process.communicate_utf8_finish(result)[1]));
    await until(() => text !== null, 60000);
    (text ?? 'the window did not finish').trim().split('\n').forEach(line => say(line));
    await wait(300);
    say('extension sees', [...y._looks.off], y._looks.chosen.theme, y._theme?.split('/').at(-1), y._looks.playAfter, y._looks.gender, y._looks.glow('idle'));
}
