"""JavaScript-код Code-нод workflow. Общие функции вставляются в несколько нод генератором."""

# ---------- общие функции ----------

HELPERS = r"""
const sd = $getWorkflowStaticData('global');
sd.roles = sd.roles || {}; sd.chats = sd.chats || {}; sd.log = sd.log || [];
function log(step, event) { sd.log.push({ t: new Date().toISOString(), step, event }); if (sd.log.length > 200) sd.log.shift(); }
function msgs(list) { return list.filter(m => m && m.chatId && m.text).map(m => ({ json: Object.assign({ next: 'send' }, m, { text: String(m.text).slice(0, 4000) }) })); }
function nums(t) {
  const out = []; const re = /\d+(?:[ \u00a0]\d{3})*(?:[.,]\d+)?(\s?%)?/g; let m;
  while ((m = re.exec(String(t)))) { const v = parseFloat(m[0].replace(/%/, '').replace(/[ \u00a0]/g, '').replace(',', '.')); if (!isNaN(v)) out.push({ v, pct: !!m[1] }); }
  return out;
}
function unknownNumbers(text, facts) {
  const allowed = nums(facts);
  const pct = allowed.filter(a => a.pct).map(a => a.v);
  const plain = allowed.filter(a => !a.pct).map(a => a.v);
  for (const a of plain.slice()) if (a >= 1000) { plain.push(Math.round(a / 100) / 10); plain.push(Math.round(a / 1000)); }
  const near = (n, pool) => pool.some(b => Math.abs(n - b) <= (Number.isInteger(n) ? 0.5 : 0.051) + 0.02 * Math.abs(b));
  const bad = [];
  for (const { v, pct: isPct } of nums(text)) {
    if (isPct) { if (!near(v, pct)) bad.push(v + '%'); continue; }
    if (Number.isInteger(v) && v <= 31) continue;
    if (v === 2025 || v === 2026) continue;
    if (!near(v, plain) && !near(v, pct)) bad.push(v);
  }
  return [...new Set(bad)];
}
function pubLabel(p) { return p.date.slice(8, 10) + '.' + p.date.slice(5, 7) + ' ' + p.platform + ' «' + p.title + '»'; }
function escalationText(r, why) {
  return '👔 PR-менеджеру — спорная рубрика (E11)\n«' + r.name + '»: предложен статус «' + r.status + '» (' + r.reason + ').\n' +
    'Медианный индекс ' + r.medianIndex + ', прошлый месяц ' + (r.prevIndex ?? 'нет данных') + ', медиана ER ' + r.erMedian + '%.\n' +
    'Блогер: «' + why + '».\nРекомендация эксперта: не удалять рубрику, а предложить сменить подачу. Окончательное решение за блогером.';
}
"""

