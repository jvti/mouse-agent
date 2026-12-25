// What a box looks like: its widgets, and drawing its state in them. What a box does is in
// extension.js, which passes in what happens on a click or a key (on).
//
// From the top: the reply (it scrolls), the output of commands (it scrolls too), the command that
// waits for a yes, the entry, a question of the service's own, and the footer.

import Clutter from 'gi://Clutter';
import GLib from 'gi://GLib';
import Pango from 'gi://Pango';
import St from 'gi://St';

import {_, isEnglish} from './i18n.js';

const HINT = 'چی کار کنم؟'; // _()ed where shown
const CONFIRM_HINT = 'جواب رو بنویس: آره، نه، یا چطور انجامش بدم…';
const FOLDED_CHARS = 140; // of a box that isn't open

// The box shows the running task's latest steps.
export const LOG_LINES = 7;
const LOG_OLD_CHARS = 80; // older lines are cut to this; the newest gets more room
const LOG_NEW_CHARS = 200;

// No part of the box may leave the screen, however long the reply: each scrolls from this share
// of the screen's height on.
const REPLY_HEIGHT = 0.5;
const REPLY_HEIGHT_WITH_OUTPUT = 0.3;
const OUTPUT_HEIGHT = 0.32;
const WIDE_FROM = 350; // characters; a longer reply gets a wider box
const COPY_FROM = 200; // and from here on a button to copy it

// One line of at most n characters.
function shorten(text, n) {
    const chars = [...text.replace(/\s+/g, ' ').trim()];
    return chars.length > n ? `${chars.slice(0, n - 1).join('')}…` : chars.join('');
}

// A label that shows all of its text, on as many lines as that takes.
function wrapped(params) {
    const label = new St.Label(params);
    const ct = label.clutter_text;
    ct.line_wrap = true;
    ct.line_wrap_mode = Pango.WrapMode.WORD_CHAR;
    ct.ellipsize = Pango.EllipsizeMode.NONE;
    return label;
}

function column(params) {
    return new St.BoxLayout({orientation: Clutter.Orientation.VERTICAL, ...params});
}

function scrolled(label, style) {
    const inner = column({x_expand: true});
    inner.add_child(label);
    return new St.ScrollView({
        style_class: style, hscrollbar_policy: St.PolicyType.NEVER, overlay_scrollbars: true,
        x_expand: true, child: inner,
    });
}

// Lays a widget and everything in it out in a direction.
function direct(actor, direction) {
    actor.set_text_direction(direction);
    for (const child of actor.get_children())
        direct(child, direction);
}

// Sets a label's text, from the right when it is Persian.
function setText(label, text) {
    const ct = label.clutter_text;
    ct.use_markup = false;
    ct.text = text;
    alignTo(label, text);
}

// By a style class: St puts line_alignment back each time it applies a label's style.
export function alignTo(label, text) {
    if (Pango.find_base_dir(text, -1) === Pango.Direction.RTL)
        label.add_style_class_name('mouse-agent-persian');
    else
        label.remove_style_class_name('mouse-agent-persian');
}

function copyButton(label, getText) {
    const button = new St.Button({label, style_class: 'mouse-agent-copy', x_align: Clutter.ActorAlign.END});
    button.connect('clicked', () => {
        St.Clipboard.get_default().set_text(St.ClipboardType.CLIPBOARD, getText());
        button.label = _('کپی شد ✓');
    });
    return button;
}

// Under the service's own question, how to answer it.
const OFFER_HINT = 'بنویس «آره» یا «نه» و Enter بزن (Enter خالی: آره، Esc: نه)';

