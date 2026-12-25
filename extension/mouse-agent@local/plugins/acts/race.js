// It runs from one side of the screen to the other, and tears the ribbon between two posts at the end.
//
// The ribbon is a strip of satin across the way: two rows of points, its upper and its lower edge, held
// at their distances from each other. x is along the way, y up and z towards the viewer, from the middle
// of the ribbon on the floor. It hangs in a breeze until Mouse Agent runs into it; from there on it is worked
// out step by step how it stretches, tears in the middle and swings down from the posts it is tied to.

const H = 78, LEAST = 420;
const COLUMNS = 32, CUT = COLUMNS / 2, LONG = 56, WIDE = 16, HIGH = 26; // LONG: from its middle to a post
const STEP = 1 / 90, ROUNDS = 6, SWING = 2.8; // seconds, times the distances are put right in a step, and seconds it swings
const GRAVITY = 300, DRAG = 0.15, STRETCH = 24; // Mouse Agent pushes it STRETCH px before it tears
// Dark, lit and shining: of the satin, of its dull other side, of its hems and what is gold on the posts, and of their wood.
const SATIN = [[0.56, 0.02, 0.13, 1], [0.93, 0.11, 0.23, 1], [1, 0.74, 0.76, 1]];
const DULL = [[0.45, 0.02, 0.11, 1], [0.78, 0.1, 0.2, 1], [0.88, 0.3, 0.38, 1]];
const GOLD = [[0.6, 0.33, 0.1, 1], [0.98, 0.77, 0.36, 1], [1, 0.97, 0.82, 1]];
const IVORY = [[0.66, 0.6, 0.55, 1], [0.97, 0.95, 0.91, 1], [1, 1, 1, 1]];
// A post: ivory with a gold foot, two gold rings and a gold ball on top; and the ribbon's knot around it.
// Their outlines, [height, radius] from the bottom up.
const TOP = 48.2; // the middle of the ball
const POST = [
    [[[0, 10], [1.8, 10], [2.2, 9.2], [3.2, 8.8], [3.6, 6.4], [4.6, 5.6], [6, 3.9], [8.5, 3.3]], GOLD],
    [[[8, 3], [42, 2.6]], IVORY],
    [[[8.2, 3.3], [8.6, 4], [10, 4], [10.4, 3.3]], GOLD],
    [[[40.6, 3], [41, 3.8], [42.4, 3.8], [42.8, 2.2], [44.6, 2]], GOLD],
    [Array.from({length: 11}, (_, i) => [TOP - 4.3 * Math.cos(i / 10 * Math.PI), 4.3 * Math.sin(i / 10 * Math.PI)]), GOLD],
];
const BAND = [[[[-3.6, 3.4], [-2.6, 4], [2.4, 4], [3.4, 3.4]], SATIN], [[[-2.6, 1.6], [-1.6, 2.6], [1.4, 2.6], [2.4, 1.6]], SATIN]];
const VIEWER = [-0.51, 0.06, 0.86], LIGHT = [-0.7, 0.4, 0.6], SHINE = [-0.62, 0.24, 0.75]; // where they are; SHINE: halfway

