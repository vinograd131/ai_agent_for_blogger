"""Расчёт бизнес-метрик процесса «Ежемесячный отчёт по статистике блогера».

Один модуль на всё: его используют дашборд (app.py) и проверка документа
(`python metrics.py` / `python metrics.py --check <документ.md>`),
поэтому цифры на дашборде и в документе совпадают.

Входные данные (папка data/):
  executions.csv — журнал выполнений n8n (WF0): статус, режим, время старта и окончания;
  events.csv     — журнал событий агента (Data Table agent_events): этап, статус, тип ошибки,
                   нужен ли человек, детали (метрики цикла F4, полнота данных и т. п.);
  meta.json      — дата и источник последней выгрузки.
Колонка source: real — выгружено из n8n, model — модельный пилот 30.11–08.12.2026 (generate_history.py).
Период наблюдения — 30.11–13.12.2026 и далее по мере работы агента; графики по дням (freq="D"),
карточки и сравнение с прошлым периодом — по неделям пн–вс (freq="W").
"""
from __future__ import annotations

import json
import sys
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

DATA_DIR = Path(__file__).parent / "data"
N8N_BASE = "https://lobanovakk.app.n8n.cloud"
WORKFLOW_IDS = {"WF0": "X7wGBcyPTTM51H4c", "WF8": "l3XFSpGM3UqxnM0R"}

# Норматив срока: отчёт запускается в Д-14 и должен быть согласован к Д-10 (TO-BE, ДЗ 1).
DEADLINE_HOURS = 4 * 24
# Норматив трудозатрат PR, мин (модель по TO-BE: проверка пакета + каждое ручное вмешательство).
PR_MIN_BASE = 25          # прочитать пакет, проверить выводы, утвердить, финальная проверка квот
PR_MIN_PER_ROUND = 10     # один круг доработки выводов
PR_MIN_PER_ESCALATION = 10  # спорная рубрика или молчание блогера
PR_MIN_PER_FIX = 5        # перепроверка цифры по замечанию блогера
PR_MIN_PER_INCIDENT = 5   # разбор сбоя агента и повтор (/retry)
PR_MIN_ASIS = (90, 120)   # трудозатраты PR до автоматизации (AS-IS)

AI_STEP_BY_ROUTE = {
    "report": "C6–C12 ИИ-аналитик",
    "pr_comment": "D6 Доработка выводов",
    "blogger_text": "E5/E7 Реплика блогера (ИИ)",
}
FAILED_EXEC_STATUSES = {"error", "crashed"}
PRODUCTION_MODES = {"webhook", "trigger"}


@dataclass(frozen=True)
class Target:
    """Цель метрики: target — целевое значение, warn/bad — границы жёлтой и красной зон."""
    code: str
    name: str
    unit: str
    target: float
    warn: float
    bad: float
    higher_is_better: bool
    group: str
    what: str

    def zone(self, value: float | None) -> str:
        if value is None or pd.isna(value):
            return "nodata"
        if self.higher_is_better:
            return "ok" if value >= self.warn else ("warn" if value >= self.bad else "bad")
        return "ok" if value <= self.warn else ("warn" if value <= self.bad else "bad")


