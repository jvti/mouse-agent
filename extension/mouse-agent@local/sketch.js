// What the appearance plugins draw and move with. It goes to them as k, so a plugin imports nothing
// and the settings window can play it too. Colors are [red, green, blue, opacity], each 0 to 1.
// Everything is drawn for a Mouse Agent of BODY px and scaled to the size it has.

import Cairo from 'cairo';

export const BODY = 34; // px, the size of Mouse Agent that the acts are drawn for
const WALK = 45, HOP = 3; // px a second, and the bounce in its walk
export const WHITE = [1, 1, 1, 1];
// Around or under something white, which is not seen over a white window without it.
export const EDGE = [0.12, 0.12, 0.2, 0.3];

export const clamp = (v, from = 0, to = 1) => Math.max(from, Math.min(v, to));
export const mix = (a, b, u) => a + (b - a) * u;
export const ease = u => (u = clamp(u)) * u * (3 - 2 * u); // slow, fast, slow
// How far s is on its way between two moments: 0 before, 1 after.
export const part = (s, from, to) => clamp((s - from) / (to - from));
export const random = (from, to) => from + Math.random() * (to - from);

// Walking from one place to another, s seconds after it set out: {x, hop, done}.
export function walk(s, from, to) {
    const far = Math.abs(to - from), gone = Math.min(far, s * WALK);
    return {x: from + Math.sign(to - from) * gone, hop: Math.abs(Math.sin(s * 6)) * HOP * clamp((far - gone) / 8), done: gone === far};
}
export const walkSeconds = far => far / WALK;

// A jump through the air from one [x, y] to another, rising height above the higher of them.
export function jump(s, from, to, [x0, y0], [x1, y1], height) {
    const u = part(s, from, to);
    const top = Math.min(y0, y1) - height;
    // Up and down take as long as a thrown ball's would.
    const up = Math.sqrt(y0 - top), down = Math.sqrt(y1 - top), peak = up / (up + down);
    const y = u < peak ? top + (y0 - top) * (1 - u / peak) ** 2 : top + (y1 - top) * ((u - peak) / (1 - peak)) ** 2;
    return {x: mix(x0, x1, u), y};
}

// How far off the floor it is after landing at a moment: once more up, and a little once more.
export function bounce(s, at, height = 7) {
    const second = at + 0.3, end = second + 0.18;
    return s <= at || s >= end ? 0 : s < second ? height * Math.sin((s - at) / 0.3 * Math.PI)
        : 0.35 * height * Math.sin((s - second) / 0.18 * Math.PI);
}

// The act's steps, each {until, at: s => where}: the one that is on now.
export function steps(s, ...list) {
    return (list.find(([until]) => s < until) ?? list.at(-1))[1](s);
}

// Standing at a place, up px off the floor, and turned by some degrees.
export function stand(x, floor, up = 0, turn = 0) {
    return {x, y: floor - BODY / 2 - up, turn};
}

// How far the ball it is has turned (degrees) when it rolled this many px.
export const rolled = px => px / (BODY / 2) * 180 / Math.PI;

export function color(cr, [r, g, b, a = 1], opacity = 1) {
    cr.setSourceRGBA(r, g, b, a * opacity);
}

export function line(cr, points, width, ink, opacity = 1) {
    cr.newPath();
    points.forEach(([x, y], i) => i ? cr.lineTo(x, y) : cr.moveTo(x, y));
    cr.setLineWidth(width);
    cr.setLineCap(Cairo.LineCap.ROUND);
    cr.setLineJoin(Cairo.LineJoin.ROUND);
    color(cr, ink, opacity);
    cr.stroke();
}

// A line bent through a point.
export function curve(cr, [x0, y0], [cx, cy], [x1, y1], width, ink, opacity = 1) {
    cr.newPath();
    cr.moveTo(x0, y0);
    cr.curveTo(mix(x0, cx, 2 / 3), mix(y0, cy, 2 / 3), mix(x1, cx, 2 / 3), mix(y1, cy, 2 / 3), x1, y1);
    cr.setLineWidth(width);
    cr.setLineCap(Cairo.LineCap.ROUND);
    color(cr, ink, opacity);
    cr.stroke();
}

// A filled box with round corners.
export function box(cr, x, y, w, h, radius, fill, opacity = 1) {
    const r = Math.min(radius, w / 2, h / 2);
    cr.newPath();
    cr.arc(x + w - r, y + r, r, -Math.PI / 2, 0);
    cr.arc(x + w - r, y + h - r, r, 0, Math.PI / 2);
    cr.arc(x + r, y + h - r, r, Math.PI / 2, Math.PI);
    cr.arc(x + r, y + r, r, Math.PI, 1.5 * Math.PI);
    cr.closePath();
    color(cr, fill, opacity);
    cr.fill();
}

// An ellipse, or the part of it between two angles; filled, or drawn when width is given.
export function oval(cr, x, y, rx, ry, ink, {width = 0, from = 0, to = 2 * Math.PI, opacity = 1} = {}) {
    if (rx <= 0 || ry <= 0)
        return;
    cr.save();
    cr.translate(x, y);
    cr.scale(rx, ry);
    cr.newPath();
    cr.arc(0, 0, 1, from, to);
    cr.restore();
    color(cr, ink, opacity);
    if (width) {
        cr.setLineWidth(width);
        cr.stroke();
    } else {
        cr.fill();
    }
}

export const ball = (cr, x, y, r, ink, opacity = 1) => oval(cr, x, y, r, r, ink, {opacity});

