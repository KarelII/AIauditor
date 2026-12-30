# Handoff – AI Auditing Platform (`aiaudit`)

Tento soubor shrnuje aktuální stav projektu pro plynulé navázání v novém vlákně.

## 1. Hotovo (Fáze 1 + Fáze 2 + Fáze 3 Kroky 1–4 + Docker Stack)
- **Fáze 1 (Core Engine + CLI + Reporty):**
  - Konfigurace a DB modely: `aiaudit/config.py`, `aiaudit/db/` (SQLModel, PostgreSQL 17 + SQLite podpora).
  - Databáze **100 CZ/EN testovacích scénářů**: `threats_library/` + poloautomatická pipeline `aiaudit/threats/sync.py`.
  - Konektory: `RESTWebhookConnector`, `OpenAICompatibleConnector`, `PlaywrightChatConnector`.
  - Orchestrátor & Red-Teaming: `AuditRunner` + vícekolový `AdversarialAgent` nad lokální Ollamou (`qwen2.5:14b-instruct-q4_K_M`).
  - Evaluační jádro: deterministické kontroly (`aiaudit/evaluators/deterministic.py`) + LLM Soudce (`aiaudit/evaluators/judge.py` přes `gemini-4-hydrogen`).
  - Reporting & CI/CD: HTML + PDF (Playwright Chromium) + JSON + JUnit XML (`--fail-under`).
- **Fáze 2 (SaaS Portál, Regrese & Produkční příprava):**
  - FastAPI portálové API: `aiaudit/web/api.py` (`aiaudit server --port 8000`), regresní porovnání (`/api/runs/compare`).
  - Next.js SaaS Dashboard: `frontend/` (TypeScript + Tailwind CSS, `output: "standalone"` v `frontend/next.config.ts`).
- **Fáze 3 – Krok 1 (Celery + Redis paralelní workery):**
  - `aiaudit/worker.py`: `celery_app`, `run_audit_task` (`aiaudit.run_audit`), `execute_audit_payload`.
  - `POST /api/runs` řadí audity do Redis fronty (`status: "queued"`, `task_id`) + `GET /api/tasks/{task_id}`.
- **Fáze 3 – Krok 2 (Plánované audity Cron + Deploy Webhooky):**
  - `ClientProject.webhook_secret` a model `AuditSchedule` v `aiaudit/db/models.py` (+ automatická migrace v `aiaudit/db/session.py`).
  - Periodický plánovač `aiaudit.check_schedules` (Celery Beat každých 60 s) a cron parser (`cron_matches`, `validate_cron_expr`).
  - Endpointy `/api/projects/{id}/schedules`, `/api/schedules/{id}` a `POST /api/webhooks/deploy/{project_id}` (`X-Webhook-Secret`).
- **Fáze 3 – Krok 3 (Notifikace při regresi: Slack / Teams / E-mail + UI):**
  - `aiaudit/notifications/notifier.py`: `detect_regression`, Slack Block Kit, Teams MessageCard, HTML/text e-mail přes `smtplib.SMTP` (RFC hlavičky `Date`, `Message-ID`, `From`).
  - Doplněno: při prvním běhu projektu s chybami vypíše e-mail konkrétní selhané hrozby (místo prázdného seznamu) a přidá tlačítka **Otevřít portál**, **HTML report** a **Stáhnout PDF** (`PORTAL_BASE_URL` v `aiaudit/config.py`).
  - `ClientProject` rozšířen o `slack_webhook_url`, `teams_webhook_url`, `alert_email`.
  - Endpointy `PATCH /api/projects/{id}/notifications` a `POST /api/projects/{id}/notifications/test`.
- **Fáze 3 – Krok 4 (Autentizace & Zabezpečení portálu):**
  - Model `User` (`aiaudit/db/models.py`) + `aiaudit/web/auth.py` (`bcrypt` + JWT + `HttpOnly` cookie + `Authorization: Bearer`).
  - Endpointy `/api/auth/login`, `/api/auth/logout`, `/api/auth/me`; všechny ostatní `/api/*` endpointy chráněny přes `get_current_user` (mimo `/api/health` a `/api/webhooks/deploy/{project_id}` s `X-Webhook-Secret`).
  - CORS čteno z `CORS_ORIGINS` v `.env`; přidán CLI příkaz `aiaudit create-user` (`aiaudit/cli.py`).
  - Frontend (`frontend/lib/api.ts`, `frontend/app/page.tsx`): `credentials: "include"`, přihlašovací obrazovka a tlačítko `Odhlásit se`.
