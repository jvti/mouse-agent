// It hangs from a rope, turns, and throws light around.

const W = 264, H = 210, X = W / 2, HANG = 96, UP = 1.2, THERE = 2.6, DOWN = 9, FLOOR = 10.4, BEAMS = 9;
const ROPE = [0.6, 0.62, 0.7, 1];

export default {
    title: 'توپ رقص نور',
    often: 3,

    play(k) {
        const floor = H - 17, high = s => k.ease(k.part(s, UP, THERE)) * (1 - k.ease(k.part(s, DOWN, FLOOR)));
        const at = s => ({x: X, y: k.mix(floor, HANG, high(s)), turn: 80 * (k.clamp(s, UP, FLOOR) - UP)});
        return {
            seconds: FLOOR + 0.9, width: W, height: H, at,
            back(cr, s) {
                const {x, y} = at(s), lit = k.part(s, THERE - 0.4, THERE + 0.4) * (1 - k.part(s, DOWN - 0.6, DOWN));
                for (let i = 0; i < BEAMS; i++) {
                    const a = s * 0.55 + i / BEAMS * 2 * Math.PI, end = side => [x + Math.cos(a + side) * 150, y + Math.sin(a + side) * 150];
                    k.light(cr, x, y, 132, k.rainbow(i / BEAMS), 0.7 * lit, [[x, y], end(-0.1), end(0.1)]);
                }
                const low = (y - 17) * k.ease(k.part(s, 0.3, UP - 0.1)) * (1 - k.ease(k.part(s, FLOOR + 0.1, FLOOR + 0.8)));
                k.line(cr, [[x, 0], [x, low]], 3.4, k.EDGE);
                k.line(cr, [[x, 0], [x, low]], 1.8, ROPE);
                k.box(cr, x - 4, low - 4, 8, 6, 2, ROPE);
            },
        };
    },
};
