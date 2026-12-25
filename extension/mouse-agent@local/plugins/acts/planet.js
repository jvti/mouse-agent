// It becomes a planet: a ring, and a moon going round.

const W = 140, H = 136, X = W / 2, Y = 60, UP = 0.6, THERE = 2, DOWN = 8.4, FLOOR = 9.8;
const RING = [0.96, 0.8, 0.52, 1], RING2 = [0.8, 0.58, 0.4, 1], MOON = [0.8, 0.8, 0.86, 1], CRATER = [0.62, 0.62, 0.7, 1];

export default {
    title: 'سیاره شدن',
    often: 3,

    play(k) {
        const at = s => ({x: X, y: k.mix(H - 17, Y, k.ease(k.part(s, UP, THERE)) * (1 - k.ease(k.part(s, DOWN, FLOOR))))});
        // The half of the ring and the moon that is before it, or behind.
        const half = (cr, s, near) => {
            const {x, y} = at(s), shown = k.part(s, THERE - 0.3, THERE + 0.4) * (1 - k.part(s, DOWN - 0.5, DOWN));
            const a = (s - THERE) * 1.4, [from, to] = near ? [0, Math.PI] : [Math.PI, 2 * Math.PI];
            k.together(cr, shown, () => k.placed(cr, x, y, -0.32, 1, () => {
                k.oval(cr, 0, 0, 33, 8, k.EDGE, {width: 5.4, from, to});
                k.oval(cr, 0, 0, 33, 8, RING, {width: 4, from, to});
                k.oval(cr, 0, 0, 27.5, 6.2, RING2, {width: 2, from, to});
                if (Math.sin(a) > 0 === near) {
                    const [mx, my] = [54 * Math.cos(a), 16 * Math.sin(a)];
                    k.ball(cr, mx, my, 6.8, k.EDGE);
                    k.ball(cr, mx, my, 6, MOON);
                    k.ball(cr, mx - 2, my - 1, 1.6, CRATER);
                    k.ball(cr, mx + 2, my + 2, 1.1, CRATER);
                }
            }));
        };
        return {
            seconds: FLOOR + 0.6, width: W, height: H, at,
            back: (cr, s) => half(cr, s, false),
            front: (cr, s) => half(cr, s, true),
        };
    },
};