export function makeBox({id, said, model, usedAt, monitor}, on) {
    const box = {
        id,
        said, // Mouse Agent's own words that opened it, or null
        started: false, // the daemon has a session for it; not for Mouse Agent's words until they are answered
        answered: said === null, // until then it closes by itself
        state: 'prompt', // or 'working'
        text: said ?? '', // what it says above the entry
        task: '', // the running command, pinned above its steps
        log: [], // the running task's steps, oldest first
        confirming: false, // it is asking to approve a command
        command: '', // that command, under the question
        output: '', // of commands, under the reply
        offer: null, // a yes or no question of the service's while it waits for an answer
        offerStopsTask: false, // a task waits for that answer
        pendingPrompt: null, pendingOffer: null, // held back until the screen unlocks
        fresh: false, // something new in it that hasn't been opened
        submittedAt: 0,
        usedAt,
        expiry: 0,
        model,
        usage: {text: '', high: false}, // of the Claude plan, with a Claude model on
        monitor,
    };
    box.actor = column({style_class: 'mouse-agent-bubble', reactive: true, track_hover: true});
    box.actor.connect('button-press-event', (_a, event) => on.press(box, event));

    const head = box.head = new St.BoxLayout({style_class: 'mouse-agent-head'});
    box.message = wrapped({style_class: 'mouse-agent-message', x_expand: true});
    box.messageScroll = scrolled(box.message, 'mouse-agent-reply');
    box.close = new St.Button({
        style_class: 'mouse-agent-close', label: '✕', can_focus: false,
        x_align: Clutter.ActorAlign.END, y_align: Clutter.ActorAlign.START,
    });
    box.close.connect('clicked', () => on.close(box));
    head.add_child(box.messageScroll);
    head.add_child(box.close);
    box.replyCopy = copyButton(_('کپی جواب'), () => box.text);

    box.outputText = wrapped({
        style_class: 'mouse-agent-output-text', text_direction: Clutter.TextDirection.LTR, x_expand: true,
    });
    box.outputScroll = scrolled(box.outputText, 'mouse-agent-output');
    box.outputCopy = copyButton(_('کپی خروجی'), () => box.output);
    box.outputBox = column({style_class: 'mouse-agent-output-box', visible: false});
    box.outputBox.add_child(box.outputScroll);
    box.outputBox.add_child(box.outputCopy);

    box.entry = new St.Entry({style_class: 'mouse-agent-entry', hint_text: _(HINT), can_focus: true});
    // Multi-line, no length cap: Enter sends, Shift+Enter starts a new line.
    const ct = box.entry.clutter_text;
    ct.single_line_mode = false;
    ct.line_wrap = true;
    ct.line_wrap_mode = Pango.WrapMode.WORD_CHAR;
    ct.activatable = false;
    ct.max_length = 0;
    // What is written, and the cursor before it is, start on the side of its language.
    const align = () => alignTo(box.entry, ct.text || _(HINT));
    ct.connect('text-changed', align);
    align();
    ct.connect('key-press-event', (_actor, event) => on.key(box, event));

    // Under "shall I run this?": the command itself. The answer is written or said in the entry;
    // there are no buttons, the user's choice.
    box.commandText = wrapped({style_class: 'mouse-agent-command', text_direction: Clutter.TextDirection.LTR});
    box.confirmBox = column({style_class: 'mouse-agent-question', visible: false});
    box.confirmBox.add_child(box.commandText);

    // A yes or no question from the service itself, not from the model: under whatever the box
    // shows, so a reply or a half-written message stays.
    box.offerText = wrapped({style_class: 'mouse-agent-message'});
    box.offerHint = wrapped({style_class: 'mouse-agent-small', text: _(OFFER_HINT)});
    box.offerBox = column({style_class: 'mouse-agent-question', visible: false});
    box.offerBox.add_child(box.offerText);
    box.offerBox.add_child(box.offerHint);

    // What is used of the Claude plan's limits, the way to the other boxes, and the model.
    box.footer = new St.BoxLayout({style_class: 'mouse-agent-footer'});
    const small = () => new St.Label({style_class: 'mouse-agent-small', y_align: Clutter.ActorAlign.CENTER});
    box.usageLabel = small();
    box.switchLabel = small();
    box.modelLabel = small();
    box.modelLabel.x_expand = true;
    box.modelLabel.x_align = Clutter.ActorAlign.END;
    for (const label of [box.usageLabel, box.switchLabel, box.modelLabel])
        box.footer.add_child(label);

    for (const child of [head, box.replyCopy, box.outputBox, box.confirmBox, box.entry, box.offerBox, box.footer])
        box.actor.add_child(child);
    return box;
}

// The whole box runs from the right, as Persian does (from the left in English); commands and what they
// print don't. Call it once the box is on the stage: an actor takes over its parent's direction when it is added.
export function fromTheRight(box) {
    direct(box.actor, isEnglish() ? Clutter.TextDirection.LTR : Clutter.TextDirection.RTL);
    direct(box.outputScroll, Clutter.TextDirection.LTR);
    direct(box.commandText, Clutter.TextDirection.LTR);
}

