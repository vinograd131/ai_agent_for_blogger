// Локальная проверка Code-нод WF0 без n8n: прогоняет полный демо-сценарий с подставными ответами LLM.
// Запуск: node evals/simulate.mjs workflows/WF0_Агент_отчёта_блогера.json
import fs from 'fs';

const wf = JSON.parse(fs.readFileSync(process.argv[2], 'utf8'));
const codeOf = (name) => { const n = wf.nodes.find((x) => x.name === name); if (!n) throw new Error('нет ноды ' + name); return n.parameters.jsCode; };
const sd = {};
const outputs = {};
let failures = 0;

async function run(name, items) {
  const $input = { first: () => items[0], all: () => items };
  const $ = (n) => ({ first: () => outputs[n][0] });
  const fn = new Function('$input', '$', '$getWorkflowStaticData', `return (async () => {\n${codeOf(name)}\n})()`);
  const out = await fn($input, $, () => sd);
  if (!Array.isArray(out)) throw new Error(name + ': вернула не массив');
  outputs[name] = out;
  return out;
}
const show = (label, out) => { console.log(`\n=== ${label}`); out.forEach((o) => console.log(`[→ ${o.json.chatId}] ${o.json.action ? '(' + o.json.action + ') ' : ''}${o.json.next === 'answer' ? '(next=answer) ' : ''}${o.json.text ?? JSON.stringify(o.json).slice(0, 200)}`)); };
const expect = (cond, msg) => { if (!cond) { failures++; console.log('❌ ПРОВАЛ: ' + msg); } else console.log('✅ ' + msg); };

const CHAT = 111;
const msg = (text) => [{ json: { message: { chat: { id: CHAT }, text } } }];
const btn = (data) => [{ json: { callback_query: { id: 'q1', data, message: { chat: { id: CHAT } } } } }];
async function route(update) { const r = await run('R1 Разбор сообщения и роль', update); return r[0].json; }

// 1. Роль
let r = await route(msg('/report'));
expect(r.route === 'no_role', 'без роли /report не запускается');
r = await route(msg('/role demo')); show('/role demo', await run('R3 Команды и служебные ответы', [{ json: r }]));
r = await route([{ json: { message: { chat: { id: CHAT }, voice: {} } } }]);
expect(r.route === 'non_text', 'голосовое → non_text'); show('голосовое', await run('R3 Команды и служебные ответы', [{ json: r }]));

// 2. Отчёт
r = await route(msg('/report')); expect(r.branch === 'report', '/report → ветка report');
const b = await run('B1–B13 Расчёт отчёта (код)', [{ json: r }]);
const R = sd.cycle.report;
console.log('\nСтатусы:', R.rubrics.map((x) => `${x.short}: ${x.status} (idx ${x.medianIndex}, prev ${x.prevIndex}, n=${x.count}, quota ${x.quotaNow}->${x.quotaNext})`).join(' | '));
console.log('Аномалии:', R.anomalies.map((id) => { const p = R.pubs.find((x) => x.id === id); return p.date + ' ' + p.platform + ' ' + p.views + ' idx ' + p.index + ' ' + p.anomaly; }).join('; '));
console.log('Prompt length:', b[0].json.prompt.length);
const statuses = Object.fromEntries(R.rubrics.map((x) => [x.id, x.status]));
expect(statuses.zakulisie === 'Пауза', 'Закулисье → Пауза'); expect(statuses.collab === 'Тест', 'Коллаборации → Тест'); expect(statuses.razbory === 'Усилить', 'Разборы → Усилить');
expect(R.anomalies.length === 2, 'две аномалии (всплеск и ошибка переноса)');