CALC = r"""
function median(a) { if (!a.length) return null; const s = [...a].sort((x, y) => x - y); const m = Math.floor(s.length / 2); return s.length % 2 ? s[m] : (s[m - 1] + s[m]) / 2; }
function r2(x) { return Math.round(x * 100) / 100; }
function computeReport(D) {
  const reportDate = new Date(D.reportDate);
  const pubs = D.pubs.map(p => {
    const med = D.profileMedians[p.platform];
    const index = r2(p.views / med);
    const ageDays = Math.floor((reportDate - new Date(p.date)) / 86400000);
    const er = r2((p.likes + p.comments + p.shares + p.saves) / p.views * 100);
    const saveRate = r2(p.saves / p.views * 100);
    const young = ageDays < 7;
    const anomaly = index >= 3 ? 'всплеск' : (index <= 0.3 ? 'провал' : null);
    return Object.assign({}, p, { index, er, saveRate, ageDays, young, anomaly, excluded: !!anomaly });
  });
  const rubrics = D.rubrics.map((r, i) => {
    const own = pubs.filter(p => p.rubric === r.id);
    const base = own.filter(p => !p.excluded && !p.young);
    const idx = median(base.map(p => p.index));
    const erMed = median(own.map(p => p.er));
    const saveMed = median(own.map(p => p.saveRate));
    const retMed = median(own.filter(p => p.retention != null).map(p => p.retention));
    const above = base.filter(p => p.index > 1).length;
    const prev = (D.prevMonth || {})[r.id];
    let status, reason;
    if (r.isNew || own.length < 3) { status = 'Тест'; reason = 'новая рубрика, публикаций ' + own.length + ' — мало для выводов'; }
    else if (idx >= 1.3 && above >= Math.ceil(base.length / 2)) { status = 'Усилить'; reason = 'стабильно выше медианы'; }
    else if (idx < 0.7 && prev != null && prev < 1) { status = 'Пауза'; reason = '2 месяца подряд ниже медианы'; }
    else if (idx < 0.7) { status = 'Сменить подачу'; reason = 'ниже медианы первый месяц'; }
    else { status = 'Оставить'; reason = 'на уровне медианы'; }
    const quotaNext = status === 'Усилить' ? Math.round(r.quota * 1.5) : status === 'Пауза' ? 0 : r.quota;
    return { i, id: r.id, name: r.name, short: r.short, count: own.length, medianIndex: idx == null ? null : r2(idx),
      erMedian: erMed == null ? null : r2(erMed), saveMedian: saveMed == null ? null : r2(saveMed), retentionMedian: retMed == null ? null : r2(retMed),
      above, baseCount: base.length, prevIndex: prev ?? null, status, reason, quotaNow: r.quota, quotaNext };
  });
  const ranked = pubs.filter(p => !p.young && !p.excluded).sort((a, b) => b.index - a.index);
  return { month: D.month, pubs, rubrics, top: ranked.slice(0, 5).map(p => p.id), bottom: ranked.slice(-5).reverse().map(p => p.id),
    anomalies: pubs.filter(p => p.anomaly).map(p => p.id), young: pubs.filter(p => p.young).map(p => p.id) };
}
function factsText(R, D, knowledge) {
  const rn = Object.fromEntries(D.rubrics.map(r => [r.id, r.name]));
  const byId = Object.fromEntries(R.pubs.map(p => [p.id, p]));
  const fmt = p => pubLabel(p) + ' [' + rn[p.rubric] + ']: просмотры ' + p.views + ', индекс ' + p.index + ', ER ' + p.er + '%, сохранения ' + p.saveRate + '%' + (p.retention != null ? ', досматриваемость ' + p.retention + '%' : '') + ', репосты ' + p.shares + (p.young ? ' (моложе 7 дней — предварительно)' : '') + (p.anomaly ? ' (АНОМАЛИЯ: ' + p.anomaly + ', исключена из медианы)' : '');
  const L = [];
  L.push('ОТЧЁТ ЗА ' + D.monthLabel + '. Индекс = просмотры / медиана профиля площадки за 3 месяца (1 = как обычно; < 0.7 хуже обычного; > 1.3 лучше).');
  L.push('Медианы профиля за 3 месяца: ' + Object.entries(D.profileMedians).map(([k, v]) => k + ' ' + v).join(', ') + '.');
  L.push('', 'РУБРИКИ (статусы посчитаны кодом по правилам эксперта):');
  R.rubrics.forEach(r => L.push((r.i + 1) + '. ' + r.name + ': публикаций ' + r.count + ', медианный индекс ' + r.medianIndex + ', выше медианы ' + r.above + ' из ' + r.baseCount +
    ', медиана ER ' + r.erMedian + '%, медиана сохранений ' + r.saveMedian + '%' + (r.retentionMedian != null ? ', медиана досматриваемости ' + r.retentionMedian + '%' : '') +
    ', индекс прошлого месяца ' + (r.prevIndex ?? 'нет данных') + '. Статус: ' + r.status + ' (' + r.reason + '). Квота ' + r.quotaNow + ' → ' + r.quotaNext + ' публ./мес.'));
  L.push('', 'ТОП-5: ' + R.top.map(id => pubLabel(byId[id]) + ' (индекс ' + byId[id].index + ')').join('; '));
  L.push('АНТИТОП-5: ' + R.bottom.map(id => pubLabel(byId[id]) + ' (индекс ' + byId[id].index + ')').join('; '));
  L.push('', 'ВСЕ ПУБЛИКАЦИИ:'); R.pubs.forEach(p => L.push('- ' + fmt(p)));
  const past = (knowledge || []).filter(k => k.month < D.month);
  L.push('', 'БАЗА ЗНАНИЙ — прошлые выводы и решения:');
  if (past.length) past.forEach(k => L.push('- ' + k.month + ' «' + k.name + '»: ' + k.note)); else L.push('- нет (первый цикл)');
  return L.join('\n');
}
"""

ANALYST_RULES = r"""Ты — ИИ-аналитик ежемесячного отчёта по статистике блогера (помощник PR-менеджера).
Цифры бери ТОЛЬКО из данных ниже и пиши их ровно так, как в данных. Ничего не пересчитывай и не придумывай.
Статусы рубрик уже посчитал код — не меняй их, а объясняй.
Правила эксперта (PR-менеджера):
1. Один вирусный ролик не делает рубрику успешной — смотри, стабильно ли рубрика выше медианы.
2. Всплеск из-за чужого репоста или посева не говорит о качестве рубрики. Аномалии уже исключены из медианы — предложи возможную причину как гипотезу.
3. У публикаций моложе 7 дней охват ещё растёт — не называй их провалом.
4. Пауза — если рубрика 2 месяца подряд ниже медианы. Если блогер захочет оставить слабую рубрику — предлагать сменить подачу, а не удалять.
5. Досматривают, но не сохраняют — интересно, но не полезно (дело в идее). Сохраняют, но не досматривают — полезно, но затянуто (дело в подаче).
6. Блогеру — коротко: чего делать больше, что убрать. Цифры — только как подтверждение.
Используй базу знаний прошлых выводов: если рубрика повторяет прошлую проблему — скажи об этом."""

