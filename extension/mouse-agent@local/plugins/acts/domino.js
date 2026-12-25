// One push, and all of them fall.

const W = 216, H = 64, F = H - 2, COUNT = 8, GAP = 14, TALL = 30, FIRST = 78, PUSH = 1.4, LAST = PUSH + 0.13 * COUNT + 0.3;

export default {
    title: 'دومینو',
    often: 3,

    play(k) {
        return {
            seconds: LAST + 1.6, width: W, height: H,
            at(s) {
                const x = s < 1 ? k.mix(42, 26, k.ease(k.part(s, 0.3, 0.9))) : k.mix(26, FIRST - 18, k.part(s, 1, PUSH) ** 2);
                return k.stand(x, H, 0, k.rolled(x - 42));
            },
            back(cr, s) {
                for (let i = COUNT - 1; i >= 0; i--) {
                    const from = PUSH + 0.13 * i, lean = i === COUNT - 1 ? Math.PI / 2 : 1.14; // the others lie on the next one
                    k.placed(cr, FIRST + GAP * i + 5, F, lean * k.part(s, from, from + 0.32) ** 2, 1, () => {
                        k.box(cr, -6, -TALL - 1, 7, TALL + 2, 2, k.EDGE);
                        k.box(cr, -5, -TALL, 5, TALL, 1.5, k.rainbow(i / COUNT));
                        for (const y of [6, 11, TALL - 11, TALL - 6])
                            k.ball(cr, -2.5, -y, 1.1, k.WHITE);
                    });
                }
            },
        };
    },
};
