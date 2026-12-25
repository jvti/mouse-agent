"""What Mouse Agent looks like (the extension's looks.js and plugins/): every shipped plugin loads and its
acts stay in their scene; the user's own replace them, and a broken one is left out. In gjs, which
the extension runs on as well; without it there is nothing to test here."""

import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

EXTENSION = Path(__file__).resolve().parents[1] / "extension" / "mouse-agent@local"
CHECK = r"""
import Cairo from 'cairo';
import GLib from 'gi://GLib';
const folder = ARGV[0], problems = [];
const {Looks, BODIES, drawLayer} = await import(`file://${folder}/looks.js`);
const {BODY, toolkit} = await import(`file://${folder}/sketch.js`);
let changes = 0;
const looks = new Looks(folder, () => changes++);
await looks.ready;
const check = (ok, what) => ok || problems.push(what);
const cr = new Cairo.Context(new Cairo.ImageSurface(Cairo.Format.ARGB32, 600, 400));

for (const found of looks.all) {
    check(found.own || !found.broken, `${found.id} can't be loaded: ${found.broken}`);
    check(found.own || found.title !== found.name, `${found.id} has no title`);
}
for (const mood of ['idle', 'listening', 'thinking', 'speaking', 'alert']) {
    for (let t = 0; t < 3; t += 0.05) {
        const {scale, dy} = looks.move(mood, t, BODY);
        check(scale > 0.5 && scale < 1.5 && Math.abs(dy) < BODY, `moods/${mood} goes too far`);
    }
    looks.paintFace(cr, BODY, BODY, 1, mood);
    check(/^\d+, \d+, \d+$/.test(looks.glow(mood)), `no glow in ${mood}`);
}
// As a man and as a woman (MOUSE_AGENT_GENDER): bigger and slower, smaller and lighter, and colored apart.
const plain = looks.glow('idle');
const sizes = {};
for (const gender of ['male', 'female']) {
    looks.gender = gender;
    looks.body = BODIES[gender];
    sizes[gender] = looks.move('idle', 0, BODY).scale;
    for (let t = 0; t < 3; t += 0.25)
        looks.paintFace(cr, BODY, BODY, t, 'speaking');
    check(looks.glow('idle') !== plain, `the face doesn't change as ${gender}`);
    check(looks.glow('alert') === '235, 80, 60', `not red when urgent as ${gender}`);
}
check(sizes.male > sizes.female, 'a man is not bigger than a woman');
looks.gender = '';
looks.body = BODIES[''];
const acts = looks.on('acts').filter(act => !act.own);
check(acts.length >= 15, 'acts are missing');
for (const act of acts) {
    for (const [room, behind] of [[0, 0], [60, 900], [900, 0], [900, 40], [2400, 1400]]) { // there is chance in them
        const play = looks.play(act, toolkit(room === 60, room, behind));
        check(play.seconds < 40, `${act.id} takes too long`);
        let last = null;
        for (let s = 0, i = 0; s < play.seconds; s += 1 / 30, i++) {
            const {x, y, turn = 0, opacity = 1} = play.at(s);
            check([x, y, turn, opacity].every(Number.isFinite), `${act.id}: no place at ${s}`);
            check(x > 0 && x < play.width && y > 0 && y < play.height, `${act.id} leaves its scene at ${s}`);
            // It may only be somewhere else at once when it is hidden, or nearly.
            check(!last || Math.min(opacity, last.opacity) < 0.6 || Math.hypot(x - last.x, y - last.y) < BODY, `${act.id} is torn at ${s}`);
            last = {x, y, opacity};
            for (const layer of i % 3 ? [] : ['back', 'front'])
                looks.use(act, () => drawLayer(cr, play, layer, s, play.width, play.height, room === 60));
        }
        for (const s of [0, play.seconds - 1e-6])
            check(Math.abs(play.at(s).y + BODY / 2 - play.height) < 1.5, `${act.id} isn't on the floor at ${s}`);
        check(!act.broken, `${act.id} fails: ${act.broken}`);
    }
}

// The user's own.
const by = id => looks.all.find(p => p.id === id);
check(by('acts/spin')?.own && looks.on('acts').includes(by('acts/spin')), 'an act of the user is not found');
check(by('acts/half')?.broken && by('acts/nothing')?.broken, 'broken plugins are not seen');
check(looks.move('thinking', 1, BODY).scale === 1.25, "the user's mood does not replace the shipped one");
check(!looks.on('acts').some(p => p.name === 'nap'), 'a switched off act is still on');
check(looks.move('idle', 1, BODY).scale === 1, 'a switched off mood still moves');
check(looks.theme.endsWith('mine.css') && by('themes/mine').title === 'مال من', 'the theme of the user is not used');
check(looks.playAfter === 300, 'the delay is not read');
check(looks.chosen.face === 'wrong' && looks.glow('idle'), 'a face that fails');
looks.paintFace(cr, BODY, BODY, 1, 'idle');
check(by('faces/wrong').broken === 'no paint left', 'a face that fails is not left out');
check(looks.play(by('acts/nowhere'), toolkit()) === null, 'a play without a place is played');
check(changes === 1, `told of ${changes} changes`);

// A change of the choices is seen, and only then told.
GLib.file_set_contents(`${GLib.get_user_config_dir()}/mouse-agent/plugins.json`, '{"off": [], "looks": {"play_after": 0}}');
await looks.refresh();
await looks.refresh();
check(changes === 2 && looks.theme.endsWith('dark.css') && looks.playAfter === Infinity, 'a change is not seen');
GLib.file_set_contents(`${GLib.get_user_config_dir()}/mouse-agent/plugins.json`, '{"off": 5, "looks"');
await looks.refresh();
check(looks.off.size === 0 && looks.playAfter === 60, 'a broken plugins.json');
looks.end();
print(problems.length ? [...new Set(problems)].join('\n') : 'ok');
"""
OWN = {
    "acts/spin.js": "export default {title: 'چرخ', play: k => ({seconds: 1, width: k.BODY, height: k.BODY,"
                    " at: s => ({x: 17, y: 17, turn: s * 360})})};",
    "acts/half.js": "export default {title: 'نصفه', play: (",
    "acts/nothing.js": "export default {title: 'هیچ'};",
    "acts/nowhere.js": "export default {title: 'هیچ‌جا', play: () => ({seconds: 1, width: 9, height: 9, at: () => ({})})};",
    "moods/thinking.js": "export default {title: 'فکر', move: () => ({scale: 1.25})};",
    "faces/wrong.js": "export default {title: 'غلط', paint() { throw new Error('no paint left'); }};",
    "themes/mine.css": "/* مال من */\n.agent-words { color: red; }",
}

if not shutil.which("gjs") or not EXTENSION.is_dir():
    print("looks: skipped, no gjs or no extension here")
    raise SystemExit
with tempfile.TemporaryDirectory() as folder:
    config = Path(folder) / "mouse-agent"
    for name, text in OWN.items():
        path = config / "plugins" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    (config / "plugins.json").write_text(json.dumps({
        "off": ["acts/nap", "moods/idle", "clipboard_read"],
        "looks": {"theme": "mine", "face": "wrong", "play_after": 300}}))
    (Path(folder) / "check.js").write_text(CHECK)
    done = subprocess.run(["gjs", "-m", f"{folder}/check.js", str(EXTENSION)], capture_output=True, text=True, timeout=120,
                          env={**os.environ, "XDG_CONFIG_HOME": folder, "LANG": "C.UTF-8"})
assert done.stdout.strip() == "ok", done.stdout + done.stderr
print("looks: ok")
