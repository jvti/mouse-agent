// Three chicks appear behind it, and walk after it in a row.

const W = 330, H = 64, F = H - 2, FROM = 104, FAR = 206, GO = 1.9;
const DOWN = [1, 0.84, 0.28, 1], WING = [0.96, 0.7, 0.16, 1], BEAK = [0.96, 0.48, 0.14, 1], EYE = [0.15, 0.13, 0.16, 1];

export default {
    title: 'سه تا جوجه پشت سرش',
    often: 3,

    play(k) {
        const there = GO + k.walkSeconds(FAR);
        const chick = (cr, x, size, step) => k.placed(cr, x, F, 0, size, () => { // step: where its legs are, in radians
            const up = Math.abs(Math.sin(step)) * 1.2;
            for (const side of [0, Math.PI]) {
                const foot = 3.2 * Math.sin(step + side), lift = 1.8 * Math.max(0, Math.cos(step + side)) * (step ? 1 : 0);
                k.line(cr, [[0, -6 - up], [foot, -lift], [foot + 2.4, -lift]], 1.5, BEAK);
            }
            k.placed(cr, 0, -up, 0.07 * Math.sin(step), 1, () => {
                for (const [more, body] of [[0.9, k.EDGE], [0, DOWN]]) {
                    k.shape(cr, [[-5 - more, -14 - more], [-11 - more, -16 - more], [-6, -7 + more]], body); // the tail
                    k.oval(cr, -0.5, -10.5, 7.8 + more, 6.4 + more, body);
                    k.ball(cr, 5, -18, 5.2 + more, body);
                }
                k.shape(cr, [[9.4, -19.8], [13.6, -17.6], [9.4, -15.8]], BEAK);
                k.oval(cr, -2, -10.5, 4.2, 3, WING);
                k.ball(cr, 6.8, -19.2, 1, EYE);
            });
        });
        return {
            seconds: there + 1.4, width: W, height: H,
            at(s) {
                const {x, hop} = k.walk(Math.max(0, s - GO), FROM, FROM + FAR);
                return k.stand(x, H, hop, k.rolled(x - FROM));
            },
            front(cr, s) {
                for (const i of [2, 1, 0]) {
                    const from = FROM - 36 - i * 25, {x, done} = k.walk(Math.max(0, s - GO - 0.15 * (i + 1)), from, from + FAR);
                    chick(cr, x, k.ease(k.part(s, 0.5 + i * 0.3, 0.8 + i * 0.3)), x === from || done ? 0 : s * 13 + i);
                }
            },
        };
    },
};
