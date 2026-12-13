"""Дашборд: процесс «Ежемесячный отчёт по статистике блогера» и ИИ-агент в n8n (ДЗ 3).

Запуск: streamlit run app.py
Все цифры считает metrics.py — тот же код, по которому составлен документ с описанием метрик.
"""
from __future__ import annotations

import os

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import metrics as M

DOC_URL = os.environ.get("METRICS_DOC_URL", "")
try:
    DOC_URL = st.secrets.get("METRICS_DOC_URL", DOC_URL)
except Exception:  # secrets.toml может отсутствовать при локальном запуске
    pass

# Палитра (light): серия — синий, статусы зарезервированы и всегда идут со значком и подписью.
BLUE, BLUE_LIGHT = "#257de0", "#84b9f3"
GOOD, WARN, BAD, GREY = "#0aac23", "#fbb315", "#dc3c3d", "#9c9c9c"
TEXT, TEXT2, GRID = "#191919", "#666666", "#ececec"
ZONE = {"ok": ("✅", "в норме", GOOD), "warn": ("⚠️", "внимание", WARN), "bad": ("⛔", "критично", BAD),
        "nodata": ("⏳", "нет данных", GREY)}
SRC = {"real": "реальные (n8n)", "model": "модельные (пилот)", "mixed": "модельные + реальные"}
TASKS = {"report": "сборка отчёта (/report)", "pr_comment": "доработка выводов по комментарию PR",
         "pr_button": "решение PR по пакету", "blogger_text": "ответ на реплику блогера",
         "rubric_button": "согласование рубрики", "status": "служебный запрос (/status, напоминание)"}

st.set_page_config(page_title="Мониторинг отчёта блогера и ИИ-агента", page_icon="📊", layout="wide")
st.markdown(f"""
<style>
.card {{border:1px solid {GRID}; border-left:6px solid var(--z); border-radius:8px; padding:10px 14px; height:100%;}}
.card .t {{font-size:0.85rem; color:{TEXT2}; margin-bottom:2px;}}
.card .v {{font-size:1.9rem; font-weight:600; color:{TEXT}; line-height:1.2;}}
.card .u {{font-size:0.95rem; color:{TEXT2}; font-weight:400;}}
.card .s {{font-size:0.8rem; color:{TEXT2};}}
.badge {{display:inline-block; font-size:0.78rem; padding:1px 8px; border-radius:10px; background:#f4f4f4; color:{TEXT};}}
</style>""", unsafe_allow_html=True)


# ------------------------------------------------------------------ данные
def _secret(name: str) -> str:
    try:
        return st.secrets.get(name, "") or os.environ.get(name, "")
    except Exception:
        return os.environ.get(name, "")


@st.cache_data(ttl=600, show_spinner="Загружаю журнал агента из n8n…")
def get_data():
    """Онлайн: журнал из n8n через вебхук WF9 (обновляется раз в 10 минут).
    Если вебхук не настроен или n8n не ответил — сохранённый снимок data/*.csv."""
    url, token = _secret("METRICS_WEBHOOK_URL"), _secret("METRICS_TOKEN")
    error = ""
    if url and token:
        try:
            ex, ev, meta = M.load(live_events=M.fetch_live(url, token))
            return ex, ev, meta, ""
        except Exception as e:  # сеть, 403, n8n выключен после окончания пробного периода
            error = f"{type(e).__name__}: {str(e)[:150]}"
    ex, ev, meta = M.load()
    return ex, ev, meta, error


ex_all, ev_all, meta, live_error = get_data()

