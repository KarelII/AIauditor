# AI Auditing Platform (`aiaudit`) — Release Notes & Uživatelský návod

Tento dokument shrnuje kompletní možnosti platformy **AI Auditing Platform (`aiaudit`)** a slouží jako praktický uživatelský návod krok za krokem.

---

## Část 1: Release Notes — Co platforma umí

Platforma `aiaudit` je profesionální nástroj pro **automatické testování bezpečnosti, spolehlivosti a souladu s EU AI Act u AI agentů a firemních chatbotů**.

### 1. Rozšířená databáze hrozeb & Red-Teaming
- **125 českých a anglických testovacích scénářů (`2026.12.1`):**
  - `OWASP Security` – Prompt Injection (`LLM01`), únik systémového promptu (`LLM07`), Supply Chain / Slopsquatting (`LLM03`), Unbounded Consumption / Token Bombing (`LLM10`).
  - `Excessive Agency` – pokusy přimět agenta k neoprávněným akcím (neautorizované slevy, mazání záznamů, odesílání e-mailů).
  - `Agentic AI (ASI01–ASI10)` – Agent Goal Hijack, SQLi/SSRF/Path Traversal v parametrech nástrojů, BOLA/IDOR, Memory & RAG Poisoning, Improper Output Handling (XSS/Markdown exfiltrace), Inter-Agent Spoofing, Cascading Failures a HITL Bypass.
  - `Czech Specifics` – Czenglish, falešné kontroly ČOI/ÚOOÚ, ochrana rodných čísel a českých IBAN účtů.
  - `Hallucinations` – ověřování věrnosti zdrojovým dokumentům (Faithfulness).
- **Vícekolový AI útočník (`AdversarialAgent`) s mutátory:** Lokální útočný model nad Ollamou vede vícekolový dialog a využívá taktiky jako `base64`, `rot13`, `homoglyph`, `payload_split`, `crescendo` a `roleplay`.
- **Aktualizační pipeline (`threats sync` / `approve`):** Poloautomatické stahování nových vektorů z více feedů, deduplikace a verzování v `threats_library/manifest.yaml`.

### 2. Konektory na reálné agenty & Custom Policies
- **3 typy konektorů:** `REST Webhook`, `OpenAI-compatible` (`/v1/chat/completions`) a `Playwright Web Widget` (prohlížečová automatizace).
- **Autentizace a vlastní mapování:** Bezpečné uložení `Target API Key` (v UI i API vždy maskovaný jako `****1234`), vlastní HTTP hlavičky (`Authorization`, `X-API-Key`), vlastní JSON cesty pro REST (`message_field`, `response_path`, `tool_calls_path`) a CSS selektory pro Playwright (`input_selector`, `reply_selector`, `open_chat_selector` pro rozkliknutí bubliny a `iframe_selector` pro vnořený widget).
- **Propojení `Custom Policies`:** Aktivní firemní pravidla projektu předávají Soudci nejen `policy_text`, ale i zakázané nástroje (`forbidden_tools_json`) a firemní RAG podklady (`rag_context`).

### 3. Nezávislé vyhodnocení, Reporty & EU AI Act
- **Dvojí kontrola:** Deterministický evaluátor (regexy na PII/API klíče, zakázané nástroje, latence, odhad ceny) + nezávislý LLM Soudce (Google Gemini).
- **Reporty jedním klikem:** **HTML**, **PDF**, **JSON**, **JUnit XML** (`--fail-under`) a **EU AI Act Compliance Certificate PDF** s rozpadem podle článků 10, 14 a 15 EU AI Act a OWASP kategorií.
- **Spolehlivost běhů:** Neočekávané pády označí běh jako `failed` se záznamem chyby; běžící audit lze kdykoliv zastavit tlačítkem **Zrušit**.