DEMO_JS = "const DEMO = __DEMO__;\n"

# ---------- R1: разбор апдейта Telegram ----------

R1 = HELPERS + r"""
const u = $input.first().json;
let chatId, text = '', cb = '', kind = 'text', callbackId = null;
if (u.callback_query) { const q = u.callback_query; chatId = q.message.chat.id; cb = q.data || ''; kind = 'callback'; callbackId = q.id; }
else if (u.message) { const m = u.message; chatId = m.chat.id; if (typeof m.text === 'string') text = m.text.trim(); else kind = m.voice ? 'voice' : m.sticker ? 'sticker' : m.photo ? 'photo' : 'other'; }
else return [{ json: { branch: 'ignore', route: 'ignore' } }];

const role = sd.roles[chatId] || null;
const c = sd.cycle || null; const stage = c ? c.stage : null;
const cmd = text.startsWith('/') ? text.split(/\s+/)[0].toLowerCase().split('@')[0] : '';
const arg = (text.split(/\s+/)[1] || '').toLowerCase();
const isPR = role === 'pr' || role === 'demo';
const isBl = role === 'blogger' || role === 'demo';

if (isBl && c && stage === 'blogger' && !cmd && (kind !== 'callback' || cb.startsWith('rub:'))) { c.lastBloggerAt = Date.now(); c.reminders = 0; }

let route = 'unknown', branch = 'service';
if (cmd === '/start' || cmd === '/help') route = 'help';
else if (cmd === '/role') route = 'role';
else if (cmd === '/status') route = 'status';
else if (cmd === '/reset') route = 'reset';
else if (!role) route = 'no_role';
else if (cmd === '/report' || cmd === '/retry') { if (isPR) { branch = 'report'; route = 'report'; } else route = 'forbidden_pr'; }
else if (cmd) route = 'unknown_cmd';
else if (kind === 'callback') {
  if (cb.startsWith('pr:')) { if (isPR) { branch = 'pr_button'; route = 'pr_button'; } else route = 'forbidden_pr'; }
  else if (cb.startsWith('rub:')) { if (isBl) { branch = 'rubric_button'; route = 'rubric_button'; } else route = 'forbidden_bl'; }
}
else if (kind !== 'text' || !text) route = 'non_text';
else if (isPR && stage === 'pr_comment') { branch = 'pr_comment'; route = 'pr_comment'; }
else if (isBl && stage === 'blogger') { branch = 'blogger_text'; route = 'blogger_text'; }
else route = isBl ? 'blogger_idle' : 'pr_idle';

return [{ json: { chatId, text, cb, kind, callbackId, role, route, branch, arg, stage } }];
"""

# ---------- R3: служебные ответы ----------

