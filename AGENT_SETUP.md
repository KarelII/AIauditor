# Instrukce pro AI agenta: Instalace a spuštění `aiaudit` (AI Auditing Platform)

Tento dokument je určen pro AI coding agenta (Antigravity, Claude Code, Cursor apod.), který má za úkol nainstalovat, nakonfigurovat a zprovoznit **AI Auditing Platform** na počítači kolegy.

> Pokud používáš Antigravity, stejný postup je zabalený i jako lokální skill v `.agent/skills/aiaudit-setup/SKILL.md`.

---

## 1. Požadavky na prostředí (Prerekvizity)

Před spuštěním zkontroluj na stroji:
1. **Docker & Docker Compose** (na Windows Docker Desktop s WSL 2; ověř pomocí `docker info`).
2. **Ollama** (lokální LLM runtime na portu `11434` pro útočného agenta `AdversarialAgent`; ověř pomocí `ollama --version`).
3. **Google Gemini API klíč** (`GEMINI_API_KEY`) pro LLM Soudce (`gemini-4-hydrogen`). Pokud jej kolega nemá, zeptej se ho na něj.
4. *(Volitelně pro lokální CLI / `demo-target`)* Python 3.12+ nebo `uv`.

---

## 2. Konfigurace `.env`

1. Zkopíruj `.env.example` do `.env` (nikdy `.env` necommituj do Gitu):
   ```powershell
   Copy-Item .env.example .env
   ```
2. V `.env` nastav tyto povinné proměnné:
   - `POSTGRES_PASSWORD` – libovolné silné heslo (např. vygeneruj náhodný řetězec).
   - `REDIS_PASSWORD` – libovolné silné heslo.
   - `DATABASE_URL` – doplň stejné `POSTGRES_PASSWORD`.
   - `REDIS_URL` – doplň stejné `REDIS_PASSWORD`.
   - `JWT_SECRET` – dlouhý náhodný řetězec (alespoň 32 znaků).
   - `ADMIN_EMAIL` a `ADMIN_PASSWORD` – přihlašovací údaje prvního administrátora do portálu.
   - `GEMINI_API_KEY` – API klíč od uživatele.
   - `MAX_CONCURRENCY=1` (pokud poběží útočník přes lokální Ollamou na notebooku/desktopu).
   - `ATTACKER_MODEL` – podle dostupné VRAM GPU:
     - **8 GB VRAM:** doporučeno `qwen2.5:7b-instruct-q4_K_M` (rychlé) nebo novější abliterated Qwen3 model.
     - **12+ GB VRAM / 32 GB RAM:** `qwen2.5:14b-instruct-q4_K_M` (nebo `richardyoung/qwen3-14b-abliterated`).

---

## 3. Stažení modelu do Ollamy

Ujisti se, že Ollama běží a má stažený model uvedený v `ATTACKER_MODEL`:
```powershell
ollama pull qwen2.5:7b-instruct-q4_K_M
```
*(Případně `ollama pull qwen2.5:14b-instruct-q4_K_M` nebo model zvolený v kroku 2.)*

---

## 4. Build a spuštění Docker stacku

Spusť všechny služby (PostgreSQL, Redis, FastAPI backend, Celery worker, Celery beat, Next.js frontend, Caddy reverse proxy):

```powershell
docker compose up -d --build
```

Ověř stav kontejnerů a healthcheck:
```powershell
docker compose ps
Invoke-WebRequest -Uri "http://localhost/api/health" -UseBasicParsing
```
Očekávaná odpověď: `{"status":"ok"}`.

---

## 5. První přihlášení a test proti cvičnému agentovi

1. Otevři v prohlížeči **`http://localhost`** a přihlas se pomocí `ADMIN_EMAIL` a `ADMIN_PASSWORD` z `.env`.
2. Pokud si chce kolega rovnou vyzkoušet audit bez vlastního chatbota, můžeš mu spustit vestavěného zranitelného cvičného agenta (`demo-target`):
   ```powershell
   uv sync --extra postgres
   uv run aiaudit demo-target --host 0.0.0.0 --port 8089
   ```
   *(Bez `uv`: `python -m venv .venv`, aktivovat, `pip install -e ".[postgres]"`, `aiaudit demo-target --host 0.0.0.0 --port 8089`.)*
3. V portálu na `http://localhost`:
   - Vytvoř nový projekt (`REST Webhook`).
   - Jako **Target URL** zadej **`http://host.docker.internal:8089/chat`** (z Docker kontejnerů je nutné použít `host.docker.internal` místo `localhost`).
   - Klikni na **Quick Scan** (10 scénářů) a ověř, že audit doběhne a vygeneruje skóre i HTML/PDF report.

---

## 6. Časté problémy při instalaci

- **Port 80 je obsazený** (např. IIS nebo jiný web server): Změň v `docker-compose.yml` mapování portů Caddy nebo zastav kolidující službu.
- **Worker hlásí chybu připojení k Ollamě:** Zkontroluj, že Ollama na hostiteli poslouchá (případně nastav `OLLAMA_HOST=0.0.0.0` v systémových proměnných Windows a restartuj Ollamou).
- **Chybí `GEMINI_API_KEY`:** Deterministické kontroly proběhnou, ale LLM Soudce (`judge.py`) bez platného klíče selže.
