// A ride on a roller coaster with a loop.

const W = 396, H = 206, LOW = H - 7, SEAT = 22; // SEAT: from the track to its middle
const TRACK = [0.9, 0.27, 0.32, 1], POST = [0.62, 0.65, 0.74, 1], CART = [0.98, 0.74, 0.2, 1], TRIM = [0.83, 0.5, 0.1, 1], WHEEL = [0.2, 0.2, 0.27, 1];
const PULL = 330, CHAIN = 58, CREST = 34, LOOP = {x: 236, r: 43, wide: 20}, GO = 1.6;

export default {
    title: 'ترن هوایی با حلقه',
    often: 3,

    play(k) {
        const points = [[62, LOW], [76, LOW]];
        const bend = (x1, y1) => { // on to a place, level at both ends
            const [x0, y0] = points.at(-1), half = (x0 + x1) / 2;
            for (let i = 1; i <= 20; i++) {
                const u = i / 20, v = 1 - u;
                points.push([v ** 3 * x0 + 3 * v * u * half + u ** 3 * x1, k.mix(y0, y1, k.ease(u))]);
            }
        };
        bend(138, CREST);
        const summit = k.route(points).long;
        bend(LOOP.x - LOOP.wide / 2, LOW);
        for (let i = 1; i <= 48; i++) {
            const a = i / 48 * 2 * Math.PI;
            points.push([LOOP.x + LOOP.wide * (i / 48 - 0.5) + LOOP.r * Math.sin(a), LOW - LOOP.r + LOOP.r * Math.cos(a)]);
        }
        points.push([342, LOW]);
        const posts = [106, 138, 172].map(x => [x, points.find(([px]) => px >= x)[1], x]);
        const way = k.route(points);
        // When it is how far: slowly up the chain, then as fast as the height it lost makes it.
        const times = [[GO, 0]];
        for (let d = 2; d <= way.long; d += 2) {
            const fast = Math.sqrt(CHAIN ** 2 + 2 * PULL * Math.max(0, way.at(d).y - CREST)), brake = Math.sqrt(k.clamp((way.long - d) / 80, 0.02));
            times.push([times.at(-1)[0] + 2 / (d < summit ? CHAIN : fast * brake), d]);
        }
        const stop = times.at(-1)[0], out = stop + 0.4;
        const cart = s => {
            const i = times.findIndex(([t]) => t > s);
            return way.at(i < 0 ? way.long : i === 0 ? 0 : k.mix(times[i - 1][1], times[i][1], k.part(s, times[i - 1][0], times[i][0])));
        };
        const seated = s => {
            const {x, y, angle} = cart(s);
            return {x: x + Math.sin(angle) * SEAT, y: y - Math.cos(angle) * SEAT, turn: angle * 180 / Math.PI};
        };
        const floor = H - 17, first = seated(0), last = seated(stop);
        return {
            seconds: out + 1.4, width: W, height: H,
            at: s => k.steps(s,
                [0.6, () => k.stand(19, H)],
                [1.15, () => k.jump(s, 0.6, 1.15, [19, floor], [first.x, first.y], 24)],
                [out, () => seated(s)],
                [out + 0.55, () => k.jump(s, out, out + 0.55, [last.x, last.y], [W - 18, floor], 20)],
                [Infinity, () => k.stand(W - 18, H)]),
            back(cr) {
                for (const [x, top, foot] of [...posts, [LOOP.x + LOOP.r - 4, LOW - LOOP.r, LOOP.x + LOOP.r + 6]])
                    k.line(cr, [[x, top], [foot, H - 2]], 3, POST);
                k.line(cr, points, 6.4, k.EDGE);
                k.line(cr, points, 4.6, TRACK);
                k.line(cr, points, 1.2, [1, 1, 1, 0.55]);
            },
            front(cr, s) {
                const {x, y, angle} = cart(s);
                k.placed(cr, x, y, angle, 1, () => {
                    for (const side of [-12, 12]) {
                        k.ball(cr, side, -5, 4.6, WHEEL);
                        k.ball(cr, side, -5, 1.6, POST);
                    }
                    k.shape(cr, [[-23, -24], [-18, -24], [-16, -18], [17, -18], [22, -13], [20, -6], [-20, -6]], k.EDGE);
                    k.shape(cr, [[-22, -23], [-18, -23], [-16, -17], [17, -17], [21, -12], [19, -7], [-19, -7]], CART);
                    k.line(cr, [[-18, -10], [18, -10]], 2, TRIM);
                });
            },
        };
    },
};
