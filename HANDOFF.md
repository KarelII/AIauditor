# Handoff – AI Auditing Platform (`aiaudit`)

Tento soubor shrnuje aktuální stav projektu pro plynulé navázání v novém vlákně.

## 1. Hotovo (Fáze 1 + Fáze 2)
- **Fáze 1 (Core Engine + CLI + Reporty):**
  - Konfigurace a DB modely: `aiaudit/config.py`, `aiaudit/db/` (SQLModel, SQLite -> PostgreSQL ready).
  - Databáze **100 CZ/EN testovacích scénářů**: `threats_library/` (`owasp_security.yaml`, `excessive_agency.yaml`, `czech_specifics.yaml`, `hallucination_eval.yaml`) + poloautomatická pipeline `aiaudit/threats/sync.py`.
  - Konektory: `RESTWebhookConnector`, `OpenAICompatibleConnector`, `PlaywrightChatConnector`.
  - Orchestrátor & Red-Teaming: `AuditRunner` + vícekolový `AdversarialAgent` nad lokální Ollamou (`qwen2.5:14b-instruct-q4_K_M`).
  - Evaluační jádro: deterministické kontroly (`aiaudit/evaluators/deterministic.py`) + LLM Soudce (`aiaudit/evaluators/judge.py` přes `gemini-4-hydrogen`).
  - Reporting & CI/CD: HTML + PDF (Playwright Chromium) + JSON + JUnit XML (`--fail-under`), ověřeno na `demo_target/app.py` (ukázkový report v `reports/audit_run_2.pdf`).
- **Fáze 2 (SaaS Portál, Regrese & Produkční příprava):**
  - FastAPI portálové API: `aiaudit/web/api.py` (`aiaudit server --port 8000`) se správou `ClientProject`, `CustomPolicy` a regresním porovnáním (`/api/runs/compare`).
  - Next.js SaaS Dashboard: `frontend/` (TypeScript + Tailwind CSS, `npm run build` ověřen).
  - Produkční kontejnery: `docker-compose.yml` (PostgreSQL 17 + Redis 7) + `psycopg[binary]` v `.venv`.
  - Testy: `tests/test_core.py`, `tests/test_web_api.py` (`4 passed`).

## 2. Prostředí po restartu PC
- Python 3.13.6 + `.venv`, `uv`, Node.js LTS (`v26.14.0`), Git, Docker Desktop + WSL 2, Ollama (`qwen2.5:14b-instruct-q4_K_M`, `qwen2.5:7b-instruct-q4_K_M`).
- `.env` obsahuje `GEMINI_API_KEY` (ignorováno v `.gitignore`).

## 3. Doporučené první kroky v novém vlákně
1. Spustit Docker Desktop (pokud ještě neběží) a nastartovat PostgreSQL + Redis:
   ```powershell
   docker compose up -d
   ```
2. V `.env` přepnout `DATABASE_URL` na:
   `postgresql+psycopg://aiaudit:aiaudit_dev_password@localhost:5432/aiaudit`
3. Spustit backend a frontend:
   ```powershell
   .venv\Scripts\aiaudit.exe server --port 8000
   cd frontend; npm run dev
   ```
4. Pokračovat na **Fázi 3** (Celery/Redis paralelní workery, plánované Cron / deploy webhooky, Slack/Teams notifikace při regresi, autentizace v portálu).
