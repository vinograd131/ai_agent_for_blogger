"""Модельная история работы агента за 6 циклов (отчёты за май–октябрь 2026).

Зачем: реальный агент (n8n, ДЗ 2) запущен в декабре 2026, и за это время прошёл один цикл.
Чтобы показать динамику метрик и повторяющиеся ошибки, история смоделирована по тем же полям,
что пишет агент в Data Table agent_events и n8n в журнал выполнений. Все строки помечены source=model.

Сценарий истории (заложен в CYCLES):
  * май–июнь: агент только внедрён — частые таймауты ИИ-шага (ai_timeout), просрочка Д-10, много доработок;
  * июль: добавлены Retry On Fail и контролёр цифр — таймауты реже, но падает отправка длинного пакета PR;
  * август: длинный пакет режется на части (D1) — падения ушли;
  * сентябрь–октябрь: процесс стабилен, остаются единичные сбои лимита ИИ.

Запуск: python generate_history.py  → data/model_executions.csv, data/model_events.csv
Seed фиксирован, поэтому результат воспроизводим.
"""
from __future__ import annotations

import json
import random
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd

SEED = 42
OUT = Path(__file__).parent / "data"

# report_month, старт (Д-14), длительность цикла ч, круги доработки, спорные рубрики, исправления данных,
# расхождения контролёра, публикаций всего / с метриками, рубрик, сбои ИИ (тип), падения workflow (нода, текст),
# молчание блогера (эскалаций E4)
CYCLES = [
    dict(month="2026-05", start="2026-06-17T09:00:00Z", hours=131, rounds=2, disputes=2, fixes=2, qa=2,
         pubs=26, with_metrics=24, rubrics=4, ai_errors=[("ai_timeout", "report"), ("ai_timeout", "report")],
         crashes=[("E1 Сводка блогеру с кнопками", "Bad Request: message is too long")], silent=1),
    dict(month="2026-06", start="2026-07-17T09:00:00Z", hours=104, rounds=1, disputes=1, fixes=1, qa=2,
         pubs=27, with_metrics=26, rubrics=4, ai_errors=[("ai_timeout", "report"), ("ai_timeout", "report"), ("ai_timeout", "pr_comment")],
         crashes=[("D1 Пакет на проверку PR", "Bad Request: message is too long")], silent=1),
    dict(month="2026-07", start="2026-08-17T09:00:00Z", hours=83, rounds=1, disputes=1, fixes=1, qa=1,
         pubs=28, with_metrics=27, rubrics=4, ai_errors=[("ai_timeout", "report")],
         crashes=[("D1 Пакет на проверку PR", "Bad Request: message is too long")], silent=0),
    dict(month="2026-08", start="2026-09-17T09:00:00Z", hours=71, rounds=0, disputes=1, fixes=0, qa=0,
         pubs=29, with_metrics=29, rubrics=4, ai_errors=[], crashes=[], silent=0),
    dict(month="2026-09", start="2026-10-16T09:00:00Z", hours=62, rounds=1, disputes=0, fixes=1, qa=0,
         pubs=30, with_metrics=30, rubrics=4, ai_errors=[("ai_rate_limit", "blogger_text")], crashes=[], silent=0),
    dict(month="2026-10", start="2026-11-17T09:00:00Z", hours=53, rounds=0, disputes=0, fixes=0, qa=0,
         pubs=28, with_metrics=28, rubrics=4, ai_errors=[], crashes=[], silent=0),
]

AI_MESSAGES = {
    "ai_timeout": "сбой ИИ-шага: {\"message\":\"Request timed out after 60000 ms\",\"name\":\"NodeApiError\"}",
    "ai_rate_limit": "сбой ИИ-шага: {\"message\":\"429 Rate limit reached for requests\",\"name\":\"NodeApiError\"}",
}