R3 = HELPERS + r"""
const m = $input.first().json;
const c = sd.cycle || null;
const HELP = 'Я ИИ-агент ежемесячного отчёта по статистике блогера.\n\n' +
  'Роли: /role pr — PR-менеджер, /role blogger — блогер, /role demo — обе роли в одном чате (для демонстрации).\n\n' +
  'PR-менеджер: /report — собрать отчёт за месяц, проверить выводы ИИ и отправить блогеру.\n' +
  'Блогер: решения по рубрикам кнопками, вопросы и замечания — обычным текстом (например: «почему Закулисье на паузу?» или «у влога 12 ноября было 80к, а не 8к»).\n\n' +
  '/status — где сейчас отчёт, /reset — начать демо заново.';
const STAGES = { analysis: 'ИИ-аналитик готовит выводы', pr_review: 'ждёт проверки PR-менеджера', pr_comment: 'ждёт комментарий PR-менеджера', blogger: 'на согласовании у блогера', done: 'согласован и зафиксирован' };
let text;
switch (m.route) {
  case 'help': text = HELP; break;
  case 'role': {
    const map = { pr: 'pr', 'пр': 'pr', blogger: 'blogger', 'блогер': 'blogger', demo: 'demo', 'демо': 'demo' };
    const role = map[m.arg];
    if (!role) { text = 'Укажите роль: /role pr, /role blogger или /role demo'; break; }
    sd.roles[m.chatId] = role;
    if (role === 'pr' || role === 'demo') sd.chats.pr = m.chatId;
    if (role === 'blogger' || role === 'demo') sd.chats.blogger = m.chatId;
    log('R', 'назначена роль ' + role);
    text = { pr: '👔 Роль: PR-менеджер. Запустите /report, чтобы собрать отчёт.', blogger: '🎙 Роль: блогер. Сюда придёт сводка отчёта на согласование.', demo: '🎭 Демо-режим: в этом чате обе роли — PR-менеджер и блогер. Запустите /report.' }[role];
    break;
  }
  case 'status': {
    if (!c) { text = 'Отчёт ещё не собирался. PR-менеджер: /report'; break; }
    const dec = c.report.rubrics.map(r => '• ' + r.name + ': ' + r.status + ' — ' + ({ ok: 'согласовано', disputed: 'спорная' }[c.decisions[r.i]] || 'ждём решения')).join('\n');
    text = '📋 Отчёт за ' + c.monthLabel + ': ' + (STAGES[c.stage] || c.stage) + '. Круг доработки: ' + (c.round || 0) + ' из 2.\n\n' + dec + '\n\nЖурнал:\n' + sd.log.slice(-6).map(l => l.t.slice(11, 19) + ' ' + l.step + ' — ' + l.event).join('\n');
    break;
  }
  case 'reset': sd.cycle = null; sd.knowledge = null; sd.log = []; text = '🔄 Демо сброшено: отчёт и база знаний вернулись к исходным. Роли сохранены. PR-менеджер: /report'; break;
  case 'no_role': text = 'Сначала выберите роль: /role pr (PR-менеджер), /role blogger (блогер) или /role demo (обе роли).'; break;
  case 'forbidden_pr': text = 'Это действие доступно только PR-менеджеру.'; break;
  case 'forbidden_bl': text = 'Решения по рубрикам принимает блогер.'; break;
  case 'non_text': text = 'Пока понимаю только текст и кнопки 🙂 Напишите, пожалуйста, сообщением.'; break;
  case 'unknown_cmd': text = 'Не знаю такой команды. /help — список команд.'; break;
  case 'blogger_idle': text = c && c.stage === 'done' ? 'Отчёт за ' + c.monthLabel + ' уже согласован 👍 Новая сводка придёт в следующем месяце.' : 'Сейчас нет отчёта на согласовании — сводка придёт, когда PR-менеджер её утвердит.'; break;
  case 'pr_idle': text = c && c.stage === 'pr_review' ? 'Пакет ждёт решения: нажмите «Утвердить» или «На доработку» под ним.' : c && c.stage === 'blogger' ? 'Отчёт на согласовании у блогера. /status — подробности.' : 'Чтобы собрать отчёт, отправьте /report.'; break;
  default: text = 'Не понял запрос. /help — что я умею.';
}
return msgs([{ chatId: m.chatId, text }]);
"""

# ---------- B: расчёт отчёта ----------

B = HELPERS + CALC + DEMO_JS + r"""
const m = $input.first().json;
if (!sd.knowledge) sd.knowledge = JSON.parse(JSON.stringify(DEMO.knowledge));
sd.data = JSON.parse(JSON.stringify(DEMO.data));
const R = computeReport(sd.data);
const facts = factsText(R, sd.data, sd.knowledge);
sd.cycle = { month: sd.data.month, monthLabel: sd.data.monthLabel, stage: 'analysis', round: 0, report: R, facts, decisions: {}, startedAt: Date.now(), fixes: 0, disputes: 0, questions: 0 };
log('B1–B13', 'данные проверены, отчёт рассчитан: ' + R.pubs.length + ' публикаций, ' + R.anomalies.length + ' аномалии');
const prompt = __ANALYST__ + '\n\n' + facts + '\n\nЗАДАНИЕ: по каждой рубрике дай вывод (почему такой статус, что делать), 2–4 гипотезы «идея или подача», объяснение каждой аномалии (как гипотезу) и короткую сводку для блогера (до 600 символов, на «ты», дружелюбно). В checks честно отметь сомнительные места (warn).';
return [{ json: { chatId: m.chatId, prompt } }];
"""

ERR0 = HELPERS + r"""
const m = $('R1 Разбор сообщения и роль').first().json;
const err = $input.first().json.error || $input.first().json;
log('ERR', 'сбой ИИ-шага: ' + JSON.stringify(err).slice(0, 200));
const list = [{ chatId: m.chatId, text: '⚠️ Не получилось обработать запрос: сервис ИИ не ответил после 3 попыток. Попробуйте ещё раз через минуту' + (m.route === 'report' || m.route === 'pr_comment' ? ' (/retry — пересобрать отчёт).' : '.') }];
if (sd.chats.pr && sd.chats.pr !== m.chatId) list.push({ chatId: sd.chats.pr, text: '👔 PR-менеджеру: сбой ИИ-шага на этапе «' + m.route + '». Проверьте журнал выполнений n8n.' });
return msgs(list);
"""