export function setOutput(box, output) {
    box.output = output;
    box.outputText.text = output;
    box.outputCopy.label = _('کپی خروجی');
    box.outputScroll.vadjustment.value = 0;
}

// Page Up and Down: the reply first, and at its end the output. Returns whether anything moved.
export function scrollBox(box, step) {
    const views = [box.messageScroll, ...box.outputBox.visible ? [box.outputScroll] : []];
    for (const {vadjustment: bar} of step > 0 ? views : views.reverse()) {
        const to = Math.max(bar.lower, Math.min(bar.value + step * 0.9 * bar.page_size, bar.upper - bar.page_size));
        if (Math.abs(to - bar.value) > 1) {
            bar.value = to;
            return true;
        }
    }
    return false;
}

// front: it is the open one; many: there are others.
export function drawBox(box, front, many) {
    const toggle = (actor, name, on) => on ? actor.add_style_class_name(name) : actor.remove_style_class_name(name);
    const prompt = box.state === 'prompt';
    const asking = front && prompt && box.confirming;
    const output = front && prompt && box.output !== '';
    const long = front && prompt && box.text.length > WIDE_FROM;
    toggle(box.actor, 'mouse-agent-folded', !front);
    toggle(box.actor, 'mouse-agent-fresh', !front && (box.fresh || !box.started));
    toggle(box.actor, 'mouse-agent-wide', output || long);

    const shown = prompt ? front ? box.text : folded(box) : logMarkup(box, front ? LOG_LINES - 1 : 1);
    if (shown !== box.shown) {
        box.shown = shown;
        box.messageScroll.vadjustment.value = 0;
        box.replyCopy.label = _('کپی جواب');
        if (prompt) {
            setText(box.message, shown);
        } else {
            box.message.clutter_text.set_markup(shown);
            alignTo(box.message, box.task);
        }
    }
    const height = box.monitor?.height ?? global.stage.height;
    const limit = share => `max-height: ${Math.round(height * share)}px;`;
    box.messageScroll.style = limit(output ? REPLY_HEIGHT_WITH_OUTPUT : REPLY_HEIGHT);
    box.outputScroll.style = limit(OUTPUT_HEIGHT);
    box.messageScroll.visible = shown !== '';
    box.close.visible = many;
    box.close.x_expand = shown === ''; // alone in its row, it goes to the same corner
    box.head.visible = many || shown !== '';
    box.replyCopy.visible = front && prompt && !box.confirming && box.text.length > COPY_FROM;
    box.outputBox.visible = output;

    box.commandText.text = box.command;
    box.commandText.visible = box.command !== '';
    box.confirmBox.visible = asking;
    box.entry.visible = front && prompt; // also for the service's question: the answer is typed
    box.entry.hint_text = _(asking ? CONFIRM_HINT : HINT);
    setText(box.offerText, box.offer ?? '');
    box.offerBox.visible = front && box.offer !== null;

    box.modelLabel.text = box.model ? `${box.model}  ⇥` : '';
    box.usageLabel.text = box.usage.text;
    box.usageLabel.visible = box.usage.text !== '';
    toggle(box.usageLabel, 'mouse-agent-usage-high', box.usage.high);
    box.switchLabel.text = many ? 'Ctrl+Tab ⇅' : '';
    box.switchLabel.visible = many;
    box.footer.visible = front && box.entry.visible && (box.model !== null || many);
}

// One short piece of a box that isn't open.
function folded(box) {
    const draft = box.entry.get_text().trim();
    const text = box.offer !== null ? `❓ ${box.offer}` : box.confirming ? `❓ ${box.text}`
        : draft ? `✎ ${draft}` : box.text || HINT;
    return shorten(text, FOLDED_CHARS);
}

// The command, then its latest steps with the older ones dimmed.
function logMarkup(box, lines) {
    const cut = (line, n) => GLib.markup_escape_text(shorten(line, n), -1);
    const steps = box.log.slice(-lines).map((line, i, shown) =>
        i === shown.length - 1 ? cut(line, LOG_NEW_CHARS) : `<span alpha="55%">${cut(line, LOG_OLD_CHARS)}</span>`);
    return [`<b>⏳ ${cut(box.task, LOG_OLD_CHARS)}</b>`, ...steps].join('\n');
}
