export async function run({y, wait, say, shot, until}) {
    say('service up', await until(() => y._agentOwner));
    await wait(1500);
    const send = async (b, text) => { b.entry.set_text(text); y._submit(b); await wait(300); };
    y._newBox(); await wait(500); let b = y._front;
    say('model', b.model);
    await send(b, 'سلام یه توضیح کامل بده'); say('talk done', await until(() => b.state === 'prompt'));
    say('talk reply', {chars: b.text.length, whole: b.text.endsWith('پایان گزارش'), markdown: /\*\*|##|VOICE/.test(b.text)});
    await send(b, 'گزارش بده'); say('asked', await until(() => b.confirming), b.text, b.command); await shot('e2e-ask');
    y._answerConfirm(b, true); await wait(300); say('done', await until(() => b.state === 'prompt' && !b.confirming));
    await wait(400);
    say('reply', {whole: b.text.endsWith('پایان گزارش'), chars: b.text.length, outputLines: b.output.split('\n').length, bottom: Math.round(b.actor.get_transformed_position()[1] + b.actor.height)}); await shot('e2e-reply');
    await send(b, 'کار قطعی'); await until(() => b.confirming || (b.state === 'prompt')); y._answerConfirm(b, true); await wait(300);
    say('dropped twice', await until(() => b.state === 'prompt' && !b.confirming), b.text);
    await send(b, 'ممنوع'); await until(() => b.state === 'prompt'); say('403', b.text, b.offer ?? '');
    y._newBox(); await wait(500); const c = y._front; await send(c, 'سلام دوباره'); say('second box', await until(() => c.state === 'prompt'), c.text.endsWith('پایان گزارش'));
    y._closeBox(c); y._closeBox(b); await wait(500); say('closed', y._boxes.length);
}
