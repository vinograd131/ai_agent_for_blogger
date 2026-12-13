# Дашборд: ежемесячный отчёт по статистике блогера и ИИ-агент в n8n

ДЗ 3 курса «Автоматизация бизнес-процессов» (ИТМО). Дашборд показывает 8 бизнес-метрик процесса и надёжность ИИ-агента (n8n + Telegram).

| Файл | Что делает |
|---|---|
| `app.py` | дашборд Streamlit |
| `metrics.py` | расчёт всех метрик; без аргументов печатает таблицы по неделям и дням, `--check <doc.md>` сверяет их с документом |
| `collect_n8n.py` | снимок реальных данных из n8n в `data/real_*.csv`: через вебхук WF9 (`METRICS_WEBHOOK_URL`, `METRICS_TOKEN`) или REST API (`N8N_API_KEY`, платный тариф) |
| `generate_history.py` | модельный пилот 30.11–08.12.2026 (seed 42, помечен `source=model`) |
| `data/real_*.csv` | реальные данные агента; `data/model_*.csv` — модельные; `data/incident_notes.csv` — результаты разбора сбоев; `data/meta.json` — дата обновления |

## Запуск

```powershell
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\streamlit run app.py
```

Живые данные: дашборд сам читает журнал `agent_events` из n8n через вебхук WF9 «Выгрузка метрик», если заданы секреты (Streamlit Cloud → Settings → Secrets или локально `.streamlit/secrets.toml`, файл в `.gitignore`):

```toml
METRICS_WEBHOOK_URL = "https://<инстанс>.app.n8n.cloud/webhook/blogger-metrics"
METRICS_TOKEN = "<значение metrics_token из Data Table settings>"
```

Кэш — 10 минут. Без секретов или при недоступности n8n показывается снимок `data/*.csv`.
Обновить снимок вручную: `$env:METRICS_WEBHOOK_URL = "..."; $env:METRICS_TOKEN = "..."; .venv\Scripts\python collect_n8n.py`.
Ссылку на документ с методикой можно передать через секрет `METRICS_DOC_URL` (Streamlit Cloud → Settings → Secrets).
