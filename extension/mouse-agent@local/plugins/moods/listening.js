export default {
    title: 'وقتی گوش می‌دهد: تپیدن',
    lively: true,
    move: t => ({scale: 1 + 0.13 * Math.abs(Math.sin(t * 6.5))}),
};