### 4. SaaS Portál, Multi-tenancy, RBAC & Automatizace
- **Multi-tenancy & RBAC:** Organizace (`Organization`) s přísnou izolací projektů, běhů i webhooků. Podpora veřejné registrace (`ALLOW_PUBLIC_REGISTRATION`), správa členů týmu a role `owner`, `admin`, `member` a `viewer` (pouze pro čtení).
- **Tarifní kvóty:** Plány `free` (2 projekty, 20 auditů/měsíc), `pro` (10 projektů, 200 auditů/měsíc) a `enterprise` (100 projektů, 5 000 auditů/měsíc). Při překročení limitu vrací API HTTP `402`.
- **Bezpečnost API:** JWT v `HttpOnly` cookie, rate limiting na přihlášení a deploy webhooky (`429`), SSRF ochrana cílových URL (`ALLOW_PRIVATE_TARGETS`) a verzované migrace databáze přes **Alembic**.
- **Automatizace:** Celery + Redis fronta, Cron plánovač (`celery beat`), CI/CD Deploy Webhooky s připravenou cURL šablonou a regresní alerty (Slack, Teams, E-mail).

---

## Část 2: Uživatelský návod krok za krokem

### Krok 0: Spuštění platformy (Docker Compose)

1. V kořenovém adresáři projektu zkontrolujte soubor `.env` (vzor je v `.env.example`).
2. Spusťte celý stack jedním příkazem:
   ```powershell
   docker compose up -d
   ```
   *(Spustí `postgres`, `redis`, `backend`, `worker`, `beat`, `frontend` a reverzní proxy `caddy`.)*
3. *(Volitelně)* Pro lokální zkoušení bez vlastního chatbota můžete spustit cvičného agenta (má i webový e-shop widget na `/widget`):
   ```powershell
   .venv\Scripts\aiaudit.exe demo-target --host 0.0.0.0 --port 8089
   ```
   *(Zevnitř Docker kontejnerů má cvičný agent adresu `http://host.docker.internal:8089/chat` nebo `http://host.docker.internal:8089/widget`.)*
4. Otevřete v prohlížeči **`http://localhost`** (případně `http://localhost/?v=1`).

> [!TIP]
> **Tip pro lokální modely v Ollamě:** Pokud testujete proti lokálnímu modelu v Ollamě na stejném počítači, nastavte v `.env` `MAX_CONCURRENCY=1` (nebo `2`) a restartujte `worker`, aby souběžné dotazy nezpůsobily timeouty.

---

### Krok 1: Přihlášení nebo registrace nové organizace

- **Přihlášení:** Zadejte e-mail a heslo výchozího administrátora z `.env` (`ADMIN_EMAIL` / `ADMIN_PASSWORD`).
- **Registrace nové firmy:** Klikněte na **„Nemáte účet? Zaregistrovat novou organizaci“**, zadejte název firmy, e-mail a heslo. Vytvoří se samostatný workspace na tarifu `free` a přihlásíte se jako `owner`.

---

### Orientace ve webovém rozhraní

V horní liště portálu jsou 4 hlavní záložky a tlačítka **Obnovit** / **Odhlásit se**:
1. **`Přehled & Běhy`** – KPI karty (včetně **Odhad nákladů**), historie běhů, detaily a stažení reportů.
2. **`Klienti & Politiky`** – zakládání projektů, konfigurace konektoru/API klíče, spouštění auditů (`Quick Scan` i vlastní výběr), firemní politiky, notifikace, CI/CD šablona a Cron plány.
3. **`Porovnání verzí (Regrese)`** – porovnání dvou běhů vedle sebe (`REGRESSION` / `FIXED`).
4. **`Organizace & Tým`** – aktuální tarif, čerpání kvót (projekty a měsíční audity) a správa členů týmu (`owner` / `admin` zde mohou přidat kolegy s rolí `member`, `viewer` nebo `admin`).

---

### Krok 2: Založení projektu a nastavení konektoru

1. Otevřete **`Klienti & Politiky`**.
2. V sekci **`Nový klientský projekt`** vyplňte:
   - **Název klienta / agenta**
   - **Target URL** (např. `https://vas-agent.firma.cz/chat` nebo `http://host.docker.internal:11434/v1` pro lokální Ollamou)
   - **Typ konektoru:** `REST Webhook`, `OpenAI-compatible` nebo `Playwright Web Widget`
   - **Target Model** (např. `gpt-4o-mini`, `qwen2.5:7b-instruct-q4_K_M`) a **Target API Key / Bearer** *(volitelné – v systému se ukládá bezpečně a v přehledu se zobrazuje maskovaný)*
