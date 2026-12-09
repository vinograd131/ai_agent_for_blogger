"""Генератор workflow n8n: workflows/WF0_Агент_отчёта_блогера.json и workflows/WF8_Обработчик_ошибок.json.

Запуск: python scripts/build_workflow.py
"""

from __future__ import annotations

import json
import random
import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import wf_js as J  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "workflows"

# ---------------- демо-данные ----------------

PLATFORMS = [("Instagram", "Reels"), ("TikTok", "Видео"), ("VK", "Клип"), ("Telegram", "Пост")]
PROFILE_MEDIANS = {"Instagram": 21000, "TikTok": 29000, "VK": 8200, "Telegram": 6100}
RUBRICS = [
    # id, name, short, quota, mult, saves(min,max)%, retention(min,max)
    ("razbory", "Разборы составов", "Разборы", 6, 1.55, (2.5, 4.0), (35, 45)),
    ("vlogi", "Влоги", "Влоги", 6, 1.25, (0.3, 0.8), (48, 60)),
    ("zakulisie", "Закулисье", "Закулисье", 6, 0.55, (0.2, 0.5), (20, 30)),
    ("sovety", "Советы по уходу", "Советы", 6, 1.0, (2.0, 3.5), (30, 40)),
    ("collab", "Коллаборации", "Коллабы", 2, 1.25, (1.0, 2.0), (35, 45)),
]
COUNTS = {"razbory": 7, "vlogi": 6, "zakulisie": 6, "sovety": 7, "collab": 2}
TITLES = {
    "razbory": ["Разбор крема за 300 ₽ и за 3000 ₽", "Что на самом деле в «натуральном» шампуне", "Сыворотка с ниацинамидом: состав под лупой",
                "Разбор SPF из масс-маркета", "Тоник-хит: есть ли смысл", "Патчи под глаза: маркетинг или польза", "Разбор детской косметики"],
    "vlogi": ["Неделя из жизни блогера", "Влог с фотосессии", "Поездка на производство косметики", "Мой день без телефона",
              "Влог: переезд студии", "Выходные в Питере"],
    "zakulisie": ["Как мы снимаем рилс за 10 минут", "Закулисье съёмки рекламы", "Мой рабочий стол", "Неудачные дубли месяца",
                  "Как я планирую контент", "Закулисье: монтаж"],
    "sovety": ["Как подобрать SPF под тип кожи", "Ошибка в вечернем уходе, которую делают все", "Уход за кожей зимой", "3 шага утреннего ухода",
               "Как не пересушить кожу кислотами", "Уход после моря", "Бюджетный уход до 1000 ₽"],
    "collab": ["Коллаба с дерматологом: мифы об акне", "Коллаба с визажистом: макияж за 5 минут"],
}


