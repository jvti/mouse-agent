// It falls through the floor and out of the air above, faster and faster.

const W = 100, H = 200, X = W / 2, TOP = 14;
const BLUE = [0.15, 0.55, 1, 1], ORANGE = [1, 0.52, 0.1, 1], DEEP = [0.05, 0.06, 0.18, 1];
const SINK = 1.1, PULL = 420, FASTEST = 640, FALLS = 7;

export default {
    title: 'افتادن توی پورتال',
    often: 3,

    play(k) {
        const floor = H - 17, deep = floor - TOP;
        let t = SINK + 0.2, speed = 80;
        const falls = Array.from({length: FALLS}, () => {
            const from = t, v = speed;
            speed = Math.min(FASTEST, Math.sqrt(v * v + 2 * PULL * deep));
            t += 2 * deep / (v + speed);
            return {from, to: t, v, gain: (speed - v) / (t - from)};
        });
        const land = t, last = falls.at(-1).from;
        // A hole with a rim of light; open: how far, 0 to 1.
        const portal = (cr, y, ink, open, s) => {
            const [a, b] = [27 * open, 5.5 * open];
            if (open <= 0)
                return;
            k.light(cr, X, y, a * 1.6, ink, 0.5);
            k.oval(cr, X, y, a, b, ink);
            k.oval(cr, X, y, a * 0.82, b * 0.66, DEEP);
            for (const i of [0, 1, 2])
                k.oval(cr, X, y, a * 0.91, b * 0.83, k.WHITE, {width: 1.3, from: s * 5 + i * 2.1, to: s * 5 + i * 2.1 + 0.9, opacity: 0.8});
        };
        const below = s => k.ease(k.part(s, 0.6, 1)) * (1 - k.ease(k.part(s, last - 0.05, last + 0.15)));
        return {
            seconds: land + 1.4, width: W, height: H,
            at(s) {
                if (s < SINK + 0.2) {
                    const u = k.part(s, SINK, SINK + 0.2);
                    return {x: X, y: floor + 10 * u * u, opacity: 1 - u};
                }
                const fall = falls.find(({to}) => s < to);
                if (!fall)
                    return k.stand(X, H, k.bounce(s, land, 12));
                const u = s - fall.from, y = TOP + fall.v * u + fall.gain * u * u / 2;
                return {x: X, y, opacity: Math.min(k.part(y, TOP, TOP + 26), fall.from === last ? 1 : 1 - k.part(y, floor - 24, floor))};
            },
            back(cr, s) {
                portal(cr, H - 6, BLUE, below(s), s);
                portal(cr, 7, ORANGE, k.ease(k.part(s, 0.6, 1)) * (1 - k.ease(k.part(s, last + 0.2, last + 0.5))), -s);
            },
            front: (cr, s) => k.oval(cr, X, H - 6, 27 * below(s), 5.5 * below(s), BLUE, {width: 2, from: 0, to: Math.PI}), // its near rim
        };
    },
};