export default {
    title: 'دویدن تا ربان پایان',
    often: 3,

    play(k) {
        const here = k.behind + 17, wide = Math.max(here + Math.min(k.room, 8000) + 17, LEAST); // all of the floor
        const from = 18, to = wide - 18, finish = wide - 120, touch = finish - 17;
        const set = 0.3 + Math.abs(here - from) / 330, go = set + 0.7;
        const speed = k.clamp((touch - from) / 4.6, 300, 620), gain = 0.45; // px a second, and the seconds until it has that
        const through = go + (touch - from) / speed + gain / 2, stop = through + 2 * (to - touch) / speed;
        const run = s => s < go + gain ? from + speed * Math.max(0, s - go) ** 2 / (2 * gain) : s < through ? touch - speed * (through - s)
            : k.mix(touch, to, 1 - (1 - k.part(s, through, stop)) ** 2);
        const hit = through - 0.02, falling = fall(k, hit, s => run(s) - finish);
        const end = Math.max(stop, hit + SWING) + 0.6;
        const posts = [-LONG, LONG].map(z => {
            const [x, floor] = seen(finish, [0, 0, z]);
            return {x, floor, post: POST.flatMap(([outline, ink]) => turned(k, x, floor, outline, ink)),
                band: BAND.flatMap(([outline, ink]) => turned(k, x, floor - HIGH, outline, ink))};
        });
        const draw = (cr, s, near) => {
            const ribbon = s < hit ? {points: breeze(s), torn: false} : falling(s - hit);
            const half = () => satin(k, cr, ribbon, finish, near), {x, floor, post, band} = posts[near ? 1 : 0];
            const solid = shapes => shapes.forEach(([points, ink]) => k.shape(cr, points, ink));
            // It is there when Mouse Agent is at the start, and no longer than Mouse Agent's run.
            k.together(cr, Math.min(k.part(s, set, set + 0.5), 1 - k.part(s, end - 0.5, end)), () => {
                near && half();
                k.line(cr, [[x, floor - 8], [x, floor - 44]], 6.6, k.EDGE); // so that it is seen over a white window
                k.ball(cr, x, floor - TOP, 4.7, k.EDGE);
                solid(post);
                near || half();
                ends(k, cr, x, floor - HIGH, s, s - hit);
                solid(band);
            });
        };
        return {
            seconds: end, width: wide, height: H,
            at(s) {
                const x = s < go ? k.mix(here, from, k.ease(k.part(s, 0, set))) : run(s);
                return k.stand(x, H, 0, k.rolled(x - here));
            },
            back: (cr, s) => draw(cr, s, false), // the far post and half, behind Mouse Agent
            front: (cr, s) => draw(cr, s, true),
        };
    },
};

// Where a point is in the picture, seen from a little above. middle: where the ribbon's middle is in it.
const seen = (middle, [x, y, z]) => [middle + x + 0.6 * z, H - 2.2 - y + 0.07 * (z - LONG)];
const tone = (from, to, u) => from.map((value, c) => value + (to[c] - value) * u);

// The points, [x, y, z] each, of the upper edge and then of the lower one, as it hangs at a moment.
function breeze(s) {
    const edge = side => Array.from({length: COLUMNS}, (_, i) => {
        const u = 2 * i / (COLUMNS - 1) - 1, loose = 1 - u ** 4, lean = 0.35 * Math.sin(u * 4.2 - s * 2.1) * loose;
        const half = side * WIDE / 2 * (1 - 0.6 * Math.abs(u) ** 7); // gathered where it is tied
        return [3.6 * Math.sin(u * 6.5 - s * 2.8) * loose + half * Math.sin(lean), HIGH - 4 * (1 - u * u) + half * Math.cos(lean), u * LONG];
    });
    return [...edge(1), ...edge(-1)];
}