QA1 = HELPERS + r"""
const out = $input.first().json.output || {};
const c = sd.cycle;
if (c.stage === 'pr_comment') c.round = (c.round || 0) + 1;
c.draft = out;
const allText = JSON.stringify([out.conclusions, out.hypotheses, out.anomalies, out.blogger_summary]);
const unknown = unknownNumbers(allText, c.facts);
const covered = c.report.rubrics.filter(r => (out.conclusions || []).some(x => String(x.rubric || '').toLowerCase().includes(r.short.toLowerCase()) || String(x.text || '').includes(r.name)));
const missing = c.report.rubrics.filter(r => !covered.includes(r)).map(r => r.name);
c.qa = { unknown, missing };
c.stage = 'pr_review';
log('QA', 'контролёр: незнакомых цифр ' + unknown.length + ', рубрик без вывода ' + missing.length);
const R = c.report; const byId = Object.fromEntries(R.pubs.map(p => [p.id, p]));
const L = [];
L.push('👔 PR-менеджеру — пакет на проверку (D1). Отчёт за ' + c.monthLabel + (c.round ? ', доработка ' + c.round + ' из 2' : ''));
L.push('', '📊 Статусы рубрик (расчёт кодом):');
R.rubrics.forEach(r => L.push((r.i + 1) + '. ' + r.name + ' — ' + r.status + ' (индекс ' + r.medianIndex + ', ' + r.count + ' публ.), квота ' + r.quotaNow + ' → ' + r.quotaNext));
if (R.anomalies.length) L.push('', '⚡ Аномалии (исключены из медианы): ' + R.anomalies.map(id => pubLabel(byId[id]) + ' — ' + byId[id].anomaly + ', индекс ' + byId[id].index).join('; '));
L.push('', '🛡 Контролёр (QA): ' + (unknown.length ? '⚠️ цифры не найдены в отчёте: ' + unknown.join(', ') + ' — проверьте или отправьте на доработку.' : 'все цифры сверены с отчётом ✅') + (missing.length ? ' ⚠️ Нет вывода по рубрикам: ' + missing.join(', ') + '.' : ''));
const warns = (out.checks || []).filter(x => x.status === 'warn');
if (warns.length) L.push('Самопроверка аналитика: ' + warns.map(w => w.item + ' — ' + w.note).join('; '));
L.push('', '✉️ Сводка для блогера:', out.blogger_summary || '—');
// Telegram принимает не больше 4096 символов в сообщении, поэтому пакет уходит несколькими сообщениями:
// 1) статусы, контролёр, сводка; 2+) выводы, гипотезы, аномалии. Кнопки — на последнем сообщении (нода D1).
const B = ['🧠 Выводы ИИ-аналитика:'];
(out.conclusions || []).forEach(x => B.push('• ' + x.rubric + ': ' + x.text));
if (!(out.conclusions || []).length) B.push('—');
if ((out.hypotheses || []).length) { B.push('', '💡 Гипотезы:'); out.hypotheses.forEach(h => B.push('• ' + h.text + ' (уверенность: ' + h.confidence + ')')); }
if ((out.anomalies || []).length) { B.push('', '🔎 Объяснение аномалий:'); out.anomalies.forEach(a => B.push('• ' + a.publication + ': ' + a.explanation)); }
B.push('', 'Решение по пакету — кнопками ниже. Комментарий для доработки можно написать после «✏️ На доработку».');
const MAX = 3800;
function chunks(lines) {
  const res = []; let cur = '';
  for (const line0 of lines) {
    let line = line0;
    while (line.length > MAX) { if (cur) { res.push(cur); cur = ''; } res.push(line.slice(0, MAX)); line = line.slice(MAX); }
    if (cur && (cur + '\n' + line).length > MAX) { res.push(cur); cur = line; } else cur = cur ? cur + '\n' + line : line;
  }
  if (cur) res.push(cur);
  return res;
}
const parts = chunks(L).concat(chunks(B));
if (parts.length > 1) parts[parts.length - 1] = '(продолжение пакета ' + parts.length + '/' + parts.length + ')\n' + parts[parts.length - 1];
const chatId = sd.chats.pr || $('R1 Разбор сообщения и роль').first().json.chatId;
c.pkgLast = parts.pop();
// все части, кроме последней, отправляет нода «D1 Пакет: первые части»; последнюю с кнопками — D1
return parts.map(text => ({ json: { chatId, text } }));
"""

D1LAST = r"""
const sd = $getWorkflowStaticData('global');
// последняя часть пакета PR — уйдёт с кнопками «Утвердить / На доработку»
const c = sd.cycle;
const chatId = $input.first().json.result?.chat?.id || sd.chats.pr;
return [{ json: { chatId, text: (c && c.pkgLast) || '—' } }];
"""

