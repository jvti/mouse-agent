// A nap under a blanket.

const W = 150, H = 92, MAT = H - 13, HEAD = 92, LIE = 1.5, WAKE = 11;
const WOOD = [0.5, 0.34, 0.24, 1], SHEET = [0.95, 0.95, 0.98, 1], PILLOW = [1, 1, 1, 1], BLANKET = [0.47, 0.4, 0.78, 1], STRIPE = [0.62, 0.56, 0.9, 1];

export default {
    title: 'چرت زدن زیر پتو',

    play(k) {
        const start = [20, H - 17], bed = [HEAD, MAT - 17];
        const breath = s => (1 - Math.cos((s - LIE) * 1.7)) * k.part(s, LIE + 0.5, LIE + 1.5) * (1 - k.part(s, WAKE - 1, WAKE));
        const at = s => k.steps(s,
            [0.7, () => k.stand(20, H)],
            [LIE - 0.2, () => k.jump(s, 0.7, LIE - 0.2, start, bed, 18)],
            [WAKE + 0.6, () => k.stand(HEAD, MAT, breath(s))],
            [WAKE + 1.2, () => k.jump(s, WAKE + 0.6, WAKE + 1.2, bed, start, 14)],
            [Infinity, () => k.stand(20, H)]);
        return {
            seconds: WAKE + 1.9, width: W, height: H, at,
            back(cr) {
                k.oval(cr, 90, H - 2, 52, 3, [0, 0, 0, 0.18]);
                k.box(cr, 136, H - 44, 7, 41, 3, WOOD); // the head end
                k.box(cr, 40, H - 24, 6, 21, 3, WOOD);
                k.box(cr, 42, H - 14, 98, 6, 2, WOOD);
                k.box(cr, 44, MAT - 5, 94, 9, 4.5, k.EDGE);
                k.box(cr, 45, MAT - 4, 92, 8, 4, SHEET);
                k.box(cr, 101, MAT - 15, 34, 15, 7.5, k.EDGE);
                k.box(cr, 102, MAT - 14, 32, 13, 6.5, PILLOW);
            },
            front(cr, s) { // pulled up from the foot of the bed
                const c = k.ease(k.part(s, LIE, LIE + 0.9)) * (1 - k.ease(k.part(s, WAKE, WAKE + 0.4)));
                if (c <= 0)
                    return;
                const top = at(s).y, right = k.mix(54, HEAD + 15, c);
                cr.newPath();
                cr.moveTo(46, MAT + 4);
                cr.curveTo(44, MAT - 12, 58, MAT - 13, Math.min(66, right), MAT - 12);
                cr.curveTo(right - 18, top - 1, right - 8, top, right, top + 5);
                cr.lineTo(right + 2, MAT + 4);
                cr.closePath();
                k.color(cr, BLANKET);
                cr.fillPreserve();
                cr.save();
                cr.clip();
                for (let x = 50; x < right; x += 14)
                    k.line(cr, [[x, MAT - 30], [x - 4, MAT + 6]], 4, STRIPE);
                cr.restore();
            },
        };
    },
};
