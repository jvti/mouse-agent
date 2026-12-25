// What Mouse Agent looks like: every act played on the screen, what stops one, and the themes.
// Screenshots: act-<name>.png, theme-light.png.
export async function run({y, wait, say, shot, until, GLib}) {
    const looks = y._looks;
    await looks.ready;
    say('looks', looks.all.length, 'broken', looks.all.filter(p => p.broken).map(p => `${p.id}: ${p.broken}`));
    say('theme', y._theme?.split('/').at(-1) ?? 'none');
    const pointer = (px, py) => y._pointer.notify_absolute_motion(GLib.get_monotonic_time(), px, py);
    const choose = async (off, more = {}) => {
        GLib.file_set_contents(`${GLib.get_user_config_dir()}/mouse-agent/plugins.json`, JSON.stringify({off, looks: more}));
        await until(() => [...looks.off].join() === off.join() && (more.theme ?? 'dark') === looks.chosen.theme);
        await wait(150);
    };
    const acts = looks.all.filter(p => p.kind === 'acts');
    const only = name => choose(acts.filter(p => p.name !== name).map(p => p.id));
    pointer(400, 200);
    await until(() => y._agentOwner);
    y._newBox();
    await wait(400);
    y._popModal();
    y._setAway(true);
    await until(() => y._pet);
    await wait(1500);
    const hurry = () => Object.assign(y._pet, {_restUntil: 0, _playFrom: 0, _waitingSince: 0});
    for (const act of acts) {
        await only(act.name);
        hurry();
        const began = await until(() => y._pet._act?.begun, 15000);
        const now = y._pet._act;
        if (!now) {
            say(act.name, 'DID NOT BEGIN', began);
            continue;
        }
        const from = [...y._orbPos];
        let step = 0, last = null;
        const t0 = GLib.get_monotonic_time();
        const middle = now.show.seconds * 0.45;
        now.begun -= Math.max(0, middle - 1); // skip most of the first half
        await wait(1000);
        for (let i = 0; i < 20; i++) {
            if (last)
                step = Math.max(step, Math.hypot(y._orbPos[0] - last[0], y._orbPos[1] - last[1]));
            last = [...y._orbPos];
            await wait(16);
        }
        await shot(`act-${act.name}`);
        const order = y._ring.get_parent().get_children();
        const layers = now.scenes.map(s => `${s.name}:${Math.sign(order.indexOf(s) - order.indexOf(y._ring))}`).join(' ');
        const hidden = y._ring.opacity === 0; // as in a cup
        now.begun -= now.show.seconds;
        const ended = await until(() => !y._pet._act);
        await wait(400);
        say(act.name, {from: from.map(Math.round), step: Math.round(step), layers, ended, flipped: now.flipped,
            hidden, seen: y._ring.opacity === 255, broken: act.broken ?? '', floor: Math.round(y._ring.y + y._ring.height), angle: y._ring.rotation_angle_z,
            gone: now.scenes.every(s => !y._ring.get_parent().get_children().includes(s)),
            ms: Math.round((GLib.get_monotonic_time() - t0) / 1000)});
    }
    // Not a moment too early, and not while a task runs.
    await only('chair');
    y._pet._restUntil = 0; y._pet._waitingSince = GLib.get_monotonic_time() / 1e6; y._pet._playFrom = 0;
    await wait(300);
    say('too early', !y._pet._act);
    hurry();
    y._working = () => true;
    await wait(300);
    say('not while working', !y._pet._act);
    delete y._working;
    // What stops it: the pointer near the scene, a call, a screenshot of a task.
    const start = async () => {
        pointer(640, 100); await wait(200); hurry();
        return until(() => y._pet?._act?.begun, 15000);
    };
    say('begins', await start());
    const {left, top} = y._pet._act;
    pointer(left - 5, top + 5); await wait(200);
    say('stops for the pointer', !y._pet._act); await wait(500);
    say('back on the floor', Math.round(y._ring.y + y._ring.height));
    say('begins again', await start());
    await wait(500);
    const scenes = y._pet._act.scenes;
    y._pet.stop(false);
    say('gone at once', scenes.every(s => !y._ring.get_parent().get_children().includes(s)));
    say('once more', await start());
    y._toggle(); await wait(500);
    say('called', !y._pet, y._stack.visible, y._ring.rotation_angle_z === 0);
    await choose([], {theme: 'light'});
    y._front.entry.set_text('سلام دستیار'); await wait(200);
    say('light', y._theme.split('/').at(-1)); await shot('theme-light');
    await choose([]); await wait(200); say('dark again', y._theme.split('/').at(-1)); await shot('theme-dark');
    y._closeBox(y._front); await wait(400); say('closed', y._boxes.length, !y._ring);
}