D4 = HELPERS + r"""
const m = $input.first().json; const c = sd.cycle;
const one = (text) => [{ json: { action: 'other', chatId: m.chatId, text } }];
if (!c || !c.draft) return one('Нет отчёта на проверке. Запустите /report.');
if (c.stage !== 'pr_review') return one('Этот пакет уже обработан (сейчас: ' + c.stage + '). /status — подробности.');
if (m.cb === 'pr:approve') {
  if (!sd.chats.blogger) return one('Не назначен блогер: в чате блогера отправьте /role blogger (или здесь /role demo), затем снова нажмите «Утвердить».');
  c.stage = 'blogger'; c.decisions = {}; c.sentAt = Date.now(); c.lastBloggerAt = null; c.reminders = 0;
  log('D4', 'PR утвердил выводы, сводка отправлена блогеру');
  const R = c.report;
  const lines = R.rubrics.map(r => (r.i + 1) + '. ' + r.name + ' — ' + r.status);
  const text = '🎙 Блогеру — итоги ' + c.monthLabel + ' (E1)\n\n' + (c.draft.blogger_summary || '') + '\n\nПредложения по рубрикам:\n' + lines.join('\n') +
    '\n\nНажми решение по каждой рубрике. Если есть вопрос или видишь ошибку в цифрах — просто напиши.';
  return [
    { json: { action: 'approve', chatId: sd.chats.blogger, text: text.slice(0, 4000), b: R.rubrics.map(r => r.short) } },
    { json: { action: 'other', chatId: m.chatId, text: '✅ Выводы утверждены и отправлены блогеру. Сообщу о решениях и спорных моментах.' } },
  ];
}
if (m.cb === 'pr:revise') {
  if ((c.round || 0) >= 2) return one('Лимит доработок (2 круга) исчерпан. Поправьте формулировки вручную или нажмите «Утвердить».');
  c.stage = 'pr_comment'; log('D4', 'PR вернул на доработку');
  return one('✏️ Напишите одним сообщением, что поправить в выводах или сводке для блогера.');
}
return one('Неизвестная кнопка.');
"""

D5 = HELPERS + r"""
const m = $input.first().json; const c = sd.cycle;
const prompt = __ANALYST__ + '\n\n' + c.facts + '\n\nТЕКУЩИЙ ЧЕРНОВИК (JSON):\n' + JSON.stringify(c.draft) +
  '\n\nКОММЕНТАРИЙ PR-МЕНЕДЖЕРА: ' + m.text + '\n\nЗАДАНИЕ: внеси только запрошенные правки, остальное сохрани как есть. Верни полный черновик в том же формате.';
log('D5', 'комментарий PR: ' + m.text.slice(0, 100));
return [{ json: { chatId: m.chatId, prompt } }];
"""

E8 = HELPERS + r"""
const m = $input.first().json; const c = sd.cycle;
if (!c || c.stage !== 'blogger') return msgs([{ chatId: m.chatId, text: c && c.stage === 'done' ? 'Отчёт уже согласован 👍' : 'Сейчас нет отчёта на согласовании.' }]);
const [, i, v] = m.cb.split(':'); const r = c.report.rubrics[+i];
if (!r) return msgs([{ chatId: m.chatId, text: 'Не нашёл такую рубрику.' }]);
const list = [];
if (v === 'ok') { c.decisions[i] = 'ok'; log('E8', 'согласовано: ' + r.name); list.push({ chatId: m.chatId, text: '✅ «' + r.name + '» — согласовано: ' + r.status + '.' }); }
else {
  c.decisions[i] = 'disputed'; c.disputes = (c.disputes || 0) + 1; log('E11', 'спорная рубрика: ' + r.name);
  list.push({ chatId: m.chatId, text: '✋ Записал: по «' + r.name + '» есть возражения. Передал PR-менеджеру — решение по рубрике остаётся за тобой, обсудим подачу.' });
  if (sd.chats.pr) list.push({ chatId: sd.chats.pr, text: escalationText(r, 'нажата кнопка «Обсудить»') });
}
const left = c.report.rubrics.filter(x => !c.decisions[x.i]).map(x => x.short);
if (left.length) list[0].text += '\nОсталось решить: ' + left.join(', ') + '.';
return msgs(list);
"""

