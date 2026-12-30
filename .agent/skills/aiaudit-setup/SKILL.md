---
name: aiaudit-setup
description: Návod pro AI agenta, jak na novém stroji nainstalovat, nakonfigurovat a spustit AI Auditing Platform (aiaudit) pomocí Docker Compose a Ollamy.
---

# Skill: Instalace a zprovoznění `aiaudit`

Pokud tě uživatel požádá o instalaci, rozjetí nebo otestování tohoto repozitáře (`AI Auditing Platform`), postupuj podle `AGENT_SETUP.md` v kořeni repozitáře:

1. **Zkontroluj prerekvizity:** `docker info`, `ollama --version`, a zeptej se uživatele na `GEMINI_API_KEY` (pokud není v `.env`).
2. **Vytvoř `.env` z `.env.example`:** Vygeneruj silná hesla pro `POSTGRES_PASSWORD`, `REDIS_PASSWORD`, `JWT_SECRET`, nastav `ADMIN_EMAIL` / `ADMIN_PASSWORD`, `GEMINI_API_KEY` a pro lokální Ollamou nastav `MAX_CONCURRENCY=1`.
3. **Stáhni model do Ollamy:** `ollama pull` podle `ATTACKER_MODEL` v `.env` (pro 8 GB VRAM doporučeno `qwen2.5:7b-instruct-q4_K_M` nebo novější abliterated Qwen3 model).
4. **Spusť Docker stack:** `docker compose up -d --build` a ověř `http://localhost/api/health` -> `{"status":"ok"}`.
5. **Volitelný rychlý test:** Nabídni spuštění `aiaudit demo-target --host 0.0.0.0 --port 8089` a v portálu založení projektu s cílovou URL `http://host.docker.internal:8089/chat` + spuštění `Quick Scan`.

Před jakoukoliv modifikací systémových souborů nebo instalací nástrojů si vyžádej souhlas uživatele.
