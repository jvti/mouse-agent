export default {
    title: 'وقتی حرف می‌زند: لرزیدن با صدا',
    lively: true,
    move: t => ({scale: 1 + 0.07 * Math.sin(t * 9) + 0.05 * Math.sin(t * 13.7)}),
};