const idx = (id) => R.rubrics.find((x) => x.id === id).medianIndex;
const draft = { output: {
  conclusions: R.rubrics.map((x) => ({ rubric: x.short, text: `статус ${x.status}, медианный индекс ${x.medianIndex}` })),
  hypotheses: [{ text: 'Влоги досматривают, но не сохраняют — дело в идее', confidence: 'средняя' }],
  anomalies: [{ publication: 'Ошибка в вечернем уходе', explanation: 'вероятно, репост крупного канала' }],
  blogger_summary: `Больше разборов составов (индекс ${idx('razbory')}), закулисье на паузу. Рост 15% у советов.`,
  checks: [{ item: 'аномалия', status: 'warn', note: 'причина всплеска не подтверждена' }] } };
show('QA1 пакет PR (с выдуманной цифрой 15%)', await run('QA1 Контролёр цифр и пакет для PR', [{ json: draft }]));
expect(sd.cycle.qa.unknown.includes('15%'), 'контролёр поймал выдуманные 15%');

// 3. Доработка
r = await route(btn('pr:revise')); expect(r.branch === 'pr_button', 'кнопка PR');
show('D4 revise', await run('D4 Решение PR', [{ json: r }]));
r = await route(msg('убери фразу про рост 15%')); expect(r.branch === 'pr_comment', 'комментарий PR → pr_comment');
await run('D5 Подготовка правки', [{ json: r }]);
draft.output.blogger_summary = `Больше разборов составов (индекс ${idx('razbory')}), закулисье на паузу.`;
show('QA1 после правки', await run('QA1 Контролёр цифр и пакет для PR', [{ json: draft }]));
expect(sd.cycle.round === 1 && sd.cycle.qa.unknown.length === 0, 'круг 1, цифры чистые');

// 3a. Длинный пакет: делится на сообщения ≤ 4096 символов, ничего не теряется, кнопки на последнем
{
  const longDraft = JSON.parse(JSON.stringify(draft));
  longDraft.output.conclusions = longDraft.output.conclusions.map((x, i) => ({ ...x, text: x.text + ' ' + ('Подробный вывод ' + i + '. ').repeat(60) + 'КОНЕЦ' + i }));
  const stage = sd.cycle.stage, round = sd.cycle.round;
  sd.cycle.stage = 'pr_review';
  const first = await run('QA1 Контролёр цифр и пакет для PR', [{ json: longDraft }]);
  const last = await run('D1 Последняя часть пакета', [{ json: { ok: true, result: { chat: { id: CHAT } } } }]);
  const all = first.concat(last).map((o) => o.json.text);
  expect(first.length >= 1 && last.length === 1, `пакет разбит на ${all.length} сообщений, последнее — с кнопками`);
  expect(all.every((t) => t.length <= 4096), 'каждое сообщение не длиннее 4096 символов');
  expect(longDraft.output.conclusions.every((_, i) => all.some((t) => t.includes('КОНЕЦ' + i))), 'текст выводов не обрезан');
  sd.cycle.round = round; sd.cycle.stage = stage;
  await run('QA1 Контролёр цифр и пакет для PR', [{ json: draft }]); sd.cycle.round = round;
}

// 4. Утверждение
r = await route(btn('pr:approve'));
const d4 = await run('D4 Решение PR', [{ json: r }]); show('D4 approve', d4);
expect(d4[0].json.action === 'approve' && d4[0].json.b.length === 5, 'сводка блогеру + 5 кнопок');

// 5. Кнопка рубрики
r = await route(btn('rub:0:ok')); expect(r.branch === 'rubric_button', 'кнопка рубрики');
show('E8 ok', await run('E15–F5 Проверка согласования и фиксация', await run('E8 Фиксация решения по рубрике', [{ json: r }])));

// 6. Ошибка в данных
r = await route(msg('у влога 12 ноября в тиктоке было 80к а не 8к')); expect(r.branch === 'blogger_text', 'текст блогера');
let e5 = await run('E5–E11 Обработка реплики', [{ json: { output: { intent: 'ошибка_в_данных', publication_date: '2026-11-12', platform: 'TikTok', claimed_value: 80000, reason: 'x' } } }]);
show('E9 исправление', e5);
const vl = sd.cycle.report.rubrics.find((x) => x.id === 'vlogi');
console.log('Влоги после исправления:', vl.status, vl.medianIndex);
expect(sd.cycle.fixes === 1, 'исправление данных записано');

