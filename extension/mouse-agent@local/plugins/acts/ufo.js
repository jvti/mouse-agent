// A flying saucer picks it up and puts it down somewhere else.

const W = 260, H = 180, FROM = 62, TO = 198, HIGH = 30, HATCH = HIGH + 8;
const BODY = [0.66, 0.7, 0.8, 1], BELLY = [0.42, 0.46, 0.58, 1], GLASS = [0.5, 0.88, 0.85, 0.75], LAMP = [1, 0.9, 0.4, 1], RAY = [0.55, 1, 0.65, 1];
const COME = 1.4, IN = 3.2, MOVE = 3.6, THERE = 5.2, OUT = 7, AWAY = 7.4;

export default {
    title: 'سوار شدن به بشقاب‌پرنده',
    often: 3,

    play(k) {
        const floor = H - 17;
        const ship = s => s < MOVE ? k.mix(-50, FROM, k.ease(k.part(s, 0.2, COME)))
            : s < AWAY ? k.mix(FROM, TO, k.ease(k.part(s, MOVE, THERE))) : k.mix(TO, W + 50, k.part(s, AWAY, AWAY + 0.8) ** 2);
        const at = s => {
            const up = k.ease(k.part(s, COME + 0.4, IN)) * (1 - k.ease(k.part(s, THERE + 0.2, OUT))), y = k.mix(floor, HATCH, up);
            return {x: s < MOVE ? FROM : s < THERE ? ship(s) : TO, y, opacity: k.part(y, HATCH + 6, HATCH + 26)};
        };
        const beam = (cr, s, opacity) => {
            const x = ship(s), lit = k.part(s, COME, COME + 0.3) * (1 - k.part(s, IN, IN + 0.3)) + k.part(s, THERE, THERE + 0.3) * (1 - k.part(s, OUT, OUT + 0.3));
            for (const wide of [1, 0.72, 0.42])
                k.shape(cr, [[x - 15 * wide, HIGH + 8], [x + 15 * wide, HIGH + 8], [x + 42 * wide, H - 1], [x - 42 * wide, H - 1]], RAY, opacity * lit);
        };
        return {
            seconds: AWAY + 1.3, width: W, height: H, at,
            back: (cr, s) => beam(cr, s, 0.17),
            front(cr, s) {
                beam(cr, s, 0.07);
                k.placed(cr, ship(s), HIGH, 0, 1, () => {
                    k.oval(cr, 0, -6, 17, 16, GLASS, {from: Math.PI, to: 2 * Math.PI});
                    k.oval(cr, 0, -6, 14, 13, [1, 1, 1, 0.8], {from: Math.PI * 1.15, to: Math.PI * 1.4, width: 1.6});
                    k.oval(cr, 0, 4, 26, 9, BELLY);
                    k.oval(cr, 0, 0, 43, 10.5, k.EDGE);
                    k.oval(cr, 0, 0, 42, 9.5, BODY);
                    k.oval(cr, 0, -4, 24, 4, [1, 1, 1, 0.35]);
                    for (let i = -3; i <= 3; i++)
                        k.ball(cr, i * 11, 3 - Math.abs(i) * 0.8, 2.4, LAMP);
                });
            },
        };
    },
};