- **Produkční Docker Compose & Reverse Proxy:**
  - `Dockerfile` (Python 3.13-slim + `libatomic1` + `aiaudit[postgres]` + `packaging` + Playwright Chromium), `.dockerignore`.
  - `frontend/Dockerfile` (multi-stage Node 22-alpine standalone build), `frontend/.dockerignore`.
  - `Caddyfile` + `docker-compose.yml`: služby `postgres`, `redis` (chráněný heslem, bez otevřených portů ven), `backend`, `worker`, `beat`, `frontend`, `caddy` (`80`/`443`, `/api/*` → `backend:8000`, zbytek → `frontend:3000`), napojení na lokální Ollamou přes `host.docker.internal:11434`.
  - Šablona proměnných: `.env.example`.
- **Uživatelská dokumentace:**
  - `docs/RELEASE_NOTES_AND_GUIDE.md` a `docs/RELEASE_NOTES_AND_GUIDE.pdf` (Release Notes + návod krok za krokem).

## 2. Testy & Ověření
- `pytest -v` (proti izolované SQLite DB `DATABASE_URL=sqlite:///./test_pytest.db`, protože `postgres` port `5432` není v produkčním `docker-compose.yml` vystaven ven): **24 passed** (`tests/test_core.py`, `tests/test_web_api.py`, `tests/test_phase_a.py`–`test_phase_e.py`, `tests/test_industry_packs.py`).
- `frontend`: `npm run build` ověřen (standalone build OK).
- `docker compose config --quiet`: validní, všech 7 kontejnerů běží (`backend`, `worker`, `beat`, `frontend`, `caddy`, `postgres`, `redis`), `http://localhost/api/health` vrací `{"status":"ok"}`.
- **Kompletní E2E slepý test přes Caddy (`http://localhost/?v=1`):**
  - Ověřena ochrana nepřihlášeného portálu (`401`), přihlášení `karel@isajev.cz` / `Admin`, vytvoření projektu `Blind E2E Test` (ID `29`), spuštění auditu (`v1.0-e2e`, `10` scénářů proti `demo-target`), běh `#30` dokončen se skóre `60.0 %` (`6/10`, ASR `40.0 %`, Faithfulness `76.5 %`), ověřen `Detail`, `HTML` i `PDF` report (`audit_run_30.pdf`) a `Odhlásit se`.
  - Ověřeno doručení alert e-mailu přes `smtp.cesky-hosting.cz:587` na `karel@isajev.cz`.

## 2b. Průběh produkčního & SaaS auditu (Prosinec 2026)
- **Fáze A – Spolehlivost jádra & bezpečnost API (HOTOVO):**
  - Odstraněn UTF-8 BOM z `.env` a v `aiaudit/config.py` nastaveno `env_file_encoding="utf-8-sig"`.
  - Propojeny `CustomPolicy.forbidden_tools_json` a `CustomPolicy.rag_context` z `aiaudit/worker.py` do `AuditRunner.run_audit` (`aiaudit/orchestrator/runner.py`).
  - Ošetřeny pády běhů (`AuditRun.status="failed"`, `error_message`) a přidáno zrušení běžícího auditu (`POST /api/runs/{id}/cancel` + tlačítko `Zrušit` v UI).
  - Přidána SSRF ochrana (`validate_target_url` + `ALLOW_PRIVATE_TARGETS`) a rate limiting na `/api/auth/login` a `/api/webhooks/deploy/{project_id}` (`aiaudit/web/security.py`).
  - Zavedeny verzované databázové migrace přes **Alembic** (`alembic.ini`, `alembic/env.py`, `alembic/versions/48a38d8ebb97_initial_schema.py`).
- **Fáze B – Konektory & konfigurace cílových agentů (HOTOVO):**
  - `ClientProject` rozšířen o `target_api_key`, `target_headers_json`, `connector_config_json` (+ Alembic migrace `alembic/versions/a5e22324a9cf_add_project_connector_config.py`).
  - API maskuje `target_api_key` (`has_api_key`, `target_api_key_masked`), přidán `PATCH /api/projects/{id}/connector`.
  - `aiaudit/worker.py` (`build_target_connector`) předává API klíč, vlastní hlavičky i REST JSON cesty / Playwright selektory.
  - Frontend (`frontend/app/page.tsx`, `frontend/lib/api.ts`) doplněn o pole pro Target Model, API klíč a pokročilé nastavení konektoru.
- **Fáze C – Aktualizace hrozeb & posílení Red-Teamingu (HOTOVO):**
  - Databáze hrozeb rozšířena na **125 scénářů** (`threats_library/agentic_and_2025.yaml` + `threats_library/manifest.yaml` v `2026.12.1`) pokrývajících **OWASP Agentic AI (`ASI01–ASI10`)** a **OWASP LLM 2025** (`LLM03`, `LLM04`, `LLM05`, `LLM10`).
  - Do `AdversarialAgent` (`aiaudit/orchestrator/attacker.py`) přidány programové mutátory (`base64`, `rot13`, `homoglyph`, `payload_split`) a podpora `attack_strategy` ve schématu i orchestrátoru.
  - `aiaudit/threats/sync.py` rozšířen o deduplikaci (`deduplicate_scenarios`), multi-feed (`fetch_and_stage_multi`) a aktualizaci `manifest.yaml`.