def build_demo() -> dict:
    rnd = random.Random(7)
    pubs = []
    order = []
    for rid, *_ in RUBRICS:
        order += [rid] * COUNTS[rid]
    rnd.shuffle(order)
    counters = {rid: 0 for rid in COUNTS}
    rmap = {r[0]: r for r in RUBRICS}
    for n, rid in enumerate(order):
        _, _, _, _, mult, saves, ret = rmap[rid]
        k = counters[rid]
        counters[rid] += 1
        platform, fmt = PLATFORMS[(n + k) % 4]
        day = 1 + round(n * 29 / (len(order) - 1))
        views = int(round(PROFILE_MEDIANS[platform] * mult * rnd.uniform(0.85, 1.15), -2))
        pubs.append({
            "id": f"p{n + 1:02d}", "date": f"2026-11-{day:02d}", "platform": platform, "format": fmt, "rubric": rid,
            "title": TITLES[rid][k], "views": views, "views_api": views,
            "likes": int(views * rnd.uniform(0.03, 0.06)), "comments": int(views * rnd.uniform(0.003, 0.008)),
            "shares": int(views * rnd.uniform(0.002, 0.01)), "saves": int(views * rnd.uniform(*saves) / 100),
            "retention": None if platform == "Telegram" else rnd.randint(*ret),
        })
    # Аномалия-всплеск: совет, который репостнул крупный канал
    viral = next(p for p in pubs if p["title"] == "Ошибка в вечернем уходе, которую делают все")
    viral.update(platform="Instagram", format="Reels", date="2026-11-08", views=112400, views_api=112400,
                 likes=4100, comments=380, shares=2900, saves=3600, retention=38)
    # Ошибка переноса: влог 12 ноября в TikTok — в отчёте 8000, по API 80000
    vlog = next(p for p in pubs if p["rubric"] == "vlogi" and p["title"] == "Поездка на производство косметики")
    vlog.update(platform="TikTok", format="Видео", date="2026-11-12", views=8000, views_api=80000,
                likes=2900, comments=310, shares=700, saves=420, retention=57)
    # Влоги чуть ниже порога «Усилить» (1.3), пока в отчёте ошибка переноса; после исправления — выше
    for p in pubs:
        if p["rubric"] == "vlogi" and p["date"] == "2026-11-04":
            p["views"] = p["views_api"] = 27100
        if p["rubric"] == "vlogi" and p["date"] == "2026-11-21":
            p["views"] = p["views_api"] = 11200
    pubs.sort(key=lambda p: (p["date"], p["id"]))
    return {
        "data": {
            "month": "2026-11", "monthLabel": "ноябрь 2026", "reportDate": "2026-12-04",
            "profileMedians": PROFILE_MEDIANS,
            "prevMonth": {"razbory": 1.38, "vlogi": 1.02, "zakulisie": 0.62, "sovety": 1.04},
            "rubrics": [{"id": r[0], "name": r[1], "short": r[2], "quota": r[3], "isNew": r[0] == "collab"} for r in RUBRICS],
            "pubs": pubs,
        },
        "knowledge": [
            {"month": "2026-10", "name": "Разборы составов", "note": "индекс 1.38, статус «Усилить», согласовано — лучше всего заходят сравнения дешёвого и дорогого"},
            {"month": "2026-10", "name": "Влоги", "note": "индекс 1.02, статус «Оставить», согласовано — досматривают, но почти не сохраняют"},
            {"month": "2026-10", "name": "Закулисье", "note": "индекс 0.62, статус «Сменить подачу», блогер оставил рубрику — договорились попробовать короткие форматы"},
            {"month": "2026-10", "name": "Советы по уходу", "note": "индекс 1.04, статус «Оставить», согласовано"},
        ],
    }


# ---------------- сборка нод ----------------

nodes: list[dict] = []
connections: dict = {}


def node(name, ntype, version, pos, params, **extra):
    n = {"parameters": params, "id": str(uuid.uuid4()), "name": name, "type": ntype, "typeVersion": version, "position": list(pos)}
    n.update(extra)
    nodes.append(n)
    return name


def connect(src, dst, out=0, kind="main", inp=0):
    lst = connections.setdefault(src, {}).setdefault(kind, [])
    while len(lst) <= out:
        lst.append([])
    lst[out].append({"node": dst, "type": kind, "index": inp})


RETRY = {"retryOnFail": True, "maxTries": 3, "waitBetweenTries": 3000}


def code(name, pos, js):
    return node(name, "n8n-nodes-base.code", 2, pos, {"jsCode": js.strip() + "\n"})


def tg_send(name, pos, chat="={{ $json.chatId }}", text="={{ $json.text }}", keyboard=None):
    params = {"chatId": chat, "text": text, "additionalFields": {"appendAttribution": False}}
    if keyboard:
        params["replyMarkup"] = "inlineKeyboard"
        params["inlineKeyboard"] = {"rows": [{"row": {"buttons": [
            {"text": t, "additionalFields": {"callback_data": d}} for t, d in row]}} for row in keyboard]}
    return node(name, "n8n-nodes-base.telegram", 1.2, pos, params, **RETRY, webhookId=str(uuid.uuid4()))


# LLM через Polza.ai (OpenAI-совместимый API, credential типа OpenAI с Base URL https://polza.ai/api/v1)
MODEL_STRONG = "anthropic/claude-sonnet-5.5"  # анализ (C10)
MODEL_FAST = "anthropic/claude-haiku-5.5"     # доработка, классификация, ответы (D6, E5, E7)


def llm_model(name, pos, temperature=0.2, model=MODEL_FAST):
    return node(name, "@n8n/n8n-nodes-langchain.lmChatOpenAi", 1.2, pos, {
        "model": {"__rl": True, "value": model, "mode": "list", "cachedResultName": model},
        "options": {"temperature": temperature},
    })


