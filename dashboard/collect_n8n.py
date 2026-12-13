"""Выгрузка реальных данных агента из n8n в data/real_*.csv.

Источники:
  * журнал выполнений WF0 и WF8 — REST API n8n  GET /api/v1/executions;
  * журнал событий агента — Data Table agent_events  GET /api/v1/data-tables/{id}/rows.

Запуск (ключ создаётся в n8n: Settings → n8n API):
    $env:N8N_API_KEY = "..."      # PowerShell
    python collect_n8n.py

Обновление: скрипт можно запускать по расписанию (например, раз в сутки) или перед просмотром дашборда;
он перезаписывает real_executions.csv и real_events.csv и обновляет дату в meta.json.
Обработка ошибок: при сбое запроса прежние файлы не трогаются (запись идёт во временный файл).
"""
from __future__ import annotations

import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import requests

BASE = os.environ.get("N8N_BASE_URL", "https://lobanovakk.app.n8n.cloud")
WORKFLOWS = {"WF0": "X7wGBcyPTTM51H4c", "WF8": "l3XFSpGM3UqxnM0R"}
EVENTS_TABLE_ID = "b3dgd2P2zPEfumLD"
DATA = Path(__file__).parent / "data"
EVENT_COLUMNS = ["ts", "execution_id", "workflow", "cycle_id", "route", "step", "event", "status",
                 "error_type", "needs_human", "details"]


def get_all(session: requests.Session, path: str, params: dict) -> list[dict]:
    rows, cursor = [], None
    while True:
        p = dict(params, limit=250, **({"cursor": cursor} if cursor else {}))
        r = session.get(f"{BASE}/api/v1/{path}", params=p, timeout=30)
        r.raise_for_status()
        body = r.json()
        rows += body.get("data", [])
        cursor = body.get("nextCursor")
        if not cursor:
            return rows


def write_atomic(df: pd.DataFrame, name: str) -> None:
    tmp = DATA / (name + ".tmp")
    df.to_csv(tmp, index=False)
    tmp.replace(DATA / name)


def from_webhook(url: str, token: str) -> int:
    """Без API-ключа: журнал agent_events через вебхук WF9 (строки RUN заменяют журнал выполнений)."""
    from metrics import fetch_live
    ev = fetch_live(url, token).sort_values("ts")
    write_atomic(ev, "real_events.csv")
    meta = {"updated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "source": "n8n, вебхук WF9"}
    (DATA / "meta.json").write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
    print(f"Событий журнала: {len(ev)} (из них запусков RUN: {(ev['step'] == 'RUN').sum()}), обновлено {meta['updated_at']}")
    return 0


def main() -> int:
    url, token = os.environ.get("METRICS_WEBHOOK_URL"), os.environ.get("METRICS_TOKEN")
    if url and token:
        return from_webhook(url, token)
    key = os.environ.get("N8N_API_KEY")
    if not key:
        print("Задайте METRICS_WEBHOOK_URL и METRICS_TOKEN (вебхук WF9) или N8N_API_KEY (REST API n8n, платный тариф).")
        return 1
    s = requests.Session()
    s.headers["X-N8N-API-KEY"] = key

    ex_rows = []
    for name, wid in WORKFLOWS.items():
        for e in get_all(s, "executions", {"workflowId": wid}):
            ex_rows.append(dict(execution_id=str(e["id"]), workflow=name, status=e.get("status"), mode=e.get("mode"),
                                started_at=e.get("startedAt"), stopped_at=e.get("stoppedAt"), source="real"))
    ex = pd.DataFrame(ex_rows).sort_values("started_at")

    ev = pd.DataFrame(get_all(s, f"data-tables/{EVENTS_TABLE_ID}/rows", {}))
    ev = ev.reindex(columns=EVENT_COLUMNS).assign(source="real").sort_values("ts")

    write_atomic(ex, "real_executions.csv")
    write_atomic(ev, "real_events.csv")
    meta = {"updated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "source": f"n8n REST API {BASE}"}
    (DATA / "meta.json").write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
    print(f"Выполнений: {len(ex)}, событий: {len(ev)}, обновлено {meta['updated_at']}")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