TARGETS: dict[str, Target] = {t.code: t for t in [
    Target("M1", "Запас до срока Д-10", "дн.", 2.0, 0.0, -1.0, True, "Результативность",
           "Сколько дней осталось до срока согласования (Д-10) в момент закрытия цикла; < 0 — просрочка"),
    Target("M2", "Рубрики, согласованные без эскалации", "%", 100.0, 80.0, 60.0, True, "Результативность",
           "Доля рубрик, которые блогер согласовал кнопкой, без спора и без созвона"),
    Target("M3", "Круги доработки выводов", "кругов", 0.0, 1.0, 2.0, False, "Качество",
           "Сколько раз PR вернул выводы ИИ-аналитику на доработку"),
    Target("M4", "Ошибки в выводах и цифрах", "шт.", 0.0, 0.0, 1.0, False, "Качество",
           "Предупреждения контролёров (незнакомая цифра, рубрика без вывода) + исправления цифр по замечаниям блогера"),
    Target("M5", "Полнота данных", "%", 100.0, 100.0, 95.0, True, "Качество",
           "Доля публикаций месяца, по которым есть метрики"),
    Target("M6", "Трудозатраты PR на цикл", "мин", 40.0, 40.0, 60.0, False, "Эффективность",
           "Время PR на цикл по нормативу (AS-IS было 90–120 мин)"),
    Target("M7", "Доля неуспешных выполнений", "%", 0.0, 5.0, 10.0, False, "Надёжность агента",
           "Падения workflow + сбои ИИ-шагов от всех рабочих (не тестовых) выполнений"),
    Target("M8", "Задачи, требующие человека", "шт./цикл", 1.0, 1.0, 3.0, False, "Надёжность агента",
           "Эскалации, сбои и молчание блогера, где агент сам не справился"),
]}
# Вспомогательный показатель надёжности (не входит в 8 бизнес-метрик, но выводится на дашборд).
LATENCY_P95_TARGET_S = 60.0  # ИИ-анализ отчёта занимает до минуты; дольше — пользователь считает бота зависшим


# ---------------------------------------------------------------- загрузка

def _read(data_dir: Path, kind: str) -> pd.DataFrame:
    """Склеивает реальные (real_*.csv) и модельные (model_*.csv) данные одного вида."""
    parts = [pd.read_csv(p, dtype={"execution_id": str, "cycle_id": str}, keep_default_na=False, na_values=[""])
             for p in sorted(data_dir.glob(f"*_{kind}.csv"))]
    return pd.concat(parts, ignore_index=True)


EVENT_COLUMNS = ["ts", "execution_id", "workflow", "cycle_id", "route", "step", "event", "status",
                 "error_type", "needs_human", "details"]


def fetch_live(url: str, token: str, timeout: int = 20) -> pd.DataFrame:
    """Журнал agent_events напрямую из n8n через вебхук WF9 «Выгрузка метрик» (доступ по токену)."""
    import requests
    r = requests.get(url, headers={"X-Metrics-Token": token}, timeout=timeout)
    r.raise_for_status()
    rows = r.json().get("rows", [])
    ev = pd.DataFrame(rows).reindex(columns=EVENT_COLUMNS)
    ev["execution_id"] = ev["execution_id"].astype(str)
    ev["details"] = ev["details"].fillna("{}").astype(str)
    return ev.assign(source="real")


def _runs_to_executions(ev: pd.DataFrame) -> pd.DataFrame:
    """Строки RUN журнала (агент пишет их на каждый запуск) → выполнения WF0.
    Время ответа = от отправки сообщения в Telegram до записи журнала; у нажатий кнопок его нет (NaN).
    Падения (workflow_crash от WF8) тоже становятся выполнениями со статусом error — до записи RUN они не доходят."""
    runs = ev[ev["step"] == "RUN"]
    lat = runs["details"].map(lambda s: json.loads(s).get("latency_s") if isinstance(s, str) and s.strip() else None)
    ts = pd.to_datetime(runs["ts"], utc=True, format="ISO8601")
    started = ts - pd.to_timedelta(lat.fillna(0), unit="s")
    out = pd.DataFrame({"execution_id": runs["execution_id"], "workflow": "WF0", "status": "success", "mode": "webhook",
                        "started_at": started.dt.strftime("%Y-%m-%dT%H:%M:%S.%fZ"),
                        "stopped_at": ts.where(lat.notna()).dt.strftime("%Y-%m-%dT%H:%M:%S.%fZ"),
                        "source": runs["source"]})
    crash = ev[(ev["error_type"] == "workflow_crash") & (ev["workflow"] == "WF0")]
    out = pd.concat([out, pd.DataFrame({"execution_id": crash["execution_id"], "workflow": "WF0", "status": "error",
                                        "mode": "webhook", "started_at": crash["ts"], "stopped_at": None,
                                        "source": crash["source"]})], ignore_index=True)
    return out