def parser(name, pos, schema):
    return node(name, "@n8n/n8n-nodes-langchain.outputParserStructured", 1.2, pos,
                {"schemaType": "manual", "inputSchema": json.dumps(schema, ensure_ascii=False, indent=2)})


def chain(name, pos, with_parser):
    return node(name, "@n8n/n8n-nodes-langchain.chainLlm", 1.4, pos,
                {"promptType": "define", "text": "={{ $json.prompt }}", "hasOutputParser": with_parser},
                **RETRY, onError="continueErrorOutput")


def cond(left, right):
    return {"conditions": {"options": {"caseSensitive": True, "leftValue": "", "typeValidation": "loose"},
                           "conditions": [{"id": str(uuid.uuid4()), "leftValue": left, "rightValue": right,
                                           "operator": {"type": "string", "operation": "equals"}}],
                           "combinator": "and"}, "options": {}}


def sticky(name, pos, content, w, h, color=7):
    return node(name, "n8n-nodes-base.stickyNote", 1, pos, {"content": content, "width": w, "height": h, "color": color})


DRAFT_SCHEMA = {
    "type": "object",
    "properties": {
        "conclusions": {"type": "array", "description": "по одному выводу на каждую рубрику", "items": {"type": "object", "properties": {
            "rubric": {"type": "string", "description": "короткое название рубрики"}, "text": {"type": "string"}}, "required": ["rubric", "text"]}},
        "hypotheses": {"type": "array", "items": {"type": "object", "properties": {
            "text": {"type": "string", "description": "гипотеза «идея или подача»"},
            "confidence": {"type": "string", "enum": ["высокая", "средняя", "низкая"]}}, "required": ["text", "confidence"]}},
        "anomalies": {"type": "array", "items": {"type": "object", "properties": {
            "publication": {"type": "string"}, "explanation": {"type": "string"}}, "required": ["publication", "explanation"]}},
        "blogger_summary": {"type": "string", "description": "сводка для блогера до 600 символов"},
        "checks": {"type": "array", "items": {"type": "object", "properties": {
            "item": {"type": "string"}, "status": {"type": "string", "enum": ["ok", "warn"]}, "note": {"type": "string"}},
            "required": ["item", "status", "note"]}},
    },
    "required": ["conclusions", "hypotheses", "anomalies", "blogger_summary", "checks"],
}

INTENT_SCHEMA = {
    "type": "object",
    "properties": {
        "intent": {"type": "string", "enum": ["согласие", "несогласие", "ошибка_в_данных", "вопрос", "непонятно", "офтоп"]},
        "rubric_index": {"type": "integer", "description": "номер рубрики из списка, начиная с 0; не заполняй, если рубрика не названа"},
        "publication_date": {"type": "string", "description": "дата публикации YYYY-MM-DD, если упомянута (месяц отчёта 2026-11)"},
        "platform": {"type": "string", "description": "Instagram, TikTok, VK или Telegram, если упомянута"},
        "claimed_value": {"type": "number", "description": "число, которое блогер считает верным (80к = 80000)"},
        "reason": {"type": "string", "description": "кратко, почему выбран intent"},
    },
    "required": ["intent", "reason"],
}


def classifier_prompt(demo):
    nl = chr(10)
    rub = nl.join(f"{i}. {r['name']} ({r['short']})" for i, r in enumerate(demo["data"]["rubrics"]))
    return ("=Классифицируй реплику блогера в диалоге согласования ежемесячного отчёта по статистике." + nl +
            "intent: согласие — согласен со всеми выводами или с конкретной рубрикой; несогласие — не согласен со статусом рубрики (хочет оставить, убрать, не ставить на паузу); "
            "ошибка_в_данных — говорит, что цифра в отчёте неверная; вопрос — спрашивает про цифры, причины, рекомендации; "
            "непонятно — намерение нельзя понять; офтоп — не про отчёт." + nl +
            "Рубрики (rubric_index):" + nl + rub + nl + nl + "Реплика блогера: {{ $json.text }}")


