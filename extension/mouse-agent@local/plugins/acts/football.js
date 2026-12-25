// It keeps a football in the air.

const W = 80, H = 124, X = W / 2, R = 9, HOP = 6, PULL = 520, TOUCHES = [34, 48, 28, 54, 36]; // how high it goes
const BALL = [0.98, 0.98, 0.98, 1], PATCH = [0.15, 0.16, 0.2, 1];

export default {
    title: 'روپایی زدن با توپ',

    play(k) {
        const low = H - 34 - HOP - R; // the ball where it is hit
        let t = 1;
        const touches = TOUCHES.map(height => {
            const from = t;
            t += 2 * Math.sqrt(2 * height / PULL);
            return {from, to: t, height};
        });
        const end = t;
        return {
            seconds: end + 0.9, width: W, height: H,
            at: s => k.stand(X, H, HOP * Math.max(0, ...touches.map(({from}) => Math.sin(k.part(s, from - 0.14, from + 0.14) * Math.PI)))),
            front(cr, s) { // it comes from above, and stays on its head
                const now = touches.find(({from, to}) => s >= from && s < to), u = now ? k.part(s, now.from, now.to) : 0;
                const y = s < 1 ? k.mix(-R, low, k.part(s, 0.5, 1) ** 2) : now ? low - now.height * 4 * u * (1 - u) : low + HOP * k.part(s, end, end + 0.12);
                k.placed(cr, X, y, Math.min(s, end) * 3, 1, () => {
                    k.ball(cr, 0, 0, R + 0.7, k.EDGE);
                    k.ball(cr, 0, 0, R, BALL);
                    k.ball(cr, 0, 0, 3, PATCH);
                    for (let i = 0; i < 5; i++) {
                        const a = i / 5 * 2 * Math.PI;
                        k.line(cr, [[Math.cos(a) * 3, Math.sin(a) * 3], [Math.cos(a) * 6, Math.sin(a) * 6]], 1, PATCH);
                        k.ball(cr, Math.cos(a) * 7.2, Math.sin(a) * 7.2, 1.7, PATCH);
                    }
                });
            },
        };
    },
};