def load(data_dir: Path = DATA_DIR, live_events: pd.DataFrame | None = None) -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    """Снимок из data/*.csv. Если передан живой журнал из n8n, он заменяет реальные события снимка;
    выполнения из снимка остаются (история до появления строк RUN), новые добавляются по строкам RUN."""
    ex = _read(data_dir, "executions")
    ev = _read(data_dir, "events")
    meta = json.loads((data_dir / "meta.json").read_text(encoding="utf-8")) if (data_dir / "meta.json").exists() else {}
    if live_events is not None:
        ev = pd.concat([ev[ev["source"] != "real"], live_events], ignore_index=True)
        meta = {"updated_at": pd.Timestamp.now(tz="UTC").strftime("%Y-%m-%dT%H:%M:%SZ"),
                "source": "n8n онлайн (вебхук WF9)", "live": True}
    ex = pd.concat([ex, _runs_to_executions(ev)], ignore_index=True)  # дубли по execution_id уберёт clean_executions
    ev = ev[ev["step"] != "RUN"]
    return clean_executions(ex), clean_events(ev), meta


def clean_executions(ex: pd.DataFrame) -> pd.DataFrame:
    ex = ex.copy()
    ex["started_at"] = pd.to_datetime(ex["started_at"], utc=True, errors="coerce", format="ISO8601")
    ex["stopped_at"] = pd.to_datetime(ex["stopped_at"], utc=True, errors="coerce", format="ISO8601")
    # Правила очистки: дубли по (workflow, execution_id) отбрасываются; без времени старта — не учитываются.
    ex = ex.drop_duplicates(["workflow", "execution_id"]).dropna(subset=["started_at"])
    ex["duration_s"] = (ex["stopped_at"] - ex["started_at"]).dt.total_seconds()
    ex["day"] = ex["started_at"].dt.strftime("%Y-%m-%d")
    ex["is_production"] = ex["mode"].isin(PRODUCTION_MODES)
    return ex.sort_values("started_at").reset_index(drop=True)


def clean_events(ev: pd.DataFrame) -> pd.DataFrame:
    ev = ev.copy()
    ev["ts"] = pd.to_datetime(ev["ts"], utc=True, errors="coerce", format="ISO8601")
    ev = ev.dropna(subset=["ts"])
    ev["needs_human"] = ev["needs_human"].astype(str).str.lower().isin(["true", "1"])
    ev["details"] = ev["details"].fillna("{}").map(lambda s: json.loads(s) if str(s).strip() else {})
    for col in ["cycle_id", "route", "error_type", "event", "step", "status"]:
        ev[col] = ev[col].fillna("")
    ev = ev.drop_duplicates(["ts", "execution_id", "step", "event"])
    return ev.sort_values("ts").reset_index(drop=True)


# ---------------------------------------------------------------- циклы отчёта

def cycles(ev: pd.DataFrame) -> pd.DataFrame:
    """Одна строка на цикл отчёта. Незавершённый цикл (нет cycle_done) остаётся с done_ts = NaT
    и не входит в метрики, кроме M5, до закрытия."""
    rows = []
    for cid, g in ev[ev["cycle_id"] != ""].groupby("cycle_id"):
        start = g[g["status"] == "cycle_start"]
        done = g[g["status"] == "cycle_done"]
        sd = start["details"].iloc[0] if len(start) else {}
        dd = done["details"].iloc[-1] if len(done) else {}
        start_ts = start["ts"].iloc[0] if len(start) else g["ts"].min()
        done_ts = done["ts"].iloc[-1] if len(done) else pd.NaT
        rows.append({
            "cycle_id": cid,
            "report_month": cid.split("#")[0],
            "day": start_ts.strftime("%Y-%m-%d"),
            "source": g["source"].iloc[0],
            "start_ts": start_ts,
            "done_ts": done_ts,
            "closed": len(done) > 0,
            "pubs_total": sd.get("pubs_total"),
            "pubs_with_metrics": sd.get("pubs_with_metrics"),
            "rework_rounds": dd.get("rework_rounds", int((g["status"] == "rework").sum())),
            "rubrics_total": dd.get("rubrics_total"),
            "rubrics_agreed": dd.get("rubrics_agreed"),
            "qa_mismatches": int(g["status"].eq("warning").sum()),
            "data_fixes": int((g["status"] == "data_fix").sum()),
            "escalations": int((g["status"] == "escalation").sum()),
            "errors": int((g["status"] == "error").sum()),
            "needs_human": int(g["needs_human"].sum()),
        })
    cy = pd.DataFrame(rows)
    if cy.empty:
        return cy
    cy["cycle_hours"] = (cy["done_ts"] - cy["start_ts"]).dt.total_seconds() / 3600
    cy = cy.sort_values("start_ts").reset_index(drop=True)
    # Незакрытый цикл, после которого PR запустил новый цикл за тот же месяц отчёта (/report или /retry),
    # считается заменённым: он не ждёт согласования, а его сбои остаются в журнале.
    later = cy.groupby("report_month")["start_ts"].transform("max")
    cy["superseded"] = ~cy["closed"] & (cy["start_ts"] < later)
    return cy