// A filled shape with corners.
export function shape(cr, points, fill, opacity = 1) {
    cr.newPath();
    points.forEach(([x, y], i) => i ? cr.lineTo(x, y) : cr.moveTo(x, y));
    cr.closePath();
    color(cr, fill, opacity);
    cr.fill();
}

// Soft round light, gone at its edge; only within the corners of a shape, if they are given: a beam.
export function light(cr, x, y, r, [red, green, blue, a = 1], opacity = 1, within = null) {
    if (r <= 0 || opacity <= 0)
        return;
    const glow = new Cairo.RadialGradient(x, y, 0, x, y, r);
    glow.addColorStopRGBA(0, red, green, blue, a * opacity);
    glow.addColorStopRGBA(1, red, green, blue, 0);
    cr.setSource(glow);
    cr.newPath();
    if (within)
        within.forEach(([px, py], i) => i ? cr.lineTo(px, py) : cr.moveTo(px, py));
    else
        cr.arc(x, y, r, 0, 2 * Math.PI);
    cr.fill();
}

// Draws things as one that is see-through, so that they don't show through each other.
export function together(cr, opacity, draw) {
    if (opacity <= 0)
        return;
    if (opacity >= 1) {
        draw();
        return;
    }
    cr.pushGroup();
    draw();
    cr.popGroupToSource();
    cr.paintWithAlpha(Math.min(opacity, 1));
}

// A color of the rainbow; u goes once around it from 0 to 1.
export function rainbow(u) {
    const part = shift => 0.62 + 0.38 * Math.cos(2 * Math.PI * (u + shift));
    return [part(0), part(-1 / 3), part(1 / 3), 1];
}

// Draws with the middle at x and y, turned by an angle (radians) and scaled.
export function placed(cr, x, y, angle, scale, draw) {
    if (scale <= 0) // nothing to see, and cairo can't draw that small
        return;
    cr.save();
    cr.translate(x, y);
    cr.rotate(angle);
    cr.scale(scale, scale);
    draw();
    cr.restore();
}

// A way along points: {long: its px, at(d) => {x, y, angle}} for d px along it; the angle (radians)
// is where it heads, and goes on growing through a loop.
export function route(points) {
    const gone = [0], angles = [];
    for (let i = 1; i < points.length; i++) {
        const [dx, dy] = [points[i][0] - points[i - 1][0], points[i][1] - points[i - 1][1]];
        gone.push(gone[i - 1] + Math.hypot(dx, dy));
        let angle = Math.atan2(dy, dx);
        if (i > 1)
            angle += Math.round((angles.at(-1) - angle) / (2 * Math.PI)) * 2 * Math.PI;
        angles.push(angle);
    }
    const long = gone.at(-1);
    return {long, at(d) {
        d = clamp(d, 0, long);
        let low = 0, high = points.length - 2;
        while (low < high) {
            const middle = (low + high + 1) >> 1;
            if (gone[middle] <= d)
                low = middle;
            else
                high = middle - 1;
        }
        const u = part(d, gone[low], gone[low + 1]);
        return {x: mix(points[low][0], points[low + 1][0], u), y: mix(points[low][1], points[low + 1][1], u),
            angle: mix(angles[low], angles[low + 1] ?? angles[low], u)};
    }};
}

// Points on a smooth line through the given ones, this many between two.
export function smooth(points, between = 8) {
    const line = [points[0]];
    for (let i = 1; i < points.length; i++) {
        const [a, b, c, d] = [points[i - 2] ?? points[i - 1], points[i - 1], points[i], points[i + 1] ?? points[i]];
        for (let j = 1; j <= between; j++) {
            const u = j / between;
            line.push([0, 1].map(n => 0.5 * (2 * b[n] + (c[n] - a[n]) * u + (2 * a[n] - 5 * b[n] + 4 * c[n] - d[n]) * u * u +
                (3 * b[n] - a[n] - 3 * c[n] + d[n]) * u ** 3)));
        }
    }
    return line;
}

// Letters, with their middle at x and y. flipped: the scene is mirrored, which letters may not be.
function letters(flipped, cr, words, x, y, size, ink, opacity = 1) {
    cr.save();
    cr.translate(x, y);
    if (flipped)
        cr.scale(-1, 1);
    cr.selectFontFace('sans-serif', Cairo.FontSlant.NORMAL, Cairo.FontWeight.BOLD);
    cr.setFontSize(size);
    const {width, height, xBearing = 0} = cr.textExtents(words);
    const write = (dx, dy, paint) => {
        cr.moveTo(-width / 2 - xBearing + dx, height / 2 + dy);
        color(cr, paint, opacity);
        cr.showText(words);
    };
    for (const [dx, dy] of [[-0.8, 0], [0.8, 0], [0, -0.8], [0, 0.8]])
        write(dx, dy, EDGE);
    write(0, 0, ink);
    cr.restore();
}

const TOOLS = {
    BODY, WHITE, EDGE, clamp, mix, ease, part, random, walk, walkSeconds, jump, bounce, steps, stand, rolled,
    color, line, curve, box, oval, ball, shape, light, together, rainbow, placed, route, smooth,
};
// The k of one play. flipped: it is shown mirrored; room and behind: px free in front of Mouse Agent and behind it.
export const toolkit = (flipped = false, room = Infinity, behind = 0) =>
    ({...TOOLS, room, behind, letters: (...args) => letters(flipped, ...args)});
