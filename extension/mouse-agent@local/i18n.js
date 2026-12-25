// What the box, the orb and the settings window show, in the user's language: the same as the
// service's i18n.py. The Persian text is the key, and i18n/en.json, next to this file, has its
// English. Placeholders are {name}s, filled in from the second argument:
//
//     _('{name} آماده است', {name})
//
// The language is MOUSE_AGENT_UI_LANGUAGE in ~/.config/mouse-agent/env ("fa" or "en"); without it,
// English when Mouse Agent talks English (MOUSE_AGENT_LANGUAGE=en). It is read again now and then, so a
// change in the settings shows without logging out.

import GLib from 'gi://GLib';

const HERE = GLib.path_get_dirname(GLib.filename_from_uri(import.meta.url)[0]);
const ENV = GLib.build_filenamev([GLib.get_user_config_dir(), 'mouse-agent', 'env']);
const FRESH = 3000; // ms the language read from env is good for
// Pieces of labels made from names (voices: «Kore (زن، چندزبانه)»), when the whole has no English.
const PIECES = [['، چندزبانه', ', multilingual'], ['(مرد', '(male'], ['(زن', '(female'], ['(آنلاین)', '(online)'],
    ['(محلی)', '(local)']];

let english = null, readAt = 0, words = null;

function setting(text, key) {
    const line = text.split('\n').findLast(l => l.startsWith(`${key}=`));
    return line === undefined ? '' : line.slice(key.length + 1).trim().replace(/^["']|["']$/g, '').toLowerCase();
}

// "fa" or "en".
export function language() {
    const now = GLib.get_monotonic_time() / 1000;
    if (english === null || now - readAt > FRESH) {
        readAt = now;
        let text = '';
        try {
            text = new TextDecoder().decode(GLib.file_get_contents(ENV)[1]);
        } catch {}
        const ui = setting(text, 'MOUSE_AGENT_UI_LANGUAGE');
        english = ui === 'en' || (ui !== 'fa' && setting(text, 'MOUSE_AGENT_LANGUAGE') === 'en');
    }
    return english ? 'en' : 'fa';
}

export const isEnglish = () => language() === 'en';

function dictionary() {
    if (words === null) {
        try {
            const [, bytes] = GLib.file_get_contents(GLib.build_filenamev([HERE, 'i18n', 'en.json']));
            words = JSON.parse(new TextDecoder().decode(bytes));
        } catch (e) {
            console.warn(`mouse-agent: no English words: ${e.message}`);
            words = {};
        }
    }
    return words;
}

const PERSIAN = /[\u0600-\u06ff]/;

export function _(text, values = null) {
    let out = String(text ?? '');
    if (isEnglish() && PERSIAN.test(out)) {
        const found = dictionary()[out];
        if (found !== undefined)
            out = found;
        else
            for (const [fa, en] of PIECES)
                out = out.split(fa).join(en);
    }
    if (values)
        out = out.replace(/\{(\w+)\}/g, (all, name) => name in values ? String(values[name]) : all);
    return out;
}

// Digits as the user reads them.
export const digits = text => isEnglish() ? String(text)
    : String(text).replace(/[0-9]/g, d => '۰۱۲۳۴۵۶۷۸۹'[d]);