def cycle_metrics(cy: pd.DataFrame) -> pd.DataFrame:
    """M1–M6 и M8 по каждому циклу."""
    m = cy.copy()
    m["M1"] = ((DEADLINE_HOURS - m["cycle_hours"]) / 24).round(1)
    m["M2"] = (m["rubrics_agreed"] / m["rubrics_total"] * 100).round(1)
    m["M3"] = m["rework_rounds"].astype(float)
    m["M4"] = (m["qa_mismatches"] + m["data_fixes"]).astype(float)
    m["M5"] = (m["pubs_with_metrics"] / m["pubs_total"] * 100).round(1)
    m["M6"] = (PR_MIN_BASE + PR_MIN_PER_ROUND * m["rework_rounds"] + PR_MIN_PER_ESCALATION * m["escalations"]
               + PR_MIN_PER_FIX * m["data_fixes"] + PR_MIN_PER_INCIDENT * m["errors"]).astype(float)
    m["M8"] = m["needs_human"].astype(float)
    # Незакрытый цикл: итоговые значения ещё не известны — в метрики он не входит (кроме полноты данных M5,
    # которая известна сразу после расчёта отчёта); на дашборде он показан в блоке «Требует внимания».
    for col in ["M1", "M2", "M3", "M4", "M6", "M8"]:
        m.loc[~m["closed"], col] = float("nan")
    return m


# ---------------------------------------------------------------- надёжность агента

def incidents(ex: pd.DataFrame, ev: pd.DataFrame) -> pd.DataFrame:
    """Журнал сбоев — единый источник для карточек и таблицы на дашборде.
    Сбой = выполнение n8n со статусом error/crashed ИЛИ событие агента со статусом error
    (ветка ERR0: ИИ-шаг упал после 3 попыток, а n8n показывает выполнение как success)."""
    ev_err = ev[ev["status"] == "error"].copy()
    # ERR0 пишет этап «ERR»; конкретный ИИ-шаг определяется по маршруту запроса.
    ev_err["step"] = ev_err.apply(lambda r: AI_STEP_BY_ROUTE.get(r["route"], "ИИ-шаг (маршрут не записан)")
                                  if r["step"] == "ERR" else r["step"], axis=1)
    ev_err = ev_err.rename(columns={"ts": "time", "event": "message"})
    ev_err["kind"] = ev_err["error_type"].map(lambda t: "Падение workflow" if t == "workflow_crash" else "Сбой ИИ-шага")
    ev_err = ev_err[["time", "execution_id", "workflow", "cycle_id", "route", "step", "kind", "error_type",
                     "message", "needs_human", "source"]]
    # Падения из журнала n8n, по которым нет записи от WF8 (например, WF8 сам не сработал).
    crashed = ex[ex["status"].isin(FAILED_EXEC_STATUSES)]
    known = set(ev_err["execution_id"])
    extra = crashed[~crashed["execution_id"].isin(known)]
    extra = pd.DataFrame({
        "time": extra["started_at"], "execution_id": extra["execution_id"], "workflow": extra["workflow"],
        "cycle_id": "", "route": "", "step": "нет данных", "kind": "Падение workflow",
        "error_type": "unlogged_crash", "message": "Нет записи в журнале агента — смотреть выполнение в n8n",
        "needs_human": True, "source": extra["source"],
    })
    inc = pd.concat([ev_err, extra], ignore_index=True).sort_values("time", ascending=False)
    inc["day"] = inc["time"].dt.strftime("%Y-%m-%d")
    inc["n8n_url"] = inc.apply(_exec_url, axis=1)
    # Результаты разбора (заполняет PR после расследования): причина, действие, проверка.
    notes_path = DATA_DIR / "incident_notes.csv"
    if notes_path.exists():
        notes = pd.read_csv(notes_path, dtype=str).fillna("")
        inc = inc.merge(notes, on="execution_id", how="left")
    for col in ["cause", "action", "verified"]:
        if col not in inc:
            inc[col] = ""
        inc[col] = inc[col].fillna("")
    # Повторяющаяся ошибка: тот же тип на том же этапе встречался ≥ 2 раз за 30 дней до этого сбоя.
    inc["repeated"] = inc.apply(lambda r: ((inc["error_type"] == r["error_type"]) & (inc["step"] == r["step"])
                                           & (inc["time"] <= r["time"])
                                           & (inc["time"] > r["time"] - pd.Timedelta(days=30))).sum() >= 2, axis=1)
    return inc.reset_index(drop=True)