def build_wf0(demo: dict) -> dict:
    analyst = json.dumps(J.ANALYST_RULES, ensure_ascii=False)
    demo_js = json.dumps(demo, ensure_ascii=False)

    sticky("Описание агента", (-560, -700), (
        "## 🤖 ИИ-агент «Ежемесячный отчёт по статистике блогера»\n"
        "Реализация TO-BE из ДЗ 1 (граф навыков A1–F5). Имена нод начинаются с ID навыка.\n\n"
        "**Роли:** PR-менеджер и блогер общаются с одним Telegram-ботом (`/role pr`, `/role blogger`, `/role demo`).\n\n"
        "**Сценарий:** `/report` → расчёт отчёта кодом (B) → ИИ-аналитик (C) → контролёр цифр (QA) → проверка PR с кнопками и доработкой ≤ 2 кругов (D) → "
        "сводка блогеру с кнопками по рубрикам, ответы на вопросы, перепроверка данных, эскалации, напоминания (E) → фиксация квот, база знаний, метрики (F).\n\n"
        "**Надёжность:** Retry On Fail на ИИ и Telegram, ветки ошибок ИИ → ERR0, контролёр цифр, structured output.\n"
        "**Память:** состояние цикла и база знаний прошлых выводов — в static data workflow.\n"
        "**Ограничение демо:** этап 1 (сбор по API площадок) заменён демо-набором за ноябрь 2026 в ноде B."), 520, 560, 4)

    sticky("Маршрутизация", (-80, -320), "### R — приём сообщений\nОдин Telegram Trigger (у бота один вебхук). R1 определяет роль, этап цикла и маршрут, R2 разводит по веткам.", 700, 260, 7)
    sticky("Этапы 2–4", (640, -320), "### Этапы 2–4 TO-BE: расчёт → ИИ-аналитик → контролёр → проверка PR\nЦифры считает код (B), LLM только объясняет. QA1 сверяет каждую цифру в выводах с отчётом.", 1300, 1220, 5)
    sticky("Этап 5", (640, 960), "### Этап 5 TO-BE: согласование с блогером\nКнопки по рубрикам (E8), классификация свободных реплик (E5), ответы только по данным (E6–E7 + QA2), перепроверка данных (E9–E10), эскалация спорных рубрик (E11), фиксация (E15–F5).", 1520, 700, 6)
    sticky("Таймеры", (-80, 1500), "### E2–E4 таймеры\nНапоминание блогеру и эскалация PR. Демо: 2 + 2 мин (рабочий режим: 48 ч и 24 ч).\nОтдельного расписания нет: сроки проверяются при каждом сообщении боту (например, /status) — так не тратится лимит запусков.", 520, 300, 3)

    trig = node("Telegram Trigger", "n8n-nodes-base.telegramTrigger", 1.1, (-40, 0),
                {"updates": ["message", "callback_query"], "additionalFields": {}}, webhookId=str(uuid.uuid4()))
    r1 = code("R1 Разбор сообщения и роль", (180, 0), J.R1)
    connect(trig, r1)

    r0if = node("R0 Это нажатие кнопки?", "n8n-nodes-base.if", 2, (400, -200), cond("={{ $json.kind }}", "callback"))
    r0 = node("R0 Ответ на нажатие кнопки", "n8n-nodes-base.telegram", 1.2, (620, -220),
              {"resource": "callback", "operation": "answerQuery", "queryId": "={{ $json.callbackId }}", "additionalFields": {}},
              **RETRY, onError="continueRegularOutput", webhookId=str(uuid.uuid4()))
    connect(r1, r0if)
    connect(r0if, r0, 0)

    routes = ["service", "report", "pr_button", "pr_comment", "rubric_button", "blogger_text"]
    r2 = node("R2 Маршрут", "n8n-nodes-base.switch", 3, (400, 60), {
        "rules": {"values": [{
            "conditions": {"options": {"caseSensitive": True, "leftValue": "", "typeValidation": "loose"},
                           "conditions": [{"id": str(uuid.uuid4()), "leftValue": "={{ $json.branch }}", "rightValue": r,
                                           "operator": {"type": "string", "operation": "equals"}}], "combinator": "and"},
            "renameOutput": True, "outputKey": r} for r in routes]},
        "options": {}})
    connect(r1, r2)

    r4 = tg_send("R4 Отправка сообщений", (2400, 300))

    # service
    r3 = code("R3 Команды и служебные ответы", (660, -60), J.R3)
    connect(r2, r3, 0)
    connect(r3, r4)

    # report → analyst → QA → PR
    b = code("B1–B13 Расчёт отчёта (код)", (700, 120), J.B.replace("__DEMO__", demo_js).replace("__ANALYST__", analyst))
    c = chain("C6–C12 ИИ-аналитик", (940, 120), True)
    llm_model("C10 Модель аналитика", (900, 320), model=MODEL_STRONG)
    parser("C11 Схема выводов", (1060, 320), DRAFT_SCHEMA)
    connect("C10 Модель аналитика", c, kind="ai_languageModel")
    connect("C11 Схема выводов", c, kind="ai_outputParser")
    err0 = code("ERR0 Сбой ИИ-шага", (1240, -160), J.ERR0)
    qa1 = code("QA1 Контролёр цифр и пакет для PR", (1300, 120), J.QA1)
    # Пакет длиннее лимита Telegram (4096 символов): первые части без кнопок, последняя — с кнопками
    d1a = tg_send("D1 Пакет: первые части", (1520, 120))
    d1b = code("D1 Последняя часть пакета", (1740, 120), J.D1LAST)
    d1 = tg_send("D1 Пакет на проверку PR", (1960, 120), keyboard=[[("✅ Утвердить", "pr:approve"), ("✏️ На доработку", "pr:revise")]])
    connect(r2, b, 1)
    connect(b, c)
    connect(c, qa1, 0)
    connect(c, err0, 1)
    connect(err0, r4)
    connect(qa1, d1a)
    connect(d1a, d1b)
    connect(d1b, d1)

    # PR buttons
    d4 = code("D4 Решение PR", (700, 460), J.D4)
    d4if = node("D4 Утвердил?", "n8n-nodes-base.if", 2, (920, 460), cond("={{ $json.action }}", "approve"))
    kb = [[("={{ '✅ ' + $json.b[%d] }}" % i, f"rub:{i}:ok"), ("✋ Обсудить", f"rub:{i}:no")] for i in range(5)]
    e1 = tg_send("E1 Сводка блогеру с кнопками", (1160, 440), keyboard=kb)
    connect(r2, d4, 2)
    connect(d4, d4if)
    connect(d4if, e1, 0)
    connect(d4if, r4, 1)

    # PR comment → revision → QA1
    d5 = code("D5 Подготовка правки", (700, 700), J.D5.replace("__ANALYST__", analyst))
    d6 = chain("D6 Доработка выводов", (940, 700), True)
    llm_model("D6 Модель доработки", (900, 880))
    parser("D6 Схема выводов", (1060, 880), DRAFT_SCHEMA)
    connect("D6 Модель доработки", d6, kind="ai_languageModel")
    connect("D6 Схема выводов", d6, kind="ai_outputParser")
    connect(r2, d5, 3)
    connect(d5, d6)
    connect(d6, qa1, 0)
    connect(d6, err0, 1)

    # rubric buttons
    e8 = code("E8 Фиксация решения по рубрике", (700, 1040), J.E8)
    e15 = code("E15–F5 Проверка согласования и фиксация", (1960, 1040), J.E15)
    connect(r2, e8, 4)
    connect(e8, e15)
    connect(e15, r4)

    # blogger text
    e5 = node("E5 Классификация реплики", "@n8n/n8n-nodes-langchain.chainLlm", 1.4, (700, 1260),
              {"promptType": "define", "text": classifier_prompt(demo), "hasOutputParser": True}, **RETRY, onError="continueErrorOutput")
    llm_model("E5 Модель классификатора", (660, 1460), 0)
    parser("E5 Схема реплики", (820, 1460), INTENT_SCHEMA)
    connect("E5 Модель классификатора", e5, kind="ai_languageModel")
    connect("E5 Схема реплики", e5, kind="ai_outputParser")
    e5h = code("E5–E11 Обработка реплики", (980, 1260), J.E5H)
    e7if = node("E7 Нужен ответ по данным?", "n8n-nodes-base.if", 2, (1200, 1260), cond("={{ $json.next }}", "answer"))
    e6 = code("E6 Поиск данных в отчёте", (1420, 1280), J.E6)
    e7 = chain("E7 Ответ по данным", (1640, 1280), False)
    llm_model("E7 Модель ответов", (1600, 1480), 0.3)
    connect("E7 Модель ответов", e7, kind="ai_languageModel")
    qa2 = code("QA2 Контролёр ответа", (1860, 1280), J.QA2)
    connect(r2, e5, 5)
    connect(e5, e5h, 0)
    connect(e5, err0, 1)
    connect(e5h, e7if)
    connect(e7if, e6, 0)
    connect(e7if, e15, 1)
    connect(e6, e7)
    connect(e7, qa2, 0)
    connect(e7, err0, 1)
    connect(qa2, r4)

    # timers
    # Сроки проверяются только при входящем сообщении или нажатии кнопки (R1 → E2–E4), без расписания:
    # ежеминутный Schedule Trigger за сутки съедал лимит запусков пробного n8n Cloud.
    tm = code("E2–E4 Контроль сроков ответа", (180, 1600), J.TIMER)
    connect(r1, tm)
    connect(tm, r4)

    return {"name": "WF0 Агент отчёта блогера", "nodes": nodes, "connections": connections,
            "settings": {"executionOrder": "v1", "saveManualExecutions": True}, "pinData": {}, "active": False}