E5H = HELPERS + CALC + r"""
const o = $input.first().json.output || {};
const m = $('R1 Разбор сообщения и роль').first().json;
const c = sd.cycle; const R = c.report; const list = [];
const say = (text) => list.push({ chatId: m.chatId, text });
const ri = Number.isInteger(o.rubric_index) && R.rubrics[o.rubric_index] ? o.rubric_index : null;
log('E5', 'реплика блогера: ' + o.intent);
switch (o.intent) {
  case 'согласие': {
    const idx = ri != null ? [ri] : R.rubrics.filter(r => !c.decisions[r.i]).map(r => r.i);
    idx.forEach(i => { c.decisions[i] = 'ok'; });
    say('✅ Записал согласие: ' + idx.map(i => R.rubrics[i].short).join(', ') + '.');
    break;
  }
  case 'несогласие': {
    if (ri == null) { say('С какой рубрикой не согласен(на)? Напиши название или нажми «✋ Обсудить» у нужной рубрики.'); break; }
    const r = R.rubrics[ri]; c.decisions[ri] = 'disputed'; c.disputes = (c.disputes || 0) + 1; log('E11', 'спорная рубрика: ' + r.name);
    say('Понял, по «' + r.name + '» есть возражения. Эксперт обычно предлагает не убирать рубрику, а сменить подачу — передал PR-менеджеру, решение за тобой.');
    if (sd.chats.pr) list.push({ chatId: sd.chats.pr, text: escalationText(r, m.text) });
    break;
  }
  case 'ошибка_в_данных': {
    let cand = R.pubs.slice();
    if (o.publication_date) cand = cand.filter(p => p.date === o.publication_date);
    if (o.platform) { const pf = String(o.platform).toLowerCase(); const f = cand.filter(p => p.platform.toLowerCase().includes(pf) || pf.includes(p.platform.toLowerCase())); if (f.length) cand = f; }
    if (ri != null) { const f = cand.filter(p => p.rubric === R.rubrics[ri].id); if (f.length) cand = f; }
    if (!o.publication_date && ri == null && !o.platform) cand = [];
    if (cand.length > 1) { const wrong = cand.filter(p => p.views !== p.views_api); if (wrong.length) cand = wrong; }
    if (cand.length !== 1) { say('Чтобы перепроверить, уточни дату и площадку публикации (например: «рилс 12 ноября в TikTok»).'); break; }
    const p = cand[0]; const src = sd.data.pubs.find(x => x.id === p.id);
    if (src.views_api !== src.views) {
      const before = R.rubrics.find(r => r.id === p.rubric);
      const old = src.views; src.views = src.views_api;
      const R2 = computeReport(sd.data); const after = R2.rubrics.find(r => r.id === p.rubric);
      c.report = R2; c.facts = factsText(R2, sd.data, sd.knowledge); c.fixes = (c.fixes || 0) + 1;
      if (before.status !== after.status) delete c.decisions[after.i];
      log('E9–E10', 'исправлены просмотры ' + pubLabel(p) + ': ' + old + ' → ' + src.views);
      say('🔍 Перепроверил по API площадки (E9): у ' + pubLabel(p) + ' просмотров ' + src.views + ', а в отчёте было ' + old + ' — ошибка переноса, исправил.\n' +
        'Рубрика «' + after.name + '»: индекс ' + before.medianIndex + ' → ' + after.medianIndex + ', статус: ' + before.status + ' → ' + after.status + '.' +
        (before.status !== after.status ? '\nСтатус изменился — нажми решение по этой рубрике ещё раз: «' + after.short + '».' : ''));
      if (sd.chats.pr) list.push({ chatId: sd.chats.pr, text: '👔 PR-менеджеру — исправление данных (E10): ' + pubLabel(p) + ' просмотры ' + old + ' → ' + src.views + ' (по замечанию блогера, сверено с API). Рубрика «' + after.name + '»: ' + before.status + ' → ' + after.status + '.' });
    } else {
      log('E9', 'перепроверка: цифра подтвердилась');
      say('🔍 Перепроверил по API площадки: у ' + pubLabel(p) + ' просмотров ' + src.views + ' — в отчёте верно. Возможно, ты смотришь охват или другую площадку?');
    }
    break;
  }
  case 'вопрос': c.questions = (c.questions || 0) + 1; return [{ json: { next: 'answer', chatId: m.chatId, question: m.text } }];
  case 'офтоп': say('Я помогаю только с отчётом за ' + c.monthLabel + ' 🙂 Можно задать вопрос по цифрам, согласовать рубрики кнопками или сообщить об ошибке в данных.'); break;
  default: say('Не совсем понял 🙂 Уточни, пожалуйста: ты согласен(на) с выводами, хочешь что-то оспорить, задать вопрос или видишь ошибку в цифрах?');
}
return msgs(list);
"""

E6 = HELPERS + r"""
const m = $input.first().json; const c = sd.cycle;
const prompt = 'Ты — ИИ-ассистент согласования отчёта, отвечаешь блогеру в Telegram.\n' +
  'Отвечай ТОЛЬКО по данным отчёта ниже, числа пиши ровно как в данных. Если ответа в данных нет — честно скажи об этом и предложи передать вопрос PR-менеджеру.\n' +
  'Пиши на «ты», дружелюбно, 2–4 предложения, без канцелярита. Цифры — только как подтверждение.\n\n' + c.facts + '\n\nВОПРОС БЛОГЕРА: ' + m.question;
return [{ json: { chatId: m.chatId, question: m.question, prompt } }];
"""

