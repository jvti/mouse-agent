// A walk along the bottom of the screen, with a bounce in it.

export default {
    title: 'قدم زدن',
    calm: true, // also while it has only waited a little, or a task runs
    often: 3,

    play(k) {
        const far = Math.min(k.random(120, 480), k.room);
        const start = k.BODY / 2;
        return {
            seconds: k.walkSeconds(far), width: far + k.BODY, height: k.BODY,
            at(s) {
                const {x, hop} = k.walk(s, start, start + far);
                return {x, y: start - hop};
            },
        };
    },
};