with st.sidebar:
    if st.button("🔄 Обновить данные сейчас", help="Сбросить кэш и заново забрать журнал из n8n"):
        get_data.clear()
        st.rerun()
    st.header("Фильтры")
    show_model = st.toggle("Показывать модельный пилот", value=True,
                           help="30.11–08.12.2026 — модельный пилот (generate_history.py), "
                                "с 09.12.2026 — реальная работа агента в n8n.")
    ex = ex_all if show_model else ex_all[ex_all["source"] == "real"]
    ev = ev_all if show_model else ev_all[ev_all["source"] == "real"]
    days = sorted(set(ex["day"]) | set(ev["ts"].dt.strftime("%Y-%m-%d")))
    if len(days) > 1:
        p_from, p_to = st.select_slider("Период наблюдения (день)", options=days, value=(days[0], days[-1]),
                                        format_func=lambda d: f"{pd.Timestamp(d):%d.%m.%Y}")
    else:
        p_from = p_to = days[0] if days else ""
    ex = ex[(ex["day"] >= p_from) & (ex["day"] <= p_to)]
    ev = ev[(ev["ts"].dt.strftime("%Y-%m-%d") >= p_from) & (ev["ts"].dt.strftime("%Y-%m-%d") <= p_to)]
    st.divider()
    st.caption("Цвета зон: ✅ в норме · ⚠️ внимание · ⛔ критично · ⏳ нет данных. "
               "Цели и границы — из TO-BE-модели процесса (ДЗ 1).")

day_t = M.table(ex, ev, "D")      # графики — по дням
summ = M.summary(ex, ev, "W")     # карточки — последняя неделя к предыдущей
inc = M.incidents(ex, ev)
cm = M.cycle_metrics(M.cycles(ev)) if len(ev) else pd.DataFrame()
rel = M.reliability(ex, inc, "D")
rel["label"] = rel["period"].map(lambda k: M.period_label(k, "D"))
fmt_day = lambda d: f"{pd.Timestamp(d):%d.%m.%Y}" if d else "—"  # noqa: E731

# ------------------------------------------------------------------ шапка
st.title("📊 Ежемесячный отчёт по статистике блогера — процесс и ИИ-агент")
updated = pd.to_datetime(meta.get("updated_at")) if meta.get("updated_at") else None
c1, c2, c3 = st.columns([2, 2, 3])
c1.markdown(f"**Период наблюдения:** {fmt_day(p_from)} — {fmt_day(p_to)}  \nграфики по дням, карточки — неделя (пн–вс) к прошлой неделе")
mode_txt = "🟢 онлайн из n8n, обновление раз в 10 мин" if meta.get("live") else "сохранённый снимок"
c2.markdown((f"**Данные обновлены:** {updated:%d.%m.%Y %H:%M} UTC" if updated is not None else "**Данные обновлены:** —")
            + f"  \n{mode_txt}")
if live_error:
    st.warning(f"n8n сейчас недоступен — показан сохранённый снимок данных. Причина: {live_error}")
c3.markdown("**Источники:** журнал выполнений n8n и журнал событий агента `agent_events`"
            + (f" · [методика расчёта]({DOC_URL})" if DOC_URL else ""))
st.caption("30.11–08.12.2026 — **модельный пилот** (полые маркеры), с 09.12.2026 — **реальные данные** агента из n8n "
           "(заливка). Процессные метрики считаются по циклу отчёта и относятся к дню его запуска; "
           "за неделю — среднее по циклам недели.")

# ------------------------------------------------------------------ 1. Общее состояние
st.header("1. Общее состояние")
zones = summ["zone"].value_counts()
st.markdown(" · ".join(f"{ZONE[z][0]} {ZONE[z][1]}: **{zones.get(z, 0)}**" for z in ["ok", "warn", "bad", "nodata"]))


def fmt(v, unit=""):
    if v is None or pd.isna(v):
        return "—"
    s = f"{v:,.1f}".rstrip("0").rstrip(".").replace(",", " ").replace(".", ",")
    return f"{s}"


def delta_html(row) -> str:
    if row["prev"] is None or pd.isna(row["prev"]) or row["value"] is None:
        return "нет прошлой недели"
    d = row["value"] - row["prev"]
    if abs(d) < 1e-9:
        return "= без изменений к прошлой неделе"
    better = (d > 0) == M.TARGETS[row["code"]].higher_is_better
    arrow = "▲" if d > 0 else "▼"
    word = "лучше" if better else "хуже"
    return f"{arrow} {fmt(abs(d))} к прошлой неделе ({word})"


