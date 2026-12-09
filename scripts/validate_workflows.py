"""Статическая проверка экспортов n8n в workflows/*.json по правилам проекта.

Ошибки (код возврата 1):
  - файл не JSON или в нём нет нод;
  - в файле похоже на секрет (токен бота, API-ключ, Bearer, приватный ключ);
  - Telegram Trigger вне WF0 (у бота один вебхук);
  - внешний вызов без Retry On Fail.
Предупреждения:
  - имя ноды без префикса навыка (A1…F5, R, QA, ERR, EV);
  - нет Sticky Note с описанием;
  - не задан Error Workflow (кроме самого WF8).

Запуск: python scripts/validate_workflows.py [файлы...]   (без аргументов — все workflows/*.json)
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WORKFLOWS_DIR = ROOT / "workflows"

SECRET_PATTERNS = {
    "токен Telegram-бота": re.compile(r"\b\d{8,10}:[A-Za-z0-9_-]{35}\b"),
    "API-ключ вида sk-…": re.compile(r"\bsk-[A-Za-z0-9_-]{20,}"),
    "ключ Google API": re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b"),
    "Bearer-токен": re.compile(r"Bearer\s+[A-Za-z0-9._~+/-]{20,}"),
    "приватный ключ": re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    "ключ n8n API": re.compile(r"\beyJ[A-Za-z0-9_-]{20,}\.[A-Za-z0-9_-]{20,}\.[A-Za-z0-9_-]{10,}"),
}

EXTERNAL_TYPES = {
    "n8n-nodes-base.httpRequest",
    "n8n-nodes-base.googleSheets",
    "n8n-nodes-base.telegram",
    "@n8n/n8n-nodes-langchain.agent",
    "@n8n/n8n-nodes-langchain.chainLlm",
    "@n8n/n8n-nodes-langchain.textClassifier",
    "@n8n/n8n-nodes-langchain.informationExtractor",
    "@n8n/n8n-nodes-langchain.openAi",
}

NAME_PREFIX = re.compile(r"^([A-F]\d{1,2}|R\d{0,2}|QA\d{0,2}|ERR\d{0,2}|EV\d{0,2})\b")


def is_trigger(node_type: str) -> bool:
    return node_type.lower().endswith("trigger")


def is_sticky(node_type: str) -> bool:
    return node_type == "n8n-nodes-base.stickyNote"


def check_file(path: Path) -> tuple[list[str], list[str]]:
    errors: list[str] = []
    warnings: list[str] = []
    raw = path.read_text(encoding="utf-8")

    for label, pattern in SECRET_PATTERNS.items():
        if pattern.search(raw):
            errors.append(f"похоже на секрет ({label}) — вынесите его в Credentials n8n")

    try:
        wf = json.loads(raw)
    except json.JSONDecodeError as e:
        errors.append(f"невалидный JSON: {e}")
        return errors, warnings

    nodes = wf.get("nodes")
    if not isinstance(nodes, list) or not nodes:
        errors.append("в файле нет списка nodes — это не экспорт workflow n8n")
        return errors, warnings

    wf_name = str(wf.get("name", path.stem))
    has_sticky = False

    for node in nodes:
        name = str(node.get("name", "?"))
        ntype = str(node.get("type", ""))

        if is_sticky(ntype):
            has_sticky = True
            continue

        if ntype == "n8n-nodes-base.telegramTrigger" and not wf_name.startswith("WF0"):
            errors.append(f"«{name}»: Telegram Trigger разрешён только в WF0 (у бота один вебхук)")

        if ntype in EXTERNAL_TYPES and not node.get("retryOnFail"):
            errors.append(f"«{name}»: внешний вызов ({ntype.split('.')[-1]}) без Retry On Fail")

        if not is_trigger(ntype) and not NAME_PREFIX.match(name):
            warnings.append(f"«{name}»: имя без ID навыка (например, «B7 Рейтинг публикаций»)")

    if not has_sticky:
        warnings.append("нет Sticky Note с этапом TO-BE и списком навыков")

    if not wf_name.startswith("WF8") and not (wf.get("settings") or {}).get("errorWorkflow"):
        warnings.append("не задан Error Workflow (должен быть WF8 Обработчик ошибок)")

    return errors, warnings


def main(argv: list[str]) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")

    files = [Path(a) for a in argv] if argv else sorted(WORKFLOWS_DIR.glob("*.json"))
    if not files:
        print("workflows/: пока нет ни одного workflow — проверять нечего")
        return 0

    total_errors = 0
    for f in files:
        errors, warnings = check_file(f)
        total_errors += len(errors)
        status = "ОШИБКИ" if errors else ("есть замечания" if warnings else "ok")
        print(f"{f.name}: {status}")
        for e in errors:
            print(f"  [ошибка] {e}")
        for w in warnings:
            print(f"  [замечание] {w}")

    return 1 if total_errors else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