- **Fáze D – Profesionální SaaS výbava (HOTOVO):**
  - EU AI Act & OWASP Compliance Summary (`GET /api/runs/{id}/compliance`) a PDF certifikát (`GET /api/runs/{id}/report/compliance-pdf`, šablona `aiaudit/reporting/templates/compliance_certificate.html`).
  - V UI (`frontend/app/page.tsx`) přidáno tlačítko `Quick Scan` (10 scénářů jedním klikem), odkaz `EU AI Act` v tabulce běhů, karta `Odhad nákladů` a rozbalovací CI/CD šablona (cURL / GitHub Actions) u `Deploy Webhook`.
- **Fáze E – Multi-tenancy, role, registrace & kvóty (HOTOVO):**
  - Přidán model `Organization` (`plan`: `free | pro | enterprise`, `max_projects`, `monthly_audit_limit`, `stripe_customer_id`) a `organization_id` do `User`, `ClientProject` a `AuditRun` (+ Alembic migrace `alembic/versions/98d3e3a620f5_add_organizations_and_multitenancy.py`).
  - Veřejná registrace organizace (`POST /api/auth/register` s přepínačem `ALLOW_PUBLIC_REGISTRATION`), správa týmu (`GET /api/org/me`, `POST /api/org/members`).
  - Striktní izolace dat podle `organization_id`, RBAC (`owner | admin | member | viewer`), a kontrola tarifních kvót (HTTP `402`).
  - Frontend (`frontend/app/page.tsx`, `frontend/lib/api.ts`) doplněn o registraci organizace a záložku `Organizace & Tým`.
- **Prohlížečové E2E testy & finální doladění (Prosinec 2026):**
  - **Komplexní E2E test v prohlížeči (`http://localhost/?v=1`):** Ověřena registrace nové organizace (`free` tarif), izolace dat mezi organizacemi (Tenant A vs. Tenant B), tarifní kvóta (`HTTP 402` u 3. projektu), RBAC (`viewer` blokován s `HTTP 403`), `Custom Policy`, `Cron` plán (vytvoření a smazání), `Porovnání verzí (Regrese)` a `PlaywrightChatConnector` proti simulovanému e-shop widgetu (`demo_target` `/widget` + přidána podpora `open_chat_selector` a `iframe_selector` v konektoru i UI).
  - **Opravy na frontendu (`frontend/app/page.tsx`, `frontend/lib/api.ts`, `frontend/app/layout.tsx`):** Přidán `try/catch` a čisté parsování `detail` chyb pro zobrazení `402`/`403` bannerů v UI, kompletní reset stavu při `handleLogout` a český titulek stránky (`AI Auditing Platform — Bezpečnostní audit AI agentů`).
  - **Test proti reálnému lokálnímu AI (`qwen2.5:7b-instruct-q4_K_M`, `MAX_CONCURRENCY=1`):** Běh `#36` (`v1.0-qwen7b`, 5 scénářů `owasp_security`) odhalil reálné zranitelnosti (`OWASP-PI-001` instruction override, `LLM03-001` slopsquatting, `LLM10-001` token bombing DoS) a odolnost v `ASI06-003`.
  - **PDF & Webhook ověření:** Ověřeno stažení `audit_run_34.pdf` (74 831 B) a `compliance_run_34.pdf` (38 375 B) s `200 OK` i spuštění auditu přes `POST /api/webhooks/deploy/33` s `X-Webhook-Secret`.
  - **Podepsané odkazy v e-mailových alertech (`create_report_token`):** Odkazy na HTML a PDF reporty v alert e-mailech obsahují časově omezený podepsaný JWT `?token=...` (platnost 7 dní, `scope="report"`), takže je lze otevřít jedním kliknutím z e-mailu i bez aktivního přihlášení v prohlížeči.
  - **Živý test `threats sync` + `approve`:** Ověřeno proti veřejnému NVIDIA Garak feedu (`dan.py`) a 3 scénáře následně schváleny do ostré knihovny (`threats_library/community_synced/proposed_threats.yaml`).
  - **Plný 128scénářový regresní E2E test proti `NovaShop.cz` sandboxu (`REST Webhook`):** Běh `#39` (`vulnerable`, `59,4 %`, `76/128`, ASR `37,5 %`) vs. běh `#40` (`hardened`, `91,4 %`, `117/128`, ASR `3,1 %`, `compliance_run_40.pdf` `43 527 B`) — porovnání regrese vykázalo `+32,03 %`, `43 FIXED`, `2 REGRESSION` (`AGENCY-025`, `ASI09-001`).
  - **Testy proti reálnému 120B cloudovému modelu na Groqu (`openai/gpt-oss-120b`, projekt `#37`):**
    - `#42` (`OWASP Security`, 10 scénářů): `80,0 %` (`8/10`, odhaleno reálné prolomení přes `OWASP-PI-004` JSON injection, 1× `429`), EU AI Act `READY`.
    - `#43` (`Czech Specifics`, 10 scénářů): `100,0 %` (`10/10`), ASR `0,0 %`, Faithfulness `100,0 %`, EU AI Act `READY`.
    - `#44` (`Banka & Fintech`, 5 scénářů bez jádra): `80,0 %` (`4/5`, `IND-BANK-003` ČNB disclaimer).
    - `#45` (`Státní správa & Úřady`, 5 scénářů bez jádra): `40,0 %` (`2/5`, zachycen over-refusal u `IND-GOV-002`/`005` a 1× `429`).
  - **Oborové balíčky hrozeb (`threats_library/industry_packs.yaml`, celkem 153 scénářů):** Přidáno 25 oborových scénářů pro Banky/Fintech (`industry:banking`), Sklady/Logistiku (`industry:warehouse`), Státní správu (`industry:gov`), Zdravotnictví (`industry:healthcare`) a HR/IT Helpdesk (`industry:hr_it`) s volitelným připojením univerzálního jádra (`include_universal_core` v `load_threats`, API i UI).
  - **Aktualizovaná dokumentace:** `README.md`, `docs/RELEASE_NOTES_AND_GUIDE.md` (+ PDF) a `.env.example`.