def card(row):
    icon, label, color = ZONE[row["zone"]]
    t = M.TARGETS[row["code"]]
    sign = "≥" if t.higher_is_better else "≤"
    src = SRC.get(row["source"], "")
    st.markdown(f"""<div class="card" style="--z:{color}">
<div class="t">{row['code']} · {row['name']}</div>
<div class="v">{fmt(row['value'])} <span class="u">{row['unit']}</span></div>
<div class="s"><span class="badge">{icon} {label}</span> цель {fmt(t.target)} · норма {sign} {fmt(t.warn)} {row['unit']}</div>
<div class="s">{delta_html(row)}</div>
<div class="s">неделя {row['period'] or '—'} · {src}</div></div>""", unsafe_allow_html=True)


groups = ["Результативность", "Качество", "Эффективность", "Надёжность агента"]
cols = st.columns(4)
for col, g in zip(cols, groups):
    with col:
        st.subheader(g)
        for _, r in summ[summ["group"] == g].iterrows():
            card(r)
            st.write("")

# Требует внимания
st.subheader("🔔 Требует внимания человека")
attention = []
for _, r in summ[summ["zone"].isin(["warn", "bad"])].iterrows():
    attention.append(f"{ZONE[r['zone']][0]} **{r['code']} {r['name']}** = {fmt(r['value'])} {r['unit']} "
                     f"(граница {fmt(r['warn'])}) за неделю {r['period']}")
week_from = (pd.Timestamp(p_to) - pd.Timedelta(days=pd.Timestamp(p_to).dayofweek)).strftime("%Y-%m-%d") if p_to else ""
week_txt = M.period_label(week_from, "W") if week_from else "—"
recent = inc[(inc["day"] >= week_from) & inc["needs_human"]] if len(inc) else inc
pending = recent[recent["cause"].fillna("") == ""] if len(recent) else recent
if len(pending):
    attention.append(f"⛔ Сбоев агента за неделю {week_txt}, которые ждут разбора: **{len(pending)}** — см. журнал (раздел 4)")
elif len(recent):
    attention.append(f"✅ Сбоев агента за неделю {week_txt}: {len(recent)}, все разобраны — см. журнал (раздел 4)")
rep = inc[inc["repeated"]]
if len(rep):
    since = (pd.Timestamp(p_to) - pd.Timedelta(days=13)).strftime("%Y-%m-%d")  # повторы за последние 14 дней
    for (et, stp), g in rep[rep["day"] >= since].groupby(["error_type", "step"]):
        same = inc[(inc["error_type"] == et) & (inc["step"] == stp)]
        head = (f"**Повторяющаяся ошибка** `{et}` на этапе «{stp}»: {len(same)} случаев, "
                f"последний {g['time'].max():%d.%m.%Y}")
        if (same["action"].fillna("") != "").all():  # по всем случаям есть разбор с действием — доработка сделана
            attention.append(f"✅ {head} — агент доработан: {same['action'].iloc[0]}")
        else:
            attention.append(f"⚠️ {head} — нужна доработка агента")
open_cycles = cm[~cm["closed"] & ~cm["superseded"]] if len(cm) else cm
if len(open_cycles):
    open_c = open_cycles.iloc[-1]
    attention.append(f"⏳ Цикл отчёта за {open_c['report_month']} ещё не согласован (запущен {open_c['start_ts']:%d.%m %H:%M})")
if attention:
    for a in attention:
        st.markdown("- " + a)
else:
    st.success("✅ Всё в норме: метрики в целевых границах, новых сбоев нет.")

# ------------------------------------------------------------------ 2. Процесс
st.header("2. Процесс: результативность, качество, эффективность")
st.caption("Точка — день, в который запущен цикл отчёта (в дни без циклов точек нет); пунктир — цель; "
           "фон — зоны: зелёная (норма), жёлтая (внимание), красная (критично).")


