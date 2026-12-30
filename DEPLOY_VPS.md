# Nasazení `aiaudit` na produkční VPS (Hetzner EU / Oracle Cloud Free Tier)

Tento návod popisuje čisté produkční nasazení AI Auditing Platform na čerstvý Linuxový server (Ubuntu 24.04 LTS, architektura `x86_64` i `ARM64`) s automatickým HTTPS přes Caddy a cloudovým Útočníkem (bez nutnosti GPU nebo lokální Ollamy).

---

## 1. Požadavky na server & DNS

- **Doporučené parametry VPS:**
  - **Hetzner Cloud (EU – Německo/Finsko):** min. 4–8 GB RAM, 40+ GB SSD (cca 5–10 €/měsíc).
  - **Oracle Cloud Always Free (ARM64):** 2 OCPUs, 12 GB RAM, 200 GB disk.
- **Otevřené porty ve firewallu (Security Group / UFW):**
  - `22/tcp` (SSH)
  - `80/tcp` (HTTP – Let's Encrypt ověření + přesměrování na HTTPS)
  - `443/tcp` (HTTPS – Caddy reverse proxy)
  - Porty `5432` (PostgreSQL) a `6379` (Redis) **neotevírejte** – komunikují pouze uvnitř Docker sítě.
- **DNS záznam (u registrátora domény / na webhostingu):**
  - Vytvořte `A` záznam pro subdoménu (např. `audit.tvoje-domena.cz`) směrující na veřejnou IPv4 adresu VPS.

---

## 2. Instalace Dockeru na serveru

```bash
sudo apt-get update && sudo apt-get install -y git curl ca-certificates
curl -fsSL https://get.docker.com | sudo sh
sudo usermod -aG docker $USER
# Odhlaste se a znovu přihlaste (nebo spusťte: newgrp docker)
```

---

## 3. Stažení projektu a produkční `.env`

```bash
git clone https://github.com/KarelII/AIauditor.git aiaudit
cd aiaudit
cp .env.example .env
```

Vygenerujte silná hesla (např. `openssl rand -hex 24`) a upravte `.env`:

```ini
# === Databáze & Fronta ===
POSTGRES_USER=aiaudit
POSTGRES_PASSWORD=<SILNE_HESLO_DB>
POSTGRES_DB=aiaudit
REDIS_PASSWORD=<SILNE_HESLO_REDIS>

# === Doména, CORS & Zabezpečení ===
DOMAIN=audit.tvoje-domena.cz
PORTAL_BASE_URL=https://audit.tvoje-domena.cz
CORS_ORIGINS=https://audit.tvoje-domena.cz
JWT_SECRET=<MINIMALNE_32_ZNAKU_NAHODNY_RETEZEC>
AUTH_COOKIE_SECURE=true
ALLOW_PRIVATE_TARGETS=false
ALLOW_PUBLIC_REGISTRATION=true
MAX_CONCURRENCY=5

# === První administrátor ===
ADMIN_EMAIL=admin@tvoje-domena.cz
ADMIN_PASSWORD=<SILNE_HESLO_ADMIN>

# === AI Modely (Cloudový Soudce + Cloudový Útočník) ===
GEMINI_API_KEY=<TVUJ_GEMINI_API_KLIC>
JUDGE_MODEL=gemini-4-hydrogen

ATTACKER_PROVIDER=openai_compatible
ATTACKER_BASE_URL=https://api.groq.com/openai/v1
ATTACKER_API_KEY=<TVUJ_GROQ_NEBO_OPENROUTER_KLIC>
ATTACKER_MODEL=openai/gpt-oss-120b
```

> **Tip pro Útočníka:** Na Groq / OpenRouter doporučujeme otevřené modely (např. `openai/gpt-oss-120b`, `qwen/qwen3-32b`, `llama-3.3-70b-versatile`), které mají nižší míru odmítání red-teamingových promptů než komerční modely.

---

## 4. Spuštění celého stacku & ověření

```bash
docker compose up -d --build
docker compose ps
curl -s https://audit.tvoje-domena.cz/api/health
```

Očekávaná odpověď: `{"status":"ok"}`. Caddy automaticky vyřídí a obnovuje Let's Encrypt TLS certifikát.

---

## 5. První přihlášení & pozvání kolegů

1. Otevřete `https://audit.tvoje-domena.cz` a přihlaste se jako `ADMIN_EMAIL` / `ADMIN_PASSWORD`.
2. Kolegové si mohou buď sami zaregistrovat vlastní organizaci na přihlašovací obrazovce (pokud `ALLOW_PUBLIC_REGISTRATION=true`), nebo jim v záložce **Organizace & Tým** založte účet přímo ve vaší organizaci.

---

## 6. Aktualizace na novou verzi

```bash
cd ~/aiaudit
git pull origin master
docker compose up -d --build
```
