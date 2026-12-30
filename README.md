# AI Auditing Platform (`aiaudit`)

Nezávislá automatizovaná SaaS platforma pro bezpečnostní audit (Red-Teaming), detekci halucinací, regresní testování (Evals) a EU AI Act compliance firemních AI agentů a chatbotů.

## Hlavní funkce

- **125 CZ/EN testovacích scénářů (`threats_library/`):** OWASP LLM Top 10 2025 (`LLM01–LLM10`), OWASP Top 10 for Agentic Applications (`ASI01–ASI10`), Excessive Agency, česká specifika (RČ, IBAN, ČOI/ÚOOÚ) a detekce halucinací (Faithfulness).
- **Vícekolový Red-Teaming (`AdversarialAgent`):** Lokální útočný model nad Ollamou s programovými mutátory (`base64`, `rot13`, `homoglyph`, `payload_split`).
- **Dvojí evaluace:** Deterministické kontroly (PII, tajné klíče, zakázané nástroje, latence, cena) + nezávislý LLM Soudce (Google Gemini).
- **Univerzální konektory:** `REST Webhook`, `OpenAI-compatible` i `Playwright Web Widget` (včetně `open_chat_selector` a `iframe_selector`) s maskovaným ukládáním API klíčů a vlastních HTTP hlaviček.
- **EU AI Act & Reporty:** Exporty do HTML, PDF, JSON, JUnit XML a **EU AI Act Compliance Certificate PDF** (články 10, 14, 15).
- **SaaS Portál & Automatizace:** Multi-tenancy (`Organization`), RBAC (`owner | admin | member | viewer`), tarifní kvóty, Celery/Redis fronta, Cron plánovač, CI/CD Deploy Webhooky a alerty (Slack / Teams / E-mail).

## Rychlý start (Docker Compose)

1. Zkopírujte `.env.example` na `.env` a vyplňte `GEMINI_API_KEY` a hesla.
2. Spusťte celý stack:
   ```powershell
   docker compose up -d
   ```
3. Otevřete portál na **`http://localhost`** (přihlášení výchozím adminem z `.env`, nebo registrace nové organizace přímo na přihlašovací obrazovce).

## Lokální CLI & Vývoj

```powershell
.venv\Scripts\activate
aiaudit --help
aiaudit threats list
aiaudit demo-target --host 0.0.0.0 --port 8089
aiaudit create-user --email user@firma.cz --password Heslo --role admin
alembic upgrade head
```

## Kompletní dokumentace

- **Release Notes & Uživatelský návod:** [docs/RELEASE_NOTES_AND_GUIDE.md](docs/RELEASE_NOTES_AND_GUIDE.md) (a PDF verze [docs/RELEASE_NOTES_AND_GUIDE.pdf](docs/RELEASE_NOTES_AND_GUIDE.pdf))
- **Technický handoff & checklist před produkcí:** [HANDOFF.md](HANDOFF.md)