// 7. Вопрос
r = await route(msg('почему закулисье на паузу?'));
e5 = await run('E5–E11 Обработка реплики', [{ json: { output: { intent: 'вопрос', rubric_index: 2, reason: 'x' } } }]);
expect(e5[0].json.next === 'answer', 'вопрос → ветка ответа');
await run('E6 Поиск данных в отчёте', e5);
const zk = sd.cycle.report.rubrics.find((x) => x.id === 'zakulisie');
show('QA2 корректный ответ', await run('QA2 Контролёр ответа', [{ json: { text: `Закулисье второй месяц ниже медианы: индекс ${zk.medianIndex}, а в октябре был ${zk.prevIndex}.` } }]));
const qbad = await run('QA2 Контролёр ответа', [{ json: { text: 'Закулисье набрало 777777 просмотров.' } }]);
show('QA2 выдуманная цифра', qbad); expect(qbad.length === 2 && qbad[0].json.text.includes('передал'), 'выдуманная цифра → передано PR');

// 8. Несогласие, офтоп, непонятно
r = await route(msg('не хочу ставить закулисье на паузу, это моя любимая рубрика'));
show('E11 несогласие', await run('E5–E11 Обработка реплики', [{ json: { output: { intent: 'несогласие', rubric_index: 2, reason: 'x' } } }]));
show('офтоп', await run('E5–E11 Обработка реплики', [{ json: { output: { intent: 'офтоп', reason: 'x' } } }]));
show('непонятно', await run('E5–E11 Обработка реплики', [{ json: { output: { intent: 'непонятно', reason: 'x' } } }]));

// 9. Таймеры: сроки проверяются только при входящем сообщении (R1 → E2–E4), расписания нет
expect(!wf.nodes.some((n) => n.type === 'n8n-nodes-base.scheduleTrigger'), 'нет Schedule Trigger — запуски не тратятся впустую');
expect((wf.connections['R1 Разбор сообщения и роль']?.main?.[0] || []).some((c) => c.node === 'E2–E4 Контроль сроков ответа'), 'R1 → проверка сроков при каждом сообщении');
sd.cycle.lastBloggerAt = Date.now() - 3 * 60000; sd.cycle.sentAt = Date.now() - 10 * 60000;
r = await route(msg('/status'));
expect(sd.cycle.lastBloggerAt < Date.now() - 60000, '/status не считается ответом блогера');
show('E3 напоминание (по /status)', await run('E2–E4 Контроль сроков ответа', [{ json: r }]));
expect(sd.cycle.reminders === 1, 'напоминание сработало при входящем сообщении');
sd.cycle.remindedAt = Date.now() - 3 * 60000; sd.cycle.lastBloggerAt = Date.now() - 10 * 60000;
show('E4 эскалация', await run('E2–E4 Контроль сроков ответа', []));
expect(sd.cycle.reminders === 2, 'напоминание и эскалация сработали');
expect((await run('E2–E4 Контроль сроков ответа', [])).length === 0, 'повторно не напоминает');

// 10. Остальные рубрики → фиксация
for (const i of [1, 3, 4]) {
  r = await route(btn(`rub:${i}:ok`));
  const out = await run('E15–F5 Проверка согласования и фиксация', await run('E8 Фиксация решения по рубрике', [{ json: r }]));
  show(`rub:${i}:ok`, out);
}
expect(sd.cycle.stage === 'done', 'цикл зафиксирован');
expect(sd.knowledge.some((k) => k.month === '2026-11'), 'выводы сохранены в базу знаний');

r = await route(msg('/status')); show('/status', await run('R3 Команды и служебные ответы', [{ json: r }]));
r = await route(msg('ещё вопрос')); expect(r.route === 'blogger_idle', 'после фиксации — blogger_idle');

console.log(failures ? `\nПРОВАЛОВ: ${failures}` : '\nВсе проверки пройдены');
process.exit(failures ? 1 : 0);