// What becomes of it: s seconds after Mouse Agent ran into it => {points, torn}. orb(s): its middle, in x.
function fall(k, hit, orb) {
    let now = breeze(hit), before = breeze(hit - STEP), tore = Infinity;
    const ties = [], tie = (a, b, stiff = 1) => ties.push({a, b, stiff, far: Math.hypot(...now[a].map((value, c) => value - now[b][c])),
        cut: (a % COLUMNS < CUT) !== (b % COLUMNS < CUT)});
    for (let i = 0; i < COLUMNS; i++) {
        tie(i, i + COLUMNS);
        if (i + 1 < COLUMNS)
            [[i, i + 1], [i + COLUMNS, i + COLUMNS + 1], [i, i + COLUMNS + 1], [i + COLUMNS, i + 1]].forEach(([a, b]) => tie(a, b));
        if (i + 3 < COLUMNS) // it doesn't fold sharply
            [[i, i + 3], [i + COLUMNS, i + COLUMNS + 3]].forEach(([a, b]) => tie(a, b, 0.2));
    }

    const step = s => {
        const x = orb(s);
        if (x + 17 > STRETCH)
            tore = Math.min(tore, s);
        const torn = s >= tore, held = n => n % COLUMNS % (COLUMNS - 1) === 0; // at the posts
        const faces = Array.from({length: COLUMNS - 1}, (_, i) => across(now, i));
        const next = now.map((p, n) => {
            if (held(n))
                return [...p];
            const v = p.map((value, c) => (value - before[n][c]) * 0.97), face = faces[Math.min(n % COLUMNS, COLUMNS - 2)];
            const against = DRAG * dot(v, face); // the air holds back what moves flat against it
            return p.map((value, c) => value + v[c] - against * face[c] - (c === 1 ? GRAVITY * STEP * STEP : 0));
        });
        for (let round = 0; round < ROUNDS; round++) {
            for (const {a, b, stiff, far, cut} of ties) {
                if (torn && cut)
                    continue;
                const [p, q] = [next[a], next[b]], [dx, dy, dz] = [q[0] - p[0], q[1] - p[1], q[2] - p[2]];
                const long = Math.hypot(dx, dy, dz) || 1, pulled = held(a) ? 0 : 1, other = held(b) ? 0 : 1;
                const share = stiff * (long - far) / long / (pulled + other || 1), [mine, its] = [share * pulled, share * other];
                p[0] += dx * mine; p[1] += dy * mine; p[2] += dz * mine;
                q[0] -= dx * its; q[1] -= dy * its; q[2] -= dz * its;
            }
            next.forEach((p, n) => {
                const long = Math.hypot(p[0] - x, p[1] - 17, p[2]) || 1;
                if (long < 18.5 && !held(n)) // not into Mouse Agent
                    [x, 17, 0].forEach((middle, c) => (p[c] = middle + (p[c] - middle) / long * 18.5));
                if (p[1] < 0.5) { // on the floor
                    p[1] = 0.5;
                    p[0] = k.mix(p[0], now[n][0], 0.25); // and rubs
                    p[2] = k.mix(p[2], now[n][2], 0.25);
                }
            });
        }
        [before, now] = [now, next];
        return {points: now, torn};
    };

    const moments = [{points: now, torn: false}]; // as far as it has been shown
    return s => {
        const wanted = Math.round(s / STEP);
        while (moments.length <= wanted)
            moments.push(step(hit + moments.length * STEP));
        return moments[wanted];
    };
}

const dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];

// Which way the satin faces between a column and the next one.
function across(points, i) {
    const [a, b, c] = [points[i], points[i + 1], points[i + COLUMNS]];
    const [ux, uy, uz, vx, vy, vz] = [b[0] - a[0], b[1] - a[1], b[2] - a[2], c[0] - a[0], c[1] - a[1], c[2] - a[2]];
    const face = [uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx], long = Math.hypot(...face) || 1;
    return face.map(value => value / long);
}