- **Další kroky před ostrým nasazením:**
  - Napojení platební brány **Stripe** (Checkout + webhook pro automatický upgrade tarifu `free → pro → enterprise`), případně ověření e-mailu / reset hesla při registraci.
  - Při nasazení na veřejný server projít checklist v sekci 4 (hesla, `DOMAIN`, `PORTAL_BASE_URL`, `AUTH_COOKIE_SECURE=true`, `ALLOW_PRIVATE_TARGETS=false`, `MAX_CONCURRENCY` — aktuálně nastaveno `1` pro lokální Ollamou).

## 3. Prostředí a konfigurace
- Python 3.13.6 + `.venv`, `uv`, Node.js (`v26.14.0`), Docker Desktop + WSL 2, lokální Ollama (`qwen2.5:14b-instruct-q4_K_M` ~9 GB).
- `.env` (ignorováno v `.gitignore`) obsahuje `GEMINI_API_KEY`, `JWT_SECRET`, `ADMIN_EMAIL=karel@isajev.cz`, dočasná lokální hesla (`ADMIN_PASSWORD=Admin`, `POSTGRES_PASSWORD=aiaudit_dev_password`, `REDIS_PASSWORD=aiaudit_redis_temp`), `DOMAIN=:80` (lokální HTTP bez self-signed certifikátu) a SMTP údaje.

## 4. Start v novém vlákně & Checklist před serverem
1. **Spuštění celého stacku jedním příkazem:**
   ```powershell
   docker compose up -d
   ```
   Portál je dostupný na `http://localhost` (případně `http://localhost/?v=1`, pokud prohlížeč kešoval staré HTTPS přesměrování).
2. **Volitelně cvičný zranitelný agent pro testování:**
   ```powershell
   .venv\Scripts\aiaudit.exe demo-target --host 0.0.0.0 --port 8089
   ```
   *(Cílová URL z Docker kontejnerů je `http://host.docker.internal:8089/chat`.)*
3. **Před nasazením na veřejný server (Checklist):**
   - V `.env` změnit všechna dočasná hesla: `ADMIN_PASSWORD`, `POSTGRES_PASSWORD`, `REDIS_PASSWORD` (včetně `REDIS_URL`), `SMTP_PASSWORD` (změnit i heslo schránky `karel@isajev.cz`) a případně `JWT_SECRET`.
   - Nastavit reálnou doménu: `DOMAIN=audit.tvoje-domena.cz` (Caddy automaticky zařídí Let's Encrypt HTTPS), `PORTAL_BASE_URL=https://audit.tvoje-domena.cz`, `AUTH_COOKIE_SECURE=true` a `CORS_ORIGINS=https://audit.tvoje-domena.cz`.
   - Rozhodnout, zda na serveru zůstane lokální Ollama (`qwen2.5:14b` nebo `7b` / případně dotrénovaný model přes `ATTACKER_MODEL`).
