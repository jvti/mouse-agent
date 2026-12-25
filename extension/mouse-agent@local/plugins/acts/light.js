// It draws a picture in the air with light, another one each time. Then the picture fades.

const W = 196, H = 214, SPEED = 220;
const mirrored = points => points.map(([x, y]) => [100 - x, y]).reverse();
const WING = [[50, 48], [62, 18], [86, 6], [95, 26], [82, 48], [50, 54]], LOWER = [[50, 54], [78, 60], [82, 80], [66, 92], [50, 60]];
// The pictures, 100 × 100. A picture is some lines; a line is parts that meet in corners.
const PICTURES = [
    [[[[50, 92], [22, 66], [6, 42], [10, 18], [30, 10], [50, 28]], [[50, 28], [70, 10], [90, 18], [94, 42], [78, 66], [50, 92]]]], // a heart
    [[[[50, 4], [78, 92]], [[78, 92], [4, 37]], [[4, 37], [96, 37]], [[96, 37], [22, 92]], [[22, 92], [50, 4]]]], // a star
    [ // a cat
        [[[50, 94], [24, 86], [9, 62], [12, 36], [13, 6]], [[13, 6], [36, 22]], [[36, 22], [50, 20], [64, 22]], [[64, 22], [87, 6]], [[87, 6], [88, 36], [91, 62], [76, 86], [50, 94]]],
        [[[26, 50], [33, 42], [40, 50]]], [[[60, 50], [67, 42], [74, 50]]],
        [[[36, 70], [43, 77], [50, 68]], [[50, 68], [57, 77], [64, 70]]],
    ],
    [[WING, LOWER, mirrored(LOWER), mirrored(WING)], [[[40, 12], [44, 30], [50, 48]], [[50, 48], [56, 30], [60, 12]]]], // a butterfly
    [ // a flower: petals, stem and a leaf
        [Array.from({length: 61}, (_, i) => {
            const a = i / 60 * 2 * Math.PI, far = 20 + 11 * Math.cos(5 * a);
            return [50 + far * Math.sin(a), 34 + far * Math.cos(a)];
        })],
        [[[50, 66], [47, 80], [50, 98]], [[50, 98], [60, 80], [78, 74]], [[78, 74], [72, 90], [50, 98]]],
    ],
    [ // a fish
        [[[74, 50], [52, 26], [24, 30], [5, 52], [24, 74], [52, 76], [74, 50]], [[74, 50], [84, 34], [97, 26]], [[97, 26], [90, 50], [97, 76]], [[97, 76], [84, 66], [74, 50]]],
        [Array.from({length: 13}, (_, i) => [25 + 3.5 * Math.cos(i / 2), 44 + 3.5 * Math.sin(i / 2)])],
    ],
];

export default {
    title: 'نقاشی با نور',
    often: 3,

    play(k) {
        const home = [W / 2, H - 17], picture = PICTURES[Math.floor(Math.random() * PICTURES.length)];
        // Its way: from line to line through the air, and along each.
        const moves = [], pieces = [];
        let t = 0.5, from = home, done = 0;
        const fly = to => {
            const seconds = 0.15 + Math.hypot(to[0] - from[0], to[1] - from[1]) / 250;
            moves.push({from: t, to: t + seconds, a: from, b: to});
            t += seconds;
            from = to;
        };
        for (const parts of picture) {
            const points = parts.flatMap(part => k.smooth(part.map(([x, y]) => [22 + x * 1.52, 18 + y * 1.4])));
            const way = k.route(points);
            fly(points[0]);
            moves.push({from: t, to: t + way.long / SPEED, way});
            for (let d = 0; d < way.long; d += 18) {
                pieces.push({at: t + d / SPEED, ink: k.rainbow((done + d) * 0.0019),
                    line: [0, 4.5, 9, 13.5, 18].map(more => way.at(d + more)).map(({x, y}) => [x, y])});
            }
            done += way.long;
            t += way.long / SPEED;
            from = points.at(-1);
        }
        fly(home);
        const fade = t + 1.6, end = fade + 1;
        return {
            seconds: end, width: W, height: H,
            at(s) {
                const move = moves.find(m => s >= m.from && s < m.to);
                if (!move)
                    return k.stand(W / 2, H);
                if (move.way) {
                    const {x, y} = move.way.at((s - move.from) * SPEED);
                    return {x, y};
                }
                const u = k.ease(k.part(s, move.from, move.to));
                return {x: k.mix(move.a[0], move.b[0], u), y: k.mix(move.a[1], move.b[1], u)};
            },
            back(cr, s) {
                const lit = pieces.filter(({at}) => at <= s), left = 1 - k.part(s, fade, end - 0.1);
                for (const [width, strength] of [[13, 0.25], [6, 0.95]]) {
                    k.together(cr, strength * left, () => {
                        for (const {line, ink} of lit)
                            k.line(cr, line, width, ink);
                    });
                }
                for (const {line} of lit)
                    k.line(cr, line, 1.8, k.WHITE, 0.9 * left);
            },
        };
    },
};