def iso(t: datetime) -> str:
    return t.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.") + f"{t.microsecond // 1000:03d}Z"


def main() -> None:
    rnd = random.Random(SEED)
    ex_rows, ev_rows = [], []
    exec_id = 0

    def add_exec(t: datetime, route: str, status: str = "success", slow: bool = False) -> str:
        nonlocal exec_id
        exec_id += 1
        eid = f"m{exec_id}"
        dur = rnd.uniform(15, 60) if slow else rnd.lognormvariate(0.5, 0.6)
        ex_rows.append(dict(execution_id=eid, workflow="WF0", status=status, mode="webhook",
                            started_at=iso(t), stopped_at=iso(t + timedelta(seconds=dur)), source="model"))
        return eid

    def add_event(t, eid, cid, route, step, event, status, error_type="", needs_human=False, details=None, wf="WF0"):
        ev_rows.append(dict(ts=iso(t), execution_id=eid, workflow=wf, cycle_id=cid, route=route, step=step,
                            event=event, status=status, error_type=error_type, needs_human=needs_human,
                            details=json.dumps(details or {}, ensure_ascii=False), source="model"))

    for c in CYCLES:
        t0 = datetime.fromisoformat(c["start"].replace("Z", "+00:00"))
        cid = f"{c['month']}#{int(t0.timestamp() * 1000)}"
        end = t0 + timedelta(hours=c["hours"])
        span = (end - t0).total_seconds()
        at = lambda frac: t0 + timedelta(seconds=span * frac + rnd.uniform(0, 600))  # noqa: E731

        # Сбои ИИ при запуске отчёта: сначала падения, потом успешный /retry.
        for k, (et, route) in enumerate(c["ai_errors"]):
            t = at(0.0) if route == "report" else at(rnd.uniform(0.2, 0.8))
            eid = add_exec(t, route, slow=True)
            add_event(t + timedelta(seconds=40), eid, cid, route, "ERR", AI_MESSAGES[et], "error", et, True)

        t = at(0.01)
        eid = add_exec(t, "report", slow=True)
        add_event(t + timedelta(seconds=2), eid, cid, "report", "B1–B13",
                  f"данные проверены, отчёт рассчитан: {c['with_metrics']} публикаций, 2 аномалии", "cycle_start",
                  details=dict(pubs_total=c["pubs"], pubs_with_metrics=c["with_metrics"], anomalies=2))
        add_event(t + timedelta(seconds=30), eid, cid, "report", "QA",
                  f"контролёр: незнакомых цифр {c['qa']}, рубрик без вывода 0",
                  "warning" if c["qa"] else "ok", "qa_mismatch" if c["qa"] else "",
                  details=dict(unknown_numbers=c["qa"], rubrics_without_conclusion=0))

        for r in range(c["rounds"]):
            t = at(0.1 + 0.1 * r)
            eid = add_exec(t, "pr_button")
            add_event(t + timedelta(seconds=1), eid, cid, "pr_button", "D4", "PR вернул на доработку", "rework")
            t = t + timedelta(minutes=rnd.uniform(3, 20))
            eid = add_exec(t, "pr_comment", slow=True)
            add_event(t + timedelta(seconds=1), eid, cid, "pr_comment", "D5", "комментарий PR: уточнить вывод по рубрике", "ok")

        t = at(0.3)
        eid = add_exec(t, "pr_button")
        add_event(t + timedelta(seconds=1), eid, cid, "pr_button", "D4", "PR утвердил выводы, сводка отправлена блогеру", "ok")

        for node, msg in c["crashes"]:
            t = at(rnd.uniform(0.15, 0.35))
            eid = add_exec(t, "pr_button", status="error")
            add_event(t + timedelta(seconds=3), eid, "", "", node, msg, "error", "workflow_crash", True,
                      details=dict(mode="webhook", error_name="NodeApiError"), wf="WF0")

        for _ in range(c["silent"]):
            t = at(0.55)
            eid = add_exec(t, "status")
            add_event(t, eid, cid, "status", "E3", "напоминание блогеру", "reminder")
            t = at(0.75)
            eid = add_exec(t, "status")
            add_event(t, eid, cid, "status", "E4", "эскалация PR: блогер молчит", "escalation", "blogger_silent", True)

        questions = rnd.randint(1, 4)
        for _ in range(questions):
            t = at(rnd.uniform(0.4, 0.9))
            eid = add_exec(t, "blogger_text", slow=True)
            add_event(t + timedelta(seconds=2), eid, cid, "blogger_text", "E5", "реплика блогера: question", "ok")
            add_event(t + timedelta(seconds=20), eid, cid, "blogger_text", "QA2", "ответ блогеру, незнакомых цифр 0", "ok")

        for _ in range(c["fixes"]):
            t = at(rnd.uniform(0.5, 0.9))
            eid = add_exec(t, "blogger_text", slow=True)
            add_event(t + timedelta(seconds=3), eid, cid, "blogger_text", "E9–E10",
                      "исправлены просмотры по замечанию блогера", "data_fix", "data_mismatch")

        names = ["Разборы составов", "Влоги", "Закулисье", "Советы по уходу"][: c["rubrics"]]
        for i, name in enumerate(names):
            t = at(rnd.uniform(0.6, 0.97))
            eid = add_exec(t, "rubric_button")
            if i < c["disputes"]:
                add_event(t + timedelta(seconds=1), eid, cid, "rubric_button", "E11", f"спорная рубрика: {name}",
                          "escalation", "disputed_rubric", True)
            else:
                add_event(t + timedelta(seconds=1), eid, cid, "rubric_button", "E8", f"согласовано: {name}", "ok")

        eid = add_exec(end, "rubric_button")
        add_event(end + timedelta(seconds=1), eid, cid, "rubric_button", "F1–F5", "отчёт согласован и зафиксирован",
                  "cycle_done", details=dict(cycle_minutes=round(c["hours"] * 60), rework_rounds=c["rounds"],
                                             disputes=c["disputes"], data_fixes=c["fixes"], blogger_questions=questions,
                                             rubrics_total=c["rubrics"], rubrics_agreed=c["rubrics"] - c["disputes"]))

        # Служебные запросы вне цикла (/status, /help) — нагрузка без событий процесса.
        for _ in range(rnd.randint(15, 25)):
            add_exec(t0 + timedelta(seconds=rnd.uniform(0, span)), "status")

    OUT.mkdir(exist_ok=True)
    pd.DataFrame(ex_rows).sort_values("started_at").to_csv(OUT / "model_executions.csv", index=False)
    pd.DataFrame(ev_rows).sort_values("ts").to_csv(OUT / "model_events.csv", index=False)
    print(f"model_executions.csv: {len(ex_rows)} строк, model_events.csv: {len(ev_rows)} строк")


if __name__ == "__main__":
    main()
