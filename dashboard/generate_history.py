"""Модельный пилот агента: 30.11–08.12.2026 (до начала реальной работы в n8n 09.12.2026).

Зачем: реальный агент (n8n, ДЗ 2) работает с 09.12.2026. Чтобы показать динамику метрик
за две полные недели (30.11–13.12) и повторяющиеся ошибки, первые 9 дней смоделированы по тем же
полям, что пишет агент в Data Table agent_events и n8n в журнал выполнений. Все строки помечены source=model.

Сценарий пилота (заложен в CYCLES): PR прогоняет тестовые циклы отчёта за ноябрь.
  * 30.11–01.12: первая версия — таймауты ИИ-аналитика, падает отправка длинного пакета PR (D1),
    блогер молчит → эскалация, много доработок;
  * 02.12: длинный пакет режется на части (D1 «первые части» + «последняя часть») — падения ушли;
  * 03.12: последний таймаут → включены Retry On Fail и сокращён промпт аналитика;
  * 04.12–08.12: процесс стабилен, единичный сбой лимита ИИ при ответе блогеру.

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
PILOT_START, PILOT_END = datetime(2026, 11, 30, tzinfo=timezone.utc), datetime(2026, 12, 9, tzinfo=timezone.utc)

# Тестовые циклы отчёта за ноябрь: старт, длительность цикла ч, круги доработки, спорные рубрики,
# исправления данных, расхождения контролёра, публикаций всего / с метриками, рубрик,
# сбои ИИ (тип, маршрут), падения workflow (нода, текст), молчание блогера (эскалаций E4).
CYCLES = [
    dict(start="2026-11-30T09:10:00Z", hours=50, rounds=2, disputes=2, fixes=2, qa=2, pubs=28, with_metrics=26,
         ai_errors=[("ai_timeout", "report"), ("ai_timeout", "report")],
         crashes=[("D1 Пакет на проверку PR", "Bad Request: message is too long")], silent=1),
    dict(start="2026-12-02T13:00:00Z", hours=22, rounds=1, disputes=1, fixes=1, qa=1, pubs=28, with_metrics=27,
         ai_errors=[("ai_timeout", "report"), ("ai_timeout", "pr_comment")],
         crashes=[("D1 Пакет на проверку PR", "Bad Request: message is too long")], silent=0),
    dict(start="2026-12-03T14:30:00Z", hours=20, rounds=1, disputes=0, fixes=1, qa=1, pubs=28, with_metrics=28,
         ai_errors=[("ai_timeout", "report")], crashes=[], silent=0),
    dict(start="2026-12-04T12:00:00Z", hours=6, rounds=0, disputes=1, fixes=0, qa=0, pubs=28, with_metrics=28,
         ai_errors=[], crashes=[], silent=0),
    dict(start="2026-12-07T10:00:00Z", hours=4, rounds=1, disputes=0, fixes=0, qa=0, pubs=28, with_metrics=28,
         ai_errors=[("ai_rate_limit", "blogger_text")], crashes=[], silent=0),
    dict(start="2026-12-08T11:00:00Z", hours=2, rounds=0, disputes=0, fixes=0, qa=0, pubs=28, with_metrics=28,
         ai_errors=[], crashes=[], silent=0),
]
RUBRICS = ["Разборы составов", "Влоги", "Закулисье", "Советы по уходу", "Коллаборации"]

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

    def add_exec(t: datetime, status: str = "success", kind: str = "fast") -> str:
        """kind: fast — кнопки и команды (1–4 с), ai — ИИ-шаг (15–58 с), timeout — ИИ-шаг упал после 3 попыток."""
        nonlocal exec_id
        exec_id += 1
        eid = f"m{exec_id}"
        dur = {"fast": rnd.lognormvariate(0.5, 0.6), "ai": rnd.uniform(15, 58), "timeout": rnd.uniform(70, 95)}[kind]
        ex_rows.append(dict(execution_id=eid, workflow="WF0", status=status, mode="webhook",
                            started_at=iso(t), stopped_at=iso(t + timedelta(seconds=dur)), source="model"))
        return eid

    def add_event(t, eid, cid, route, step, event, status, error_type="", needs_human=False, details=None):
        ev_rows.append(dict(ts=iso(t), execution_id=eid, workflow="WF0", cycle_id=cid, route=route, step=step,
                            event=event, status=status, error_type=error_type, needs_human=needs_human,
                            details=json.dumps(details or {}, ensure_ascii=False), source="model"))

    for c in CYCLES:
        t0 = datetime.fromisoformat(c["start"].replace("Z", "+00:00"))
        cid = f"2026-11#{int(t0.timestamp() * 1000)}"
        end = t0 + timedelta(hours=c["hours"])
        span = (end - t0).total_seconds()
        at = lambda frac: t0 + timedelta(seconds=span * frac + rnd.uniform(0, 300))  # noqa: E731

        # Сбои ИИ: при запуске отчёта — сначала падение, потом успешный повтор; остальные — по ходу цикла.
        for et, route in c["ai_errors"]:
            t = t0 - timedelta(minutes=rnd.uniform(2, 6)) if route == "report" else at(rnd.uniform(0.2, 0.8))
            eid = add_exec(t, kind="timeout" if et == "ai_timeout" else "ai")
            add_event(t + timedelta(seconds=70), eid, "", route, "ERR", AI_MESSAGES[et], "error", et, True)

        eid = add_exec(t0, kind="ai")
        add_event(t0 + timedelta(seconds=2), eid, cid, "report", "B1–B13",
                  f"данные проверены, отчёт рассчитан: {c['with_metrics']} публикаций, 2 аномалии", "cycle_start",
                  details=dict(pubs_total=c["pubs"], pubs_with_metrics=c["with_metrics"], anomalies=2))
        add_event(t0 + timedelta(seconds=40), eid, cid, "report", "QA",
                  f"контролёр: незнакомых цифр {c['qa']}, рубрик без вывода 0",
                  "warning" if c["qa"] else "ok", "qa_mismatch" if c["qa"] else "",
                  details=dict(unknown_numbers=c["qa"], rubrics_without_conclusion=0))

        for node, msg in c["crashes"]:  # отправка пакета PR упала — WF8 записал падение
            t = t0 + timedelta(seconds=45)
            eid = add_exec(t, status="error")
            add_event(t + timedelta(seconds=3), eid, "", "report", node, msg, "error", "workflow_crash", True,
                      details=dict(mode="webhook", error_name="NodeApiError"))

        for r in range(c["rounds"]):
            t = at(0.08 + 0.1 * r)
            eid = add_exec(t)
            add_event(t + timedelta(seconds=1), eid, cid, "pr_button", "D4", "PR вернул на доработку", "rework")
            t = t + timedelta(minutes=rnd.uniform(3, 20))
            eid = add_exec(t, kind="ai")
            add_event(t + timedelta(seconds=1), eid, cid, "pr_comment", "D5", "комментарий PR: уточнить вывод по рубрике", "ok")

        t = at(0.3)
        eid = add_exec(t)
        add_event(t + timedelta(seconds=1), eid, cid, "pr_button", "D4", "PR утвердил выводы, сводка отправлена блогеру", "ok")

        for _ in range(c["silent"]):
            t = at(0.5)
            eid = add_exec(t)
            add_event(t, eid, cid, "status", "E3", "напоминание блогеру", "reminder")
            t = at(0.7)
            eid = add_exec(t)
            add_event(t, eid, cid, "status", "E4", "эскалация PR: блогер молчит", "escalation", "blogger_silent", True)

        questions = rnd.randint(1, 3)
        for _ in range(questions):
            t = at(rnd.uniform(0.4, 0.9))
            eid = add_exec(t, kind="ai")
            add_event(t + timedelta(seconds=2), eid, cid, "blogger_text", "E5", "реплика блогера: question", "ok")
            add_event(t + timedelta(seconds=20), eid, cid, "blogger_text", "QA2", "ответ блогеру, незнакомых цифр 0", "ok")

        for _ in range(c["fixes"]):
            t = at(rnd.uniform(0.5, 0.9))
            eid = add_exec(t, kind="ai")
            add_event(t + timedelta(seconds=3), eid, cid, "blogger_text", "E9–E10",
                      "исправлены просмотры по замечанию блогера", "data_fix", "data_mismatch")

        for i, name in enumerate(RUBRICS):
            t = at(0.6 + 0.07 * i)
            eid = add_exec(t)
            if i < c["disputes"]:
                add_event(t + timedelta(seconds=1), eid, cid, "rubric_button", "E11", f"спорная рубрика: {name}",
                          "escalation", "disputed_rubric", True)
            else:
                add_event(t + timedelta(seconds=1), eid, cid, "rubric_button", "E8", f"согласовано: {name}", "ok")

        eid = add_exec(end)
        add_event(end + timedelta(seconds=1), eid, cid, "rubric_button", "F1–F5", "отчёт согласован и зафиксирован",
                  "cycle_done", details=dict(cycle_minutes=round(c["hours"] * 60), rework_rounds=c["rounds"],
                                             disputes=c["disputes"], data_fixes=c["fixes"], blogger_questions=questions,
                                             rubrics_total=len(RUBRICS), rubrics_agreed=len(RUBRICS) - c["disputes"]))

    # Служебные запросы (/status, /help, проверка кнопок) по дням: в будни больше, в выходные меньше.
    day = PILOT_START
    while day < PILOT_END:
        n = rnd.randint(1, 3) if day.weekday() >= 5 else rnd.randint(5, 10)
        for _ in range(n):
            add_exec(day + timedelta(hours=rnd.uniform(8, 21)))
        day += timedelta(days=1)

    OUT.mkdir(exist_ok=True)
    pd.DataFrame(ex_rows).sort_values("started_at").to_csv(OUT / "model_executions.csv", index=False)
    pd.DataFrame(ev_rows).sort_values("ts").to_csv(OUT / "model_events.csv", index=False)
    print(f"model_executions.csv: {len(ex_rows)} строк, model_events.csv: {len(ev_rows)} строк")


if __name__ == "__main__":
    main()