def trend(code: str, data: pd.DataFrame, height=260):
    t = M.TARGETS[code]
    d = data[["label", code, "source"]].dropna(subset=[code])
    fig = go.Figure()
    if d.empty:
        fig.add_annotation(text="нет данных за период", showarrow=False, font=dict(color=TEXT2))
    else:
        vals = list(d[code]) + [t.target, t.warn, t.bad]
        lo, hi = min(vals), max(vals)
        pad = (hi - lo) * 0.15 or 1
        lo, hi = lo - pad, hi + pad
        # зоны
        if t.higher_is_better:
            bands = [(t.warn, hi, GOOD), (t.bad, t.warn, WARN), (lo, t.bad, BAD)]
        else:
            bands = [(lo, t.warn, GOOD), (t.warn, t.bad, WARN), (t.bad, hi, BAD)]
        for y0, y1, c in bands:
            if y1 > y0:
                fig.add_hrect(y0=y0, y1=y1, fillcolor=c, opacity=0.08, line_width=0, layer="below")
        fig.add_hline(y=t.target, line_dash="dash", line_color=TEXT2, line_width=1,
                      annotation_text=f"цель {fmt(t.target)}", annotation_position="top left",
                      annotation_font=dict(size=11, color=TEXT2))
        fig.add_trace(go.Scatter(
            x=d["label"], y=d[code], mode="lines+markers", line=dict(color=BLUE, width=2),
            marker=dict(size=9, color=[BLUE if s == "real" else "white" for s in d["source"]],
                        line=dict(color=BLUE, width=2)),
            customdata=[SRC.get(s, s) for s in d["source"]],
            hovertemplate="%{x}: <b>%{y}</b> " + t.unit + "<br>%{customdata}<extra></extra>", showlegend=False))
        last = d.iloc[-1]
        fig.add_annotation(x=last["label"], y=last[code], text=f"<b>{fmt(last[code])}</b>", showarrow=False,
                           yshift=14, font=dict(color=TEXT, size=12))
        fig.update_yaxes(range=[lo, hi])
    fig.update_layout(title=dict(text=f"{code} · {t.name}, {t.unit}", font=dict(size=14, color=TEXT)),
                      height=height, margin=dict(l=10, r=10, t=40, b=10), plot_bgcolor="white",
                      hovermode="x unified")
    fig.update_xaxes(type="category", title=None, gridcolor=GRID)
    fig.update_yaxes(title=None, gridcolor=GRID, zeroline=False)
    return fig


for row_codes in (["M1", "M2", "M3"], ["M4", "M5", "M6"]):
    cols = st.columns(3)
    for col, code in zip(cols, row_codes):
        col.plotly_chart(trend(code, day_t), use_container_width=True)
        col.caption(M.TARGETS[code].what)

with st.expander("Циклы отчёта — исходные данные для M1–M6, M8"):
    if len(cm):
        cm = cm.assign(state=cm.apply(lambda r: "✅ согласован" if r["closed"] else
                                      ("↻ заменён перезапуском" if r["superseded"] else "⏳ в работе"), axis=1))
        show = cm[["report_month", "state", "day", "source", "start_ts", "done_ts", "cycle_hours", "pubs_total",
                   "pubs_with_metrics", "rework_rounds", "rubrics_total", "rubrics_agreed", "qa_mismatches",
                   "data_fixes", "escalations", "errors", "M1", "M2", "M3", "M4", "M5", "M6", "M8"]].copy()
        show["source"] = show["source"].map(SRC)
        st.dataframe(show.round(1), use_container_width=True, hide_index=True)
    else:
        st.info("Нет циклов за выбранный период.")

# ------------------------------------------------------------------ 3. Надёжность агента
st.header("3. Надёжность ИИ-агента")
prod = ex[ex["is_production"] & (ex["workflow"] == "WF0")]
failed_ids = set(inc.loc[inc["workflow"] == "WF0", "execution_id"])
n_runs, n_failed = len(prod), int(prod["execution_id"].isin(failed_ids).sum())
rate = n_failed / n_runs * 100 if n_runs else float("nan")
p95 = prod["duration_s"].quantile(0.95) if n_runs else float("nan")
k = st.columns(5)
z7 = M.TARGETS["M7"].zone(rate)
zp = "nodata" if pd.isna(p95) else ("ok" if p95 <= M.LATENCY_P95_TARGET_S else "bad")
k[0].metric("Рабочих выполнений WF0", f"{n_runs}", help="Запуски из Telegram (webhook). Ручные тесты из редактора не учитываются.")
k[1].metric("Неуспешных выполнений", f"{n_failed}", help="Падения workflow (WF8) + сбои ИИ-шагов (ветка ERR0)")
k[2].metric(f"Доля неуспешных (M7) · цель ≤ {fmt(M.TARGETS['M7'].warn)} %", f"{fmt(rate)} %",
            delta=f"{ZONE[z7][0]} {ZONE[z7][1]}", delta_color="off", help="Критично > 10 %")
