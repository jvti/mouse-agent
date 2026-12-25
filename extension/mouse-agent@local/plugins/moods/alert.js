export default {
    title: 'وقتی چیز فوری هست: تپش تند',
    move: t => ({scale: 1 + 0.1 * Math.abs(Math.sin(t * 4.5))}),
};
