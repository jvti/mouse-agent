// Higher each time, with a somersault at the top.

const W = 150, H = 184, X = 88, BED = H - 24, FALL = 560; // px/s², a soft kind of gravity
const FRAME = [0.3, 0.42, 0.75, 1], LEG = [0.5, 0.53, 0.6, 1], MAT = [0.16, 0.17, 0.22, 1];
const JUMPS = [[36, 0], [68, 0], [108, 1], [50, 0]]; // how high, and how many turns

export default {
    title: 'ترامپولین با پشتک',

    play(k) {
        const on = [X, BED - 17], start = [18, H - 17];
        let t = 1.1;
        const jumps = JUMPS.map(([height, turns]) => {
            const from = t;
            t += 2 * Math.sqrt(2 * height / FALL);
            return {from, to: t, height, turns};
        });
        const end = t;
        const dip = s => { // how far the mat gives under it
            const at = [1.1, ...jumps.map(({to}) => to)].findLast(at => s >= at);
            return at === undefined ? 0 : 8 * Math.exp(-(s - at) * 9) * Math.cos((s - at) * 20);
        };
        return {
            seconds: end + 1.3, width: W, height: H,
            at(s) {
                const jump = jumps.find(({from, to}) => s >= from && s < to), u = jump ? k.part(s, jump.from, jump.to) : 0;
                return k.steps(s,
                    [0.6, () => k.stand(18, H)],
                    [1.1, () => k.jump(s, 0.6, 1.1, start, on, 18)],
                    [end, () => ({x: X, y: on[1] - jump.height * 4 * u * (1 - u), turn: 360 * jump.turns * k.ease(u)})],
                    [end + 0.5, () => k.jump(s, end, end + 0.5, on, start, 18)],
                    [Infinity, () => k.stand(18, H)]);
            },
            back(cr, s) {
                k.oval(cr, X, H - 2, 50, 3, [0, 0, 0, 0.18]);
                for (const [x, lean] of [[-40, -3], [-14, 0], [14, 0], [40, 3]])
                    k.line(cr, [[X + x, BED + 4], [X + x + lean, H - 3]], 3.5, LEG);
                k.curve(cr, [X - 42, BED + 1], [X, BED + 1 + 2 * dip(s)], [X + 42, BED + 1], 4, MAT);
                k.line(cr, [[X - 52, BED + 2], [X - 42, BED + 2]], 6, FRAME);
                k.line(cr, [[X + 42, BED + 2], [X + 52, BED + 2]], 6, FRAME);
            },
        };
    },
};