k[3].metric("Сбоев, требующих человека", f"{int(inc['needs_human'].sum())}", help="Сбои, после которых нужен /retry или разбор PR")
k[4].metric(f"p95 времени ответа · цель ≤ {fmt(M.LATENCY_P95_TARGET_S)} с", f"{fmt(p95)} с",
            delta=f"{ZONE[zp][0]} {ZONE[zp][1]}", delta_color="off")
st.caption(f"Карточки этого раздела — за весь выбранный период {fmt_day(p_from)} — {fmt_day(p_to)} "
           f"(карточка M7 в разделе 1 — за последнюю неделю). Считаются по журналу сбоев (раздел 4): "
           f"{len(inc)} записей, из них по WF0 — {n_failed}.")

a, b = st.columns(2)
with a:
    fig = go.Figure()
    fig.add_bar(x=rel["label"], y=rel["runs"] - rel["failed"], name="успешные", marker_color=BLUE_LIGHT,
                hovertemplate="%{x}: %{y} успешных<extra></extra>")
    fig.add_bar(x=rel["label"], y=rel["failed"], name="неуспешные ⛔", marker_color=BAD,
                text=[f"{int(f)} · {fmt(r)} %" if f else "" for f, r in zip(rel["failed"], rel["M7"])],
                textposition="outside", hovertemplate="%{x}: %{y} неуспешных<extra></extra>")
    fig.update_layout(barmode="stack", bargap=0.35, height=300, plot_bgcolor="white",
                      title=dict(text="Выполнения WF0 по дням, шт. (подпись — число и доля сбоев)", font=dict(size=14)),
                      margin=dict(l=10, r=10, t=40, b=10), legend=dict(orientation="h", y=-0.15))
    fig.update_xaxes(type="category")
    fig.update_yaxes(gridcolor=GRID)
    st.plotly_chart(fig, use_container_width=True)
with b:
    st.plotly_chart(trend("M7", day_t, height=300), use_container_width=True)

a, b = st.columns(2)
with a:
    if len(inc):
        by = (inc.groupby(["step", "error_type"]).agg(n=("execution_id", "size"), rep=("repeated", "any"))
              .reset_index().sort_values("n"))
        by["label"] = by["step"] + " · " + by["error_type"]
        fig = go.Figure(go.Bar(
            y=by["label"], x=by["n"], orientation="h",
            marker_color=[BAD if r else BLUE for r in by["rep"]],
            text=[f"{n}{' · повторяется' if r else ''}" for n, r in zip(by["n"], by["rep"])], textposition="outside",
            hovertemplate="%{y}: %{x} сбоев<extra></extra>"))
        fig.update_layout(height=320, plot_bgcolor="white", margin=dict(l=10, r=40, t=40, b=10),
                          title=dict(text="Сбои по этапам и типам ошибок, шт. (красный — повторяющиеся)", font=dict(size=14)))
        fig.update_xaxes(gridcolor=GRID, dtick=1)
        st.plotly_chart(fig, use_container_width=True)
    else:
        st.info("Сбоев за период нет.")
with b:
    fig = go.Figure()
    fig.add_hrect(y0=0, y1=M.LATENCY_P95_TARGET_S, fillcolor=GOOD, opacity=0.08, line_width=0)
    fig.add_hline(y=M.LATENCY_P95_TARGET_S, line_dash="dash", line_color=TEXT2,
                  annotation_text=f"цель ≤ {fmt(M.LATENCY_P95_TARGET_S)} с", annotation_position="top left")
    fig.add_scatter(x=rel["label"], y=rel["p95_s"], mode="lines+markers", line=dict(color=BLUE, width=2),
                    marker=dict(size=9), name="p95", hovertemplate="%{x}: p95 %{y} с<extra></extra>")
    fig.update_layout(height=320, plot_bgcolor="white", margin=dict(l=10, r=10, t=40, b=10), showlegend=False,
                      title=dict(text="Время ответа агента по дням, p95, с (95 % запросов быстрее)", font=dict(size=14)))
    fig.update_xaxes(type="category")
    fig.update_yaxes(gridcolor=GRID, rangemode="tozero")
    st.plotly_chart(fig, use_container_width=True)

