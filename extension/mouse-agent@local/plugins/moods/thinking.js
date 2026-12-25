export default {
    title: 'وقتی کار می‌کند: بالا و پایین پریدن',
    lively: true,
    // dy: px up (negative) or down, of a body this size.
    move: (t, size) => ({scale: 1 + 0.03 * Math.sin(t * 10), dy: -Math.abs(Math.sin(t * 5)) * size * 0.35}),
};