QA2 = HELPERS + r"""
const answer = String($input.first().json.text || '').trim();
const ctx = $('E6 Поиск данных в отчёте').first().json; const c = sd.cycle;
const unknown = unknownNumbers(answer, c.facts);
log('QA2', 'ответ блогеру, незнакомых цифр: ' + unknown.length);
if (!answer || unknown.length) {
  return msgs([
    { chatId: ctx.chatId, text: 'Точного ответа в данных отчёта нет — передал вопрос PR-менеджеру, он ответит лично 🙌' },
    { chatId: sd.chats.pr, text: '👔 PR-менеджеру — вопрос блогера без ответа в отчёте: «' + ctx.question + '». Черновик ИИ отклонён контролёром (цифры не из отчёта: ' + unknown.join(', ') + ').' },
  ]);
}
return msgs([{ chatId: ctx.chatId, text: answer }]);
"""

E15 = HELPERS + r"""
const items = $input.all().map(x => x.json).filter(j => j.chatId && j.text);
const c = sd.cycle;
if (c && c.stage === 'blogger' && c.report.rubrics.every(r => c.decisions[r.i])) {
  c.stage = 'done';
  const R = c.report;
  const lines = R.rubrics.map(r => {
    const d = c.decisions[r.i];
    if (d === 'disputed') return '• ' + r.name + ': решение блогера — оставить и сменить подачу; квота ' + r.quotaNow + ' → ' + r.quotaNow;
    return '• ' + r.name + ': ' + r.status + '; квота ' + r.quotaNow + ' → ' + r.quotaNext;
  });
  sd.knowledge = (sd.knowledge || []).filter(k => k.month !== c.month).concat(R.rubrics.map(r => ({ month: c.month, name: r.name,
    note: 'индекс ' + r.medianIndex + ', статус «' + r.status + '», ' + (c.decisions[r.i] === 'disputed' ? 'блогер оспорил — решили сменить подачу' : 'согласовано') })));
  const mins = Math.max(1, Math.round((Date.now() - c.startedAt) / 60000));
  const metrics = 'Метрики цикла (F4): от /report до согласования ' + mins + ' мин; кругов доработки ' + (c.round || 0) + '; спорных рубрик ' + (c.disputes || 0) + '; исправлений данных ' + (c.fixes || 0) + '; вопросов блогера ' + (c.questions || 0) + '.';
  log('F1–F5', 'отчёт согласован и зафиксирован');
  const toBl = '🎉 Отчёт за ' + c.monthLabel + ' согласован! Квоты на следующий месяц:\n' + lines.join('\n') + '\n\nСпасибо, учту это в контент-плане.';
  const toPr = '👔 PR-менеджеру — итог (F1–F5): отчёт за ' + c.monthLabel + ' согласован и зафиксирован.\nКвоты перенесены в контент-план:\n' + lines.join('\n') + '\n\nВыводы сохранены в базу знаний — учту их в следующем месяце.\n' + metrics;
  if (sd.chats.pr && sd.chats.pr === sd.chats.blogger) items.push({ chatId: sd.chats.pr, text: toPr });
  else { items.push({ chatId: sd.chats.blogger, text: toBl }); items.push({ chatId: sd.chats.pr, text: toPr }); }
}
return msgs(items);
"""

TIMER = HELPERS + r"""
const c = sd.cycle;
if (!c || c.stage !== 'blogger') return [];
const S = Object.assign({ reminderMinutes: 2, escalationMinutes: 2 }, sd.settings || {});
const now = Date.now(); const last = Math.max(c.sentAt || 0, c.lastBloggerAt || 0);
const left = c.report.rubrics.filter(r => !c.decisions[r.i]).map(r => r.short);
if (!left.length) return [];
if ((c.reminders || 0) === 0 && now - last >= S.reminderMinutes * 60000) {
  c.reminders = 1; c.remindedAt = now; log('E3', 'напоминание блогеру');
  return msgs([{ chatId: sd.chats.blogger, text: '⏰ Напоминание (E3): ждём решение по рубрикам: ' + left.join(', ') + '. Нажми кнопки в сводке выше или напиши вопрос.' }]);
}
if (c.reminders === 1 && now - c.remindedAt >= S.escalationMinutes * 60000 && (c.lastBloggerAt || 0) < c.remindedAt) {
  c.reminders = 2; log('E4', 'эскалация PR: блогер молчит');
  return msgs([{ chatId: sd.chats.pr, text: '👔 PR-менеджеру — эскалация (E4): блогер не ответил после напоминания. Не согласованы: ' + left.join(', ') + '. Предлагаю обсудить на созвоне по контент-плану.\n(Демо: напоминание через ' + S.reminderMinutes + ' мин, эскалация через ' + S.escalationMinutes + ' мин; в рабочем режиме — 48 ч и 24 ч.)' }]);
}
return [];
"""
