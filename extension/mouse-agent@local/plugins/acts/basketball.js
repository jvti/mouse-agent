// Mouse Agent is the ball, and goes in.

const W = 236, H = 216, RIM = {x: 172, y: 84, rx: 24, ry: 6};
const POLE = [0.45, 0.47, 0.53, 1], BOARD = [0.97, 0.97, 0.98, 1], ORANGE = [0.96, 0.45, 0.13, 1], NET = [0.94, 0.95, 1, 0.95];
const GO = 1, IN = 2, LAND = 2.8;

export default {
    title: 'پریدن توی سبد بسکتبال',

    play(k) {
        const floor = H - 17;
        return {
            seconds: LAND + 1.4, width: W, height: H,
            at: s => k.steps(s,
                [GO, () => k.stand(50, H)],
                [IN, () => k.jump(s, GO, IN, [50, floor], [RIM.x, RIM.y], 46)],
                [LAND, () => { // through the net, which holds it a little
                    const u = k.part(s, IN, LAND);
                    return {x: RIM.x, y: u < 0.45 ? k.mix(RIM.y, RIM.y + 34, u / 0.45) : k.mix(RIM.y + 34, floor, ((u - 0.45) / 0.55) ** 2)};
                }],
                [Infinity, () => k.stand(RIM.x, H, k.bounce(s, LAND, 16))]),
            back(cr) {
                k.oval(cr, 222, H - 2, 14, 2.5, [0, 0, 0, 0.2]);
                k.line(cr, [[222, H - 3], [222, 74]], 6, POLE);
                k.line(cr, [[222, 78], [203, 66]], 4, POLE);
                k.box(cr, 197, 19, 9, 64, 3.5, k.EDGE);
                k.box(cr, 198, 20, 7, 62, 2.5, BOARD);
                k.box(cr, 199.5, 44, 4, 24, 1, ORANGE);
                k.line(cr, [[198, RIM.y], [RIM.x + RIM.rx, RIM.y]], 4, ORANGE);
                k.oval(cr, RIM.x, RIM.y, RIM.rx, RIM.ry, ORANGE, {width: 3, from: Math.PI, to: 2 * Math.PI}); // its far side
            },
            front(cr, s) {
                const through = Math.sin(k.part(s, IN, IN + 0.5) * Math.PI); // it makes the net longer and wider
                const long = 34 + 12 * through, narrow = 0.62 + 0.2 * through;
                const top = i => RIM.x + RIM.rx * (i / 3 - 1), low = i => RIM.x + RIM.rx * narrow * (i / 3 - 1);
                const net = i => RIM.y + RIM.ry * Math.sqrt(1 - (i / 3 - 1) ** 2), middle = RIM.y + 3 + long / 2, end = RIM.y + 3 + long;
                for (const [width, ink] of [[2.6, k.EDGE], [1.4, NET]]) {
                    for (let i = 0; i < 6; i++) {
                        k.line(cr, [[top(i), net(i)], [k.mix(top(i + 1), low(i + 1), 0.5), middle], [low(i), end]], width, ink);
                        k.line(cr, [[top(i + 1), net(i + 1)], [k.mix(top(i), low(i), 0.5), middle], [low(i + 1), end]], width, ink);
                    }
                }
                k.oval(cr, RIM.x, RIM.y, RIM.rx, RIM.ry, ORANGE, {width: 3, from: 0, to: Math.PI}); // its near side, before Mouse Agent
            },
        };
    },
};
