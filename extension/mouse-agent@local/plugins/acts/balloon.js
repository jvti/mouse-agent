// A balloon takes it up, and down again.

const W = 110, H = 222, X = W / 2, RED = [0.94, 0.3, 0.36, 1], SHINE = [1, 1, 1, 0.55], STRING = [0.93, 0.93, 0.96, 0.9], UP = 0.6, DOWN = 8.6;

export default {
    title: 'پرواز با بادکنک',

    play(k) {
        const at = s => {
            const air = Math.sin(k.ease(k.part(s, UP, DOWN)) * Math.PI);
            return {x: X + 11 * air * Math.sin(s * 1.3), y: H - 17 - 112 * air};
        };
        return {
            seconds: DOWN + 0.8, width: W, height: H, at,
            back(cr, s) {
                const {x, y} = at(s), top = at(s - 0.25).x, by = y - 62; // the balloon follows a little later
                for (const [width, ink] of [[2.6, k.EDGE], [1.3, STRING]])
                    k.curve(cr, [x, y - 15], [x, y - 30], [top, by + 21], width, ink);
                k.oval(cr, top, by, 17, 21, RED);
                k.line(cr, [[top - 2.5, by + 23], [top + 2.5, by + 23], [top, by + 20]], 2, RED);
                k.oval(cr, top - 6, by - 8, 3.5, 6, SHINE);
            },
        };
    },
};
