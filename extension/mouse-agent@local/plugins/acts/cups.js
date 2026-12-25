// It hides in one of three cups, and they change places. You may guess where it is.

const W = 236, H = 112, SLOTS = [46, 118, 190], TALL = 46, UP = 52;
const RED = [0.84, 0.22, 0.27, 1], SHADE = [0.62, 0.13, 0.19, 1], SHINE = [1, 1, 1, 0.22], GOLD = [0.98, 0.78, 0.3, 1];
const DOWN = 1.1, FIRST = 1.6, SWAPS = 7;

export default {
    title: 'گل یا پوچ با سه لیوان',
    often: 3,

    play(k) {
        let t = FIRST;
        const slots = [0, 1, 2]; // where each cup is; Mouse Agent is in cup 1
        const swaps = Array.from({length: SWAPS}, () => {
            const still = Math.floor(Math.random() * 3), [a, b] = [0, 1, 2].filter(cup => cup !== still);
            const swap = {from: t, to: t + 0.5, moves: {[a]: [slots[a], slots[b], 1], [b]: [slots[b], slots[a], -1]}};
            [slots[a], slots[b]] = [slots[b], slots[a]];
            t += 0.6;
            return swap;
        });
        const found = t + 1.2, end = found + 1.8;
        // Where a cup is: x, and how near (1) or far (-1) while it passes another.
        const place = (cup, s) => {
            let at = {x: SLOTS[cup], near: 0};
            for (const {from, to, moves} of swaps) {
                if (s >= from && moves[cup]) {
                    const [a, b, side] = moves[cup], u = k.ease(k.part(s, from, to));
                    at = {x: k.mix(SLOTS[a], SLOTS[b], u), near: side * Math.sin(u * Math.PI)};
                }
            }
            return at;
        };
        return {
            seconds: end, width: W, height: H,
            at: s => ({...k.stand(place(1, s).x, H), opacity: s < FIRST ? 1 - k.part(s, DOWN - 0.1, DOWN) : k.part(s, found, found + 0.1)}),
            front(cr, s) {
                for (const {cup, x, near} of [0, 1, 2].map(cup => ({cup, ...place(cup, s)})).sort((a, b) => a.near - b.near)) {
                    const lift = s < FIRST ? 1 - k.ease(k.part(s, DOWN - 0.4, DOWN)) : cup === 1 ? k.ease(k.part(s, found, found + 0.4)) : 0;
                    const y = H - 3 - UP * lift + (near > 0 ? 2 : 6) * near;
                    k.placed(cr, x, y - TALL / 2, 0, 1 + 0.07 * near, () => {
                        const h = TALL / 2;
                        k.line(cr, [[-16, -h], [16, -h], [22, h - 2], [-22, h - 2], [-16, -h]], 3, k.EDGE);
                        k.shape(cr, [[-16, -h], [16, -h], [22, h], [-22, h]], RED);
                        k.shape(cr, [[7, -h], [16, -h], [22, h], [11, h]], SHADE);
                        k.shape(cr, [[-11, -h + 4], [-7, -h + 4], [-10, h - 10], [-15, h - 10]], SHINE);
                        k.box(cr, -17, -h - 2, 34, 4, 2, GOLD);
                        k.box(cr, -24, h - 5, 48, 5, 2.5, GOLD);
                    });
                }
            },
        };
    },
};
