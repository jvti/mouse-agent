// A ride on a flying carpet.

const H = 136, MAT = 78, LOW = H - 5, HIGH = 60, HALF = 37, SEAT = 21;
const RED = [0.74, 0.13, 0.2, 1], NAVY = [0.13, 0.17, 0.42, 1], CREAM = [0.98, 0.9, 0.72, 1], GOLD = [0.95, 0.72, 0.26, 1], TEAL = [0.15, 0.6, 0.58, 1];
const PATTERN = [[0, 2.6, CREAM], [0, 1.4, TEAL], [-12, 1.5, GOLD], [12, 1.5, GOLD], [-21, 1.9, CREAM], [21, 1.9, CREAM], [-29, 1.2, GOLD], [29, 1.2, GOLD]];
const ON = 1.1, GO = 1.6, SPEED = 85;

export default {
    title: 'قالیچهٔ پرنده',
    often: 3,

    play(k) {
        const far = k.clamp(k.room - 110, 160, 420), lands = GO + far / SPEED + 1, off = lands + 0.4, W = MAT + far + 80;
        const air = s => k.ease(k.part(s, GO, GO + 1.4)) * (1 - k.ease(k.part(s, lands - 1.4, lands)));
        const mat = s => ({x: MAT + far * k.ease(k.part(s, GO, lands)), y: k.mix(LOW, HIGH + 7 * Math.sin((s - GO) * 2), air(s))});
        return {
            seconds: off + 1.2, width: W, height: H,
            at(s) {
                if (s < ON)
                    return k.jump(s, 0.5, ON, [20, H - 17], [MAT, LOW - SEAT], 20);
                if (s > off)
                    return k.jump(s, off, off + 0.5, [MAT + far, LOW - SEAT], [W - 20, H - 17], 16);
                const {x, y} = mat(s);
                return {x, y: y - SEAT};
            },
            back(cr, s) {
                const {x, y} = mat(s), wave = px => 3.4 * air(s) * Math.sin(px * 0.09 - s * 7) * (0.35 + Math.abs(px) / 74);
                const band = (half, thick) => {
                    const line = Array.from({length: 13}, (_, i) => half * (i / 6 - 1));
                    return [...line.map(px => [px, wave(px) - thick]), ...line.reverse().map(px => [px, wave(px) + thick])];
                };
                k.placed(cr, x, y, 0, 1, () => {
                    for (const side of [-HALF, HALF]) { // its fringe
                        for (const py of [-2.5, 0, 2.5])
                            k.line(cr, [[side, wave(side) + py], [side * 1.14, wave(side) + py]], 1.4, CREAM);
                    }
                    k.shape(cr, band(HALF + 1, 5), k.EDGE);
                    k.shape(cr, band(HALF, 4), NAVY);
                    k.shape(cr, band(HALF - 4, 2.7), RED);
                    for (const [px, r, ink] of PATTERN)
                        k.oval(cr, px, wave(px), r * 1.9, r, ink);
                });
            },
        };
    },
};
