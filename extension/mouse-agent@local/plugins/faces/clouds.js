// The glowing orb: a sphere of soft drifting clouds, red when something is urgent.
// As a man it has a few slow, heavy clouds and a firm rim; as a woman more and lighter clouds, a fine
// rim and a small sparkle. Its color is a plugin of its own (plugins/colors), chosen for each gender;
// the colors here are for when there is none.

import Cairo from 'cairo';

// light, deep: the two ends of its color; clouds: how many, how big, how fast; rim: its edge.
const STYLES = {
    '': {light: [0.66, 0.86, 1.0], deep: [0.1, 0.4, 0.97], glow: '80, 150, 255',
        clouds: 3, size: 0.6, speed: 1, white: 0.8, rim: null, sparkle: false},
    male: {light: [0.5, 0.72, 0.95], deep: [0.04, 0.16, 0.5], glow: '40, 100, 220',
        clouds: 2, size: 0.66, speed: 0.75, white: 0.6, rim: [0.02, 0.08, 0.3, 0.9, 0.07], sparkle: false},
    female: {light: [1.0, 0.86, 0.95], deep: [0.82, 0.38, 0.78], glow: '255, 140, 210',
        clouds: 4, size: 0.48, speed: 1.2, white: 0.85, rim: [1, 1, 1, 0.55, 0.035], sparkle: true},
};
const ALERT = {light: [1.0, 0.66, 0.5], deep: [0.86, 0.17, 0.12], glow: '235, 80, 60'};

const styleOf = (mood, gender, color) => {
    const {light, deep, glow} = color ?? {};
    const st = {...STYLES[gender] ?? STYLES[''], ...color ? {light, deep, glow} : {}, ...mood === 'alert' ? ALERT : {}};
    // A man's firm rim is a darker tone of his color.
    if (gender === 'male' && st.rim)
        st.rim = [...st.deep.map(c => c * 0.45), ...st.rim.slice(3)];
    return st;
};

export default {
    title: 'گوی ابری',

    // The light around it, as "red, green, blue".
    glow: (mood, gender, color) => styleOf(mood, gender, color).glow,

    // w and h: the size in px; t: seconds; lively: the clouds drift faster.
    paint(cr, {w, h, t, mood, lively, gender, color}) {
        const st = styleOf(mood, gender, color);
        const r = Math.min(w, h) / 2 - 0.5, cx = w / 2, cy = h / 2;
        const speed = (lively ? 2.2 : 1) * st.speed;
        const {light, deep} = st;
        cr.save();
        cr.arc(cx, cy, r, 0, 2 * Math.PI);
        cr.clip();
        const base = new Cairo.LinearGradient(0, 0, w * 0.35, h);
        base.addColorStopRGBA(0, ...light, 1);
        base.addColorStopRGBA(1, ...deep, 1);
        cr.setSource(base);
        cr.paint();
        // A deeper tone drifting along the bottom.
        const dx = cx + Math.sin(t * 0.7 * speed) * r * 0.35;
        const low = new Cairo.RadialGradient(dx, cy + r * 0.6, 0, dx, cy + r * 0.6, r * 0.95);
        low.addColorStopRGBA(0, ...deep, 0.7);
        low.addColorStopRGBA(1, ...deep, 0);
        cr.setSource(low);
        cr.paint();
        // White clouds circling inside.
        for (let i = 0; i < st.clouds; i++) {
            const a = t * (0.45 + 0.21 * i) * speed + i * (6.3 / st.clouds);
            const bx = cx + Math.cos(a) * r * 0.42;
            const by = cy + Math.sin(a * 1.27) * r * 0.36;
            const rr = r * (st.size + 0.12 * Math.sin(t * 0.9 * speed + i));
            const cloud = new Cairo.RadialGradient(bx, by, 0, bx, by, rr);
            cloud.addColorStopRGBA(0, 1, 1, 1, st.white);
            cloud.addColorStopRGBA(0.5, 1, 1, 1, st.white * 0.35);
            cloud.addColorStopRGBA(1, 1, 1, 1, 0);
            cr.setSource(cloud);
            cr.paint();
        }
        // A small star of light that comes and goes near the top.
        if (st.sparkle) {
            const shine = Math.max(0, Math.sin(t * 1.6));
            const sx = cx + r * 0.4, sy = cy - r * 0.42, arm = r * 0.3 * shine;
            if (arm > 0.5) {
                cr.setSourceRGBA(1, 1, 1, shine);
                cr.moveTo(sx, sy - arm);
                cr.curveTo(sx, sy, sx, sy, sx + arm, sy);
                cr.curveTo(sx, sy, sx, sy, sx, sy + arm);
                cr.curveTo(sx, sy, sx, sy, sx - arm, sy);
                cr.curveTo(sx, sy, sx, sy, sx, sy - arm);
                cr.fill();
            }
        }
        cr.restore();
        if (st.rim) {
            const [rr, gg, bb, aa, width] = st.rim;
            const lw = Math.max(1, r * width);
            cr.setSourceRGBA(rr, gg, bb, aa);
            cr.setLineWidth(lw);
            cr.arc(cx, cy, r - lw / 2, 0, 2 * Math.PI);
            cr.stroke();
        }
    },
};
