# Дашборд: ежемесячный отчёт по статистике блогера и ИИ-агент в n8n

ДЗ 3 курса «Автоматизация бизнес-процессов» (ИТМО). Дашборд показывает 8 бизнес-метрик процесса и надёжность ИИ-агента (n8n + Telegram).

| Файл | Что делает |
|---|---|
| `app.py` | дашборд Streamlit |
| `metrics.py` | расчёт всех метрик; `--report` печатает таблицу по месяцам, `--check <doc.md>` сверяет её с документом |
| `collect_n8n.py` | выгрузка реальных данных из n8n (журнал выполнений + Data Table `agent_events`), нужен `N8N_API_KEY` |
| `generate_history.py` | модельная история за июнь–ноябрь 2026 (seed 42, помечена `source=model`) |
| `data/real_*.csv` | реальные данные агента; `data/model_*.csv` — модельные; `data/incident_notes.csv` — результаты разбора сбоев; `data/meta.json` — дата обновления |

## Запуск

```powershell
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\streamlit run app.py
```

Обновить реальные данные: `$env:N8N_API_KEY = "<ключ>"; .venv\Scripts\python collect_n8n.py`.
Ссылку на документ с методикой можно передать через секрет `METRICS_DOC_URL` (Streamlit Cloud → Settings → Secrets).