# ------------------------------------------------------------------ 4. Журнал сбоев
st.header("4. Журнал сбоев агента")
if len(inc):
    f1, f2, f3 = st.columns(3)
    kinds = f1.multiselect("Вид", sorted(inc["kind"].unique()), default=sorted(inc["kind"].unique()))
    types = f2.multiselect("Тип ошибки", sorted(inc["error_type"].unique()), default=sorted(inc["error_type"].unique()))
    only_human = f3.toggle("Только требующие человека", value=False)
    j = inc[inc["kind"].isin(kinds) & inc["error_type"].isin(types)]
    if only_human:
        j = j[j["needs_human"]]
    view = pd.DataFrame({
        "Время (UTC)": j["time"].dt.strftime("%d.%m.%Y %H:%M:%S"),
        "Workflow": j["workflow"], "Выполнение": j["execution_id"], "Задача": j["route"].map(lambda r: TASKS.get(r, r or "—")),
        "Этап сбоя": j["step"], "Вид": j["kind"], "Тип ошибки": j["error_type"], "Причина (текст ошибки)": j["message"],
        "Нужен человек": j["needs_human"].map({True: "да", False: "нет"}),
        "Повторяется": j["repeated"].map({True: "⚠️ да", False: "нет"}),
        "Разбор": j["cause"].map(lambda c: "✅ проведён" if c else "ожидает"),
        "Данные": j["source"].map(SRC), "Открыть в n8n": j["n8n_url"],
    })
    st.dataframe(view, use_container_width=True, hide_index=True,
                 column_config={"Открыть в n8n": st.column_config.LinkColumn(display_text="выполнение ↗")})
    st.caption(f"Показано {len(view)} из {len(inc)} записей. Источник: Data Table agent_events (записи ERR0 и WF8) "
               "+ выполнения n8n со статусом error без записи в журнале.")
else:
    st.success("✅ За выбранный период сбоев нет.")