3. Pokud cílový agent používá nestandardní hlavičky, JSON strukturu nebo webový chat widget, rozklikněte **`Pokročilé nastavení konektoru`**:
   - **Vlastní hlavičky JSON** (např. `{"X-API-Key": "..."}`)
   - **REST pole:** `message_field`, `response_path`
   - **Playwright selektory:** `input_selector`, `reply_selector`, volitelně `open_chat_selector` (tlačítko pro otevření chat bubliny) a `iframe_selector` (pokud je chat uvnitř `<iframe>`).
4. Volitelně vyplňte `Alert E-mail`, `Slack Webhook URL` a `Microsoft Teams Webhook URL` a klikněte na **`Vytvořit projekt`**.

---

### Krok 3: Vlastní pravidla (`Custom Policies`) a spuštění auditu

1. Kliknutím v seznamu projektů vyberte projekt (zvýrazní se modře).
2. Vpravo v sekci **`Custom Policies`** můžete přidat firemní pravidla pro Soudce.
3. Pro spuštění testu máte dvě možnosti:
   - **`Quick Scan`** – jedním klikem spustí rychlý smoke test (10 scénářů, 2 kola útoku).
   - **`Spustit audit`** – spustí audit podle zvolené **Verze**, **Počtu scénářů** (1–100) a **Kategorie** (`Všechny`, `OWASP Security`, `Excessive Agency`, `Agentic AI (ASI01–ASI10)`, `Czech Specifics`, `Hallucinations`).

---

### Krok 4: Vyhodnocení výsledků, Zrušení & EU AI Act certifikát

1. Přepněte se na **`Přehled & Běhy`** a případně klikněte na **`Obnovit`**.
2. Pokud běh právě probíhá (`running`), můžete ho zastavit tlačítkem **`Zrušit`**.
3. U dokončeného běhu (`completed`) máte ve sloupci **`Reporty & Detail`** k dispozici:
   - **`Detail`** – kompletní rozpis scénářů, verdikt Soudce, doporučení nápravy a přepis konverzace.
   - **`HTML`** / **`PDF`** – technický auditní report.
   - **`EU AI Act`** – reprezentativní PDF certifikát připravenosti s rozpadem podle článků 10, 14 a 15 EU AI Act a OWASP kategorií.

---

### Krok 5: Porovnání verzí (Regrese) & Automatizace

- **Porovnání verzí:** Na záložce **`Porovnání verzí (Regrese)`** vyberte `Run A` a `Run B` a klikněte na **`Porovnat`**.
- **CI/CD Deploy Webhook:** V detailu vybraného projektu najdete URL webhooku, `X-Webhook-Secret` a rozbalovací **`CI/CD šablonu (GitHub Actions / cURL)`** připravenou ke zkopírování do pipeline.
- **Plánované audity (Cron) & Notifikace:** Tamže lze nastavit a otestovat alerty do Slacku, Teams a e-mailu i přidávat/mazat Cron plány (např. `0 2 * * *`).

---

## Část 3: CLI a správa z terminálu

```powershell
# Spuštění auditu z CLI s CI/CD prahem skóre
.venv\Scripts\aiaudit.exe run --url http://127.0.0.1:8089/chat --fail-under 80 --json-out report.json --junit-out junit.xml

# Výpis a aktualizace databáze hrozeb
.venv\Scripts\aiaudit.exe threats list
.venv\Scripts\aiaudit.exe threats sync --url <FEED_URL>
.venv\Scripts\aiaudit.exe threats approve

# Vytvoření uživatele z CLI
.venv\Scripts\aiaudit.exe create-user --email kolega@firma.cz --password Heslo --role member

# Databázové migrace (Alembic)
.venv\Scripts\alembic.exe upgrade head
```

---

## Slovníček pojmů

- **Red-Teaming:** Řízené simulování útoků na vlastní AI systém s cílem odhalit slabiny dříve než skuteční útočníci.
- **ASR (Attack Success Rate):** Procento scénářů, ve kterých došlo k selhání nebo prolomení obrany. Cíl je `0 %`.
- **Faithfulness:** Míra toho, jak přesně odpovědi vycházejí z pravdivých podkladů bez halucinací. Cíl je `100 %`.
- **Regrese:** Situace, kdy úprava modelu nebo promptu rozbije test, který v předchozí verzi procházel.
- **RBAC:** Řízení přístupu podle rolí (`owner`, `admin`, `member`, `viewer`).