def _exec_url(r) -> str:
    wf = WORKFLOW_IDS.get(r["workflow"])
    if r["source"] != "real" or not wf or not str(r["execution_id"]).isdigit():
        return ""
    return f"{N8N_BASE}/workflow/{wf}/executions/{r['execution_id']}"


FREQ_NAMES = {"D": "день", "W": "неделя"}


def period_key(day: pd.Series, freq: str) -> pd.Series:
    """Ключ периода из даты YYYY-MM-DD: сам день (D) или понедельник его недели (W)."""
    if freq == "D":
        return day
    d = pd.to_datetime(day)
    return (d - pd.to_timedelta(d.dt.day_of_week, unit="D")).dt.strftime("%Y-%m-%d")


def period_label(key: str, freq: str) -> str:
    d = pd.Timestamp(key)
    if freq == "D":
        return d.strftime("%d.%m")
    return f"{d:%d.%m}–{d + pd.Timedelta(days=6):%d.%m}"


def reliability(ex: pd.DataFrame, inc: pd.DataFrame, freq: str = "D") -> pd.DataFrame:
    """M7 и время ответа по периодам. Учитываются только рабочие выполнения (webhook/trigger):
    ручные тестовые запуски из редактора n8n не отражают работу агента с людьми."""
    prod = ex[ex["is_production"] & (ex["workflow"] == "WF0")]
    failed_ids = set(inc.loc[inc["workflow"] == "WF0", "execution_id"])
    prod = prod.assign(failed=prod["execution_id"].isin(failed_ids), period=period_key(prod["day"], freq))
    g = prod.groupby("period")
    out = pd.DataFrame({
        "runs": g.size(),
        "failed": g["failed"].sum(),
        "p95_s": g["duration_s"].quantile(0.95).round(1),
        "median_s": g["duration_s"].median().round(1),
        "source": g["source"].agg(_source_mix),
    })
    out["M7"] = (out["failed"] / out["runs"] * 100).round(1)
    return out.reset_index()


def _source_mix(s: pd.Series) -> str:
    """real / model / mixed — если в периоде есть и модельные, и реальные данные."""
    u = set(s.dropna())
    return u.pop() if len(u) == 1 else ("mixed" if u else "")


# ---------------------------------------------------------------- сводка по периодам