function satin(k, cr, {points, torn}, finish, near) {
    const [first, last] = near ? [CUT, COLUMNS - 1] : [0, torn ? CUT - 1 : CUT]; // its columns, from and to
    const faces = [];
    for (let i = first; i < last; i++)
        faces.push(across(points, i));
    // How it faces at a column: between its two sides, so that the light goes smoothly along it.
    const facing = i => tone(faces[Math.max(0, i - first - 1)], faces[Math.min(faces.length - 1, i - first)], 0.5);
    // In the picture: i columns along it, and u from its upper edge to its lower one.
    const spot = (i, u) => {
        const n = k.clamp(Math.floor(i), first, last - 1);
        return seen(finish, tone(tone(points[n], points[n + 1], i - n), tone(points[n + COLUMNS], points[n + 1 + COLUMNS], i - n), u));
    };
    // Its color, by how it faces: the satin, its dull side or its hems.
    const ink = (face, [dark, lit, shining]) => {
        const side = Math.sign(dot(face, VIEWER)) / (Math.hypot(...face) || 1);
        return tone(tone(dark, lit, k.ease(k.part(side * dot(face, LIGHT), -0.1, 0.75))), shining, k.part(side * dot(face, SHINE), 0.68, 0.98) ** 1.5);
    };
    const cloth = face => ink(face, dot(face, VIEWER) < 0 ? SATIN : DULL);

    const pieces = [];
    for (let i = first; i < last; i++) {
        for (const from of [i, i + 0.5])
            pieces.push({from, to: from + 0.5, deep: dot(points[i], VIEWER) + dot(points[i + 1 + COLUMNS], VIEWER)});
    }
    pieces.sort((a, b) => a.deep - b.deep); // the farthest first
    for (const {from, to} of pieces) {
        const n = Math.floor(from), face = tone(facing(n), facing(n + 1), from - n + 0.25), over = to + 0.12; // no gap to the next
        const strip = (a, b, fill) => k.shape(cr, [spot(from, a), spot(over, a), spot(over, b), spot(from, b)], fill);
        strip(0, 1, cloth(face));
        strip(0.07, 0.17, ink(face, GOLD));
        strip(0.83, 0.93, ink(face, GOLD));
    }
    if (torn) { // threads where it tore
        const [end, out] = near ? [first, -1] : [last, 1];
        k.shape(cr, [0, 0.12, 0.25, 0.4, 0.52, 0.68, 0.8, 0.92, 1].map((u, n) => spot(end + out * (n % 2 ? 0.7 : -0.1), u)), cloth(facing(end)));
    }
}

// A round thing made on a lathe, as the shapes to fill: [points, color] each.
function turned(k, x, floor, outline, [dark, lit, shining]) {
    const side = u => outline.map(([high, r]) => [x + u * r, floor - high + 0.2 * r * Math.sqrt(1 - u * u)]);
    const STRIPS = 14;
    return Array.from({length: STRIPS}, (_, i) => {
        const [u, v] = [i, i + 1].map(n => Math.sin((n / STRIPS - 0.5) * Math.PI));
        const bright = 1 - Math.abs((u + v) / 2 + 0.35) / 1.35; // the light comes from the left
        return [[...side(u), ...side(Math.min(1, v + 0.06)).reverse()], tone(tone(dark, lit, k.ease(bright * 1.3)), shining, k.part(bright, 0.75, 1))];
    });
}

// The ribbon's two ends at a post: they hang from the knot, cut like a swallow's tail.
// after: seconds since Mouse Agent ran into it, which makes them swing.
function ends(k, cr, x, y, s, after) {
    const jolt = after > 0 ? 0.5 * Math.exp(-2.2 * after) * Math.sin(9 * after) : 0;
    for (const [side, long] of [[1, 15], [-1, 18]]) {
        const swing = side * 0.2 + 0.07 * Math.sin(2.3 * s + side) + jolt;
        // u: across it, from -1 to 1; v: along it.
        const spot = (u, v) => [x + Math.sin(swing) * long * v + side * 1.2 * Math.sin(v * 4 - 2 * s) * v + u * k.mix(1.6, 3.4, k.ease(v * 1.6)),
            y + 1 + Math.cos(swing) * long * v];
        const CUTS = 8;
        for (let i = 0; i < CUTS; i++) {
            const [v, w] = [i / CUTS, (i + 1) / CUTS], bright = 0.6 + 0.4 * Math.sin(v * 5 - 2 * s + side), over = Math.min(1, w + 0.02);
            const low = i === CUTS - 1 ? [spot(1, 1), spot(0, 0.8), spot(-1, 1)] : [spot(1, over), spot(-1, over)];
            k.shape(cr, [spot(-1, v), spot(1, v), ...low], tone(SATIN[0], SATIN[1], bright));
            for (const u of [-0.75, 0.75])
                k.line(cr, [spot(u, v), spot(u, w - (i === CUTS - 1 ? 0.02 : 0))], 0.7, tone(GOLD[0], GOLD[1], bright));
        }
    }
}