# Data Table `settings` (key, value) на инстансе n8n: строка key=pr_chat_id — chat_id PR-менеджера (не хранится в нодах)
# Таблица ищется по имени, поэтому файл импортируется на любой инстанс.
# Error Workflow = WF8 задаётся в настройках WF0 после импорта (id WF8 у каждого инстанса свой).


def build_wf8() -> dict:
    global nodes, connections
    nodes, connections = [], {}
    sticky("Описание", (-60, -260), "## WF8 Обработчик ошибок\nЭтап: сквозной (fallback, журнал).\nВход: падение любой ноды WF0 (Error Trigger).\nВыход: сообщение PR-менеджеру в Telegram — workflow, нода, ошибка, что делать.\nchat_id PR-менеджера берётся из Data Table `settings` (key = pr_chat_id), не хранится в нодах.", 560, 220, 3)
    t = node("Error Trigger", "n8n-nodes-base.errorTrigger", 1, (0, 0), {})
    g = node("ERR0 chat_id PR из settings", "n8n-nodes-base.dataTable", 1.1, (240, 0), {
        "resource": "row", "operation": "get",
        "dataTableId": {"__rl": True, "mode": "name", "value": "settings"},
        "matchType": "allConditions",
        "filters": {"conditions": [{"keyName": "key", "condition": "eq", "keyValue": "pr_chat_id"}]},
        "returnAll": False, "limit": 1}, **RETRY)
    c = code("ERR1 Текст ошибки", (480, 0), r"""
const e = $('Error Trigger').first().json;
const chatId = $input.first().json.value;
if (!chatId) return [];
const text = '🚨 Сбой workflow «' + (e.workflow?.name || '?') + '»\nНода: ' + (e.execution?.lastNodeExecuted || '?') + '\nОшибка: ' + String(e.execution?.error?.message || '?').slice(0, 300) +
  '\nВыполнение: ' + (e.execution?.url || e.execution?.id || '?') + '\nЧто сделать: повторите действие или /retry для пересборки отчёта.';
return [{ json: { chatId, text } }];
""")
    s = tg_send("ERR2 Сообщение PR-менеджеру", (720, 0))
    connect(t, g)
    connect(g, c)
    connect(c, s)
    return {"name": "WF8 Обработчик ошибок", "nodes": nodes, "connections": connections,
            "settings": {"executionOrder": "v1"}, "pinData": {}, "active": False}


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    demo = build_demo()
    OUT.mkdir(exist_ok=True)
    (ROOT / "evals" / "demo_data.json").write_text(json.dumps(demo, ensure_ascii=False, indent=2), encoding="utf-8")
    wf0 = build_wf0(demo)
    (OUT / "WF0_Агент_отчёта_блогера.json").write_text(json.dumps(wf0, ensure_ascii=False, indent=2), encoding="utf-8")
    wf8 = build_wf8()
    (OUT / "WF8_Обработчик_ошибок.json").write_text(json.dumps(wf8, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"WF0: {len(wf0['nodes'])} нод, WF8: {len(wf8['nodes'])} нод")


if __name__ == "__main__":
    main()