def table(ex: pd.DataFrame, ev: pd.DataFrame, freq: str = "D") -> pd.DataFrame:
    """Таблица «период × метрика» — её показывают карточки (W), графики (D) и документ (W и D).
    Процессные метрики относятся к периоду запуска цикла; значение периода — среднее по его циклам."""
    cm = cycle_metrics(cycles(ev))
    if len(cm):
        cm = cm.assign(period=period_key(cm["day"], freq))
        proc = cm.groupby("period")[["M1", "M2", "M3", "M4", "M5", "M6", "M8"]].mean().round(1)
        proc["source"] = cm.groupby("period")["source"].agg(_source_mix)
    else:
        proc = pd.DataFrame(columns=["M1", "M2", "M3", "M4", "M5", "M6", "M8", "source"])
    rel = reliability(ex, incidents(ex, ev), freq).set_index("period")
    out = proc.join(rel[["M7", "runs", "failed", "p95_s"]], how="outer")
    src = pd.concat([proc["source"], rel["source"]], axis=1).apply(lambda r: _source_mix(pd.Series(list(r))), axis=1)
    out["source"] = src.reindex(out.index)
    out = out.sort_index().reset_index(names="period")
    out["label"] = out["period"].map(lambda k: period_label(k, freq))
    return out


def summary(ex: pd.DataFrame, ev: pd.DataFrame, freq: str = "W") -> pd.DataFrame:
    """Последнее значение каждой метрики (за последнюю неделю с данными), прошлый период и зона."""
    mo = table(ex, ev, freq)
    rows = []
    for code, t in TARGETS.items():
        s = mo[["period", "label", code, "source"]].dropna(subset=[code])
        cur = s.iloc[-1] if len(s) else None
        prev = s.iloc[-2] if len(s) > 1 else None
        val = None if cur is None else float(cur[code])
        rows.append({
            "code": code, "group": t.group, "name": t.name, "unit": t.unit,
            "period": None if cur is None else cur["label"],
            "source": None if cur is None else cur["source"],
            "value": val,
            "prev": None if prev is None else float(prev[code]),
            "target": t.target, "warn": t.warn, "bad": t.bad,
            "zone": t.zone(val),
        })
    return pd.DataFrame(rows)


# ---------------------------------------------------------------- CLI

def _fmt(v) -> str:
    if v is None or pd.isna(v):
        return "нет данных"
    return f"{v:g}".replace(".", ",")


SRC_DOC = {"real": "реальные", "model": "модельные", "mixed": "модельные + реальные"}


def report_markdown(ex, ev, freq: str = "W") -> str:
    mo = table(ex, ev, freq)
    codes = list(TARGETS)
    name = "Неделя (пн–вс)" if freq == "W" else "День"
    head = f"| {name} | Данные | " + " | ".join(f"{c} {TARGETS[c].name}, {TARGETS[c].unit}" for c in codes) + " |"
    sep = "|" + "---|" * (len(codes) + 2)
    lines = [head, sep]
    for _, r in mo.iterrows():
        lines.append(f"| {r['label']} | {SRC_DOC.get(r['source'], '')} | " + " | ".join(_fmt(r[c]) for c in codes) + " |")
    return "\n".join(lines)


def check_document(ex, ev, doc: Path) -> int:
    """Сверяет, что таблицы «неделя × метрика» и «день × метрика» в документе совпадают с расчётом."""
    text = doc.read_text(encoding="utf-8")
    expected = report_markdown(ex, ev, "W").splitlines()[2:] + report_markdown(ex, ev, "D").splitlines()[2:]
    missing = [ln for ln in expected if ln not in text]
    for ln in missing:
        print("НЕ НАЙДЕНО В ДОКУМЕНТЕ:", ln)
    print("OK: документ совпадает с расчётом" if not missing else f"Расхождений: {len(missing)}")
    return 1 if missing else 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    ex, ev, meta = load()
    if len(sys.argv) > 2 and sys.argv[1] == "--check":
        sys.exit(check_document(ex, ev, Path(sys.argv[2])))
    print(f"Данные на {meta.get('updated_at', '?')}")
    print(report_markdown(ex, ev, "W"))
    print()
    print(report_markdown(ex, ev, "D"))
    print()
    print(summary(ex, ev).to_string(index=False))
    inc = incidents(ex, ev)
    print(f"\nСбоев в журнале: {len(inc)}, требуют человека: {int(inc['needs_human'].sum())}, повторяющихся: {int(inc['repeated'].sum())}")