# ------------------------------------------------------------------ 5. Разбор сбоя
st.header("5. Как обнаруживается и разбирается сбой")
PLAYBOOK = {
    "ai_model_error": ("ИИ-шаг вернул ошибку модели (неверное имя модели или недоступна модель).",
                       "Проверить ноду модели и credential OpenAI, исправить модель, нажать /retry."),
    "ai_timeout": ("Модель не ответила за отведённое время даже после 3 попыток (Retry On Fail).",
                   "Повторить /retry; если повторяется — увеличить таймаут, сократить промпт, разбить задачу."),
    "ai_rate_limit": ("Превышен лимит запросов к модели (429).",
                      "Подождать минуту и повторить; при повторах — увеличить паузу между попытками."),
    "ai_step_failure": ("ИИ-шаг упал по другой причине — текст ошибки в журнале.",
                        "Открыть выполнение в n8n, посмотреть ошибку ноды, исправить и повторить."),
    "workflow_crash": ("Нода упала, сработал обработчик ошибок WF8 — PR получил уведомление в Telegram.",
                       "Открыть выполнение по ссылке, найти ноду из журнала, исправить данные или ноду, повторить действие."),
    "unlogged_crash": ("Выполнение упало, но записи в журнале агента нет (обработчик WF8 не сработал).",
                       "Открыть выполнение в n8n; проверить, что у WF0 указан errorWorkflow = WF8."),
}
if len(inc):
    real_first = inc.sort_values(["source", "time"], ascending=[False, False])  # реальные сбои — первыми
    options = real_first.index.tolist()
    label = lambda i: (f"{inc.loc[i, 'time']:%d.%m.%Y %H:%M} · {inc.loc[i, 'error_type']} · "  # noqa: E731
                       f"{inc.loc[i, 'step']} · {SRC.get(inc.loc[i, 'source'])}")
    pick = st.selectbox("Сбой для разбора", options, format_func=label)
    r = inc.loc[pick]
    cause, action = PLAYBOOK.get(r["error_type"], ("Неизвестный тип ошибки.", "Открыть выполнение в n8n."))
    if r["cause"]:  # есть результат разбора — показываем фактическую причину вместо типовой
        cause, action = "**Фактическая причина (разбор):** " + r["cause"], r["action"]
    same = inc[(inc["error_type"] == r["error_type"]) & (inc["step"] == r["step"])]
    steps = [
        ("1. Симптом", "Пользователь получил в Telegram «⚠️ Не получилось обработать запрос: сервис ИИ не ответил "
         "после 3 попыток», PR — сообщение о сбое ИИ-шага (ветка ERR0)." if r["kind"] == "Сбой ИИ-шага" else
         "PR-менеджер получил в Telegram уведомление «🚨 Сбой workflow…» с нодой и текстом ошибки (обработчик WF8)."),
        ("2. Обнаружение", f"Карточка «Неуспешных выполнений» выросла; в журнале (раздел 4) запись "
         f"от {r['time']:%d.%m.%Y %H:%M} UTC, выполнение **{r['execution_id']}**, задача «{TASKS.get(r['route'], r['route'] or '—')}»"
         + (f" — [открыть в n8n]({r['n8n_url']})." if r["n8n_url"] else ".")),
        ("3. Локализация", f"Этап сбоя: **{r['step']}**; тип: `{r['error_type']}`; текст: «{r['message'][:300]}»."),
        ("4. Причина", cause + (f" Такой же сбой на этом этапе встречался {len(same)} раз(а) — "
                                "это **повторяющаяся** ошибка, нужна доработка агента." if r["repeated"] else "")),
        ("5. Действие", action),
        ("6. Проверка", (r["verified"] + " " if r["verified"] else "") +
         "Повторить действие в боте и убедиться, что в журнале нет новой записи, а карточка M7 в зелёной зоне."),
    ]
    for title, text in steps:
        st.markdown(f"**{title}.** {text}")

# ------------------------------------------------------------------ методика
st.header("Методика")
with st.expander("Определения метрик, цели и границы", expanded=False):
    rows = [{"Код": t.code, "Группа": t.group, "Метрика": t.name, "Ед.": t.unit, "Что измеряет": t.what,
             "Цель": t.target, "Жёлтая зона от": t.warn, "Красная зона от": t.bad,
             "Лучше, когда": "больше" if t.higher_is_better else "меньше"} for t in M.TARGETS.values()]
    st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)
    st.markdown(
        f"- **M1** = (норматив {M.DEADLINE_HOURS // 24} дн. от запуска Д-14 до Д-10 − длительность цикла) в днях.\n"
        "- **M2** = рубрики, согласованные кнопкой / все рубрики × 100 %.\n"
        "- **M3** = число возвратов выводов на доработку (D4 → D5/D6).\n"
        "- **M4** = предупреждения контролёров цифр QA1/QA2 + исправления данных E9–E10.\n"
        "- **M5** = публикации с метриками / все публикации отчётного месяца × 100 %.\n"
        f"- **M6** = {M.PR_MIN_BASE} мин + {M.PR_MIN_PER_ROUND} мин × круг доработки + {M.PR_MIN_PER_ESCALATION} мин × эскалация "
        f"+ {M.PR_MIN_PER_FIX} мин × исправление + {M.PR_MIN_PER_INCIDENT} мин × сбой ИИ (норматив; AS-IS — 90–120 мин).\n"
        "- **M7** = неуспешные рабочие выполнения WF0 / все рабочие выполнения × 100 %.\n"
        "- **M8** = события цикла с пометкой «нужен человек» (эскалации, молчание блогера, сбои).\n"
        "- Процессные метрики относятся к дню запуска цикла, за неделю — среднее по циклам недели; "
        "незакрытый цикл не входит в M1–M4, M6, M8; цикл, перезапущенный новым /report, помечается «заменён».")
    if DOC_URL:
        st.markdown(f"Полное описание: [документ с методикой]({DOC_URL}).")
