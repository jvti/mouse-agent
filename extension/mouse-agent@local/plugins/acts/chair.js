// It sits in an armchair for a while.

const CLOTH = [0.85, 0.45, 0.33, 1], DARK = [0.68, 0.32, 0.24, 1], WOOD = [0.42, 0.28, 0.2, 1];
const W = 154, H = 92, SEAT = H - 27, X = 106, UP = 1.2, DOWN = 8;

export default {
    title: 'نشستن روی صندلی',

    play(k) {
        const start = [20, H - 17], seat = [X, SEAT - 17];
        return {
            seconds: DOWN + 1.3, width: W, height: H,
            at: s => k.steps(s,
                [0.6, () => k.stand(20, H)],
                [UP, () => k.jump(s, 0.6, UP, start, seat, 22)],
                [DOWN, () => k.stand(X, SEAT, k.bounce(s, UP, 4))],
                [DOWN + 0.6, () => k.jump(s, DOWN, DOWN + 0.6, seat, start, 16)],
                [Infinity, () => k.stand(20, H)]),
            back(cr) {
                k.oval(cr, X, H - 2, 38, 3, [0, 0, 0, 0.18]);
                for (const side of [-1, 1])
                    k.line(cr, [[X + side * 24, H - 10], [X + side * 26, H - 3]], 5, WOOD);
                k.box(cr, X - 25, H - 80, 50, 64, 15, DARK); // the back of it
                k.box(cr, X - 20, H - 75, 40, 52, 11, CLOTH);
                for (const [x, y] of [[-9, -60], [9, -60], [0, -48]])
                    k.ball(cr, X + x, H + y, 1.7, DARK);
                k.box(cr, X - 27, SEAT - 3, 54, 19, 6, CLOTH); // the seat
            },
            front(cr) {
                for (const side of [-1, 1]) { // the arms, before it
                    k.box(cr, X + side * 29 - 6, SEAT - 13, 12, 32, 6, DARK);
                    k.ball(cr, X + side * 29, SEAT - 8, 4, CLOTH);
                }
            },
        };
    },
};
