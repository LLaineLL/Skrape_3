# Tehniskais apraksts — banku likmju skrāpētājs

**Versija:** 2026-12-21 (izstrādes posma beigas; MCP serveris uzstādīts VM)

Šis dokuments apraksta, kā sistēma ir uzbūvēta, kur un kā tiek glabāti dati, kā lietotni palaist un izvietot, un kādi ir tās ierobežojumi. Sadaļas 1–4 ir pārskats. Sadaļas 5–6 ir detalizētas instrukcijas uzturētājam. Prasību pilns apraksts ir failā `AGENTS.md`, datu formāta noteikumi — `DATU_FORMATS.md`, terminu sinonīmi — `SINONIMI.md`.

---

## 1. Pārskats

Sistēma reizi nedēļā automātiski iegūst termiņnoguldījumu un krājkontu **EUR** procentu likmes no lietotāja norādītām Latvijas un Baltijas banku mājaslapām. Tā saglabā likmju vēsturi un izveido standartizētu Excel failu `likmes_GGGG-MM-DD.xlsx`. Tīmekļa lietotne ļauj rezultātus analizēt un ar MI asistenta palīdzību salabot skrāpēšanas skriptus, kad banka maina savas lapas uzbūvi.

Sistēmai ir divas daļas:

| Daļa | Kur darbojas | Uzdevums |
|---|---|---|
| **Linux virtuālā mašīna (VM)** | Ubuntu 24.04 LTS (izstrādē Google Cloud, ieviešanā Azure) | Pēc grafika (cron) skrāpē bankas, glabā galveno skriptu, banku saraksta un vēstures kopiju, veido Excel failu, sūta e-pastu. **VM nav MI, un tā neiegūst kodu no Git.** |
| **Shiny lietotne** | Posit Connect (izstrādē arī lokāli) | Rezultātu analītika, failu lejupielāde, banku saraksta un rezultātu tabulu pārvaldība, skriptu apskate, labošana un testēšana, MI čats. Ar VM sazinās tikai caur SSH/SFTP. |

Galvenie principi:

- **Viens kods abās vidēs.** Izstrādes un ieviešanas vide atšķiras tikai ar vides mainīgajiem (`.env` / Posit Vars), nevis ar kodu.
- **Uz VM nonāk tikai notestēts un apstiprināts kods.** Skripts tiek testēts Posit vidē atsevišķā procesā. Uz VM to nosūta tikai pēc lietotāja apstiprinājuma, un katra izmaiņa ir Git commit ar autoru.
- **Neatkarība no MI pakalpojuma.** Izstrādē tiek izmantots Claude (Anthropic API), ieviešanā Open WebUI (OpenAI saderīgs API). MI rīki ir vienkāršas Python funkcijas, lai ar tiem tiktu galā arī mazāks modelis.

### Vides

| Slānis | Izstrāde (pašreizējā) | Ieviešana (mērķa) |
|---|---|---|
| Lietotne | lokāli (`shiny run`) un Posit Connect Cloud | organizācijas Posit Connect |
| MI asistents | Claude (Anthropic API) | Open WebUI |
| Programmas kods | GitHub | GitLab |
| Banku skriptu rezerves kopija | GitHub (privāts repozitorijs) | GitLab (privāts repozitorijs) |
| Skrāpēšana pēc grafika | Google Cloud VM (Compute Engine) | Azure VM |

---

## 2. Uzbūves shēma

### 2.1. Sistēmas daļas un saziņa

```mermaid
flowchart LR
    U(["Lietotājs<br/>pārlūkā"])
    CODE[("Programmas kods<br/>GitHub → GitLab")]
    LLM["MI pakalpojums<br/>Claude / Open WebUI"]
    BACKUP[("Rezerves repozitorijs<br/>GitHub → GitLab")]
    EXT["Ārējā sistēma<br/>nākotnē"]

    subgraph POSIT["Posit Connect"]
        direction TB
        APP["Shiny lietotne<br/>app/app.py"]
        TEST["Skripta tests<br/>apakšprocesā, 120 s"]
        APP --> TEST
    end

    subgraph VM["Linux VM (Google → Azure)"]
        direction TB
        CMD["likmes-cmd<br/>(arī cron pirmdienās 06:00)"]
        RUN["runner/run_all.py"]
        SCR["scrapers/ + config/<br/>vietējais Git"]
        DB[("data/likmes.db<br/>SQLite")]
        FILES["data/vesture/<br/>output/, logs/"]
        EXP["likmes-export<br/>tikai lasīšana"]
        CMD --> RUN
        RUN --> SCR
        RUN --> DB
        RUN --> FILES
        EXP --> FILES
    end

    subgraph NET["Internets"]
        direction TB
        BANKS[("Banku mājaslapas")]
        UR[("Uzņēmumu reģistrs<br/>data.gov.lv")]
        SMTP["SMTP → e-pasts"]
    end

    U --> POSIT
    CODE -->|izvietošana| POSIT
    POSIT <-->|rīku izsaukšana| LLM
    POSIT -->|git push| BACKUP
    POSIT <-->|SSH / SFTP| VM
    POSIT -->|skripta tests| NET
    VM -->|skrāpēšana, e-pasts| NET
    EXT -->|SSH, tikai likmes-export| VM
```

Svarīgākās saites:

- **Lietotne ↔ VM.** Visa saziņa notiek caur SSH ar atslēgu (`sync/vm.py`, bibliotēka `paramiko`). Lietotne pieņem tikai serveri, kura publiskā atslēga sakrīt ar `VM_HOST_KEY`. Faili tiek lasīti un rakstīti ar SFTP. Komandas VM pusē var izpildīt tikai caur `likmes-cmd` (sk. 3.6).
- **Lietotne → MI.** Lietotne pati izsauc MI modeli (`app/llm.py`, `chatlas`) un izpilda tā pieprasītos rīkus. Lasīšanas rīki ir `app/tools.py`, bet skripta rakstīšanas un testēšanas rīki (`write_script`, `test_script`, `set_manual_rates`) ir `app/tabs/skripti_mi.py`, jo tie strādā ar atvērtā redaktora saturu. VM ar MI nesazinās.
- **Lietotne → rezerves repozitorijs.** Pēc katra veiksmīga commit VM lietotne pagaidu mapē klonē rezerves repozitoriju, ieliek tajā pašreizējo VM `scrapers/` un `config/` saturu un izpilda `git push` (`sync/backup.py`). VM rezerves repozitoriju neizmanto vispār.
- **VM → e-pasts.** Pēc skrāpēšanas VM sūta kopsavilkumu ar SMTP (`runner/notify.py`).

### 2.2. Skripta labošanas plūsma

```mermaid
sequenceDiagram
    actor L as Lietotājs
    participant A as Shiny lietotne
    participant M as MI (Claude / Open WebUI)
    participant T as Tests (apakšprocess)
    participant V as VM (likmes-cmd)
    participant R as Rezerves repozitorijs

    L->>A: „Apskatīt/labot skriptu” → „Labot” vai „Labot ar MI”
    A->>V: lock (bloķēšanas atzīme)
    A->>V: skripta nolasīšana (SFTP) + kontrolsumma
    opt Labošana ar MI
        L->>M: lūgums čatā (skripts, kļūdas teksts)
        M->>A: rīki: fetch_page, test_script, write_script
    end
    L->>A: „Testēt lietotnē”
    A->>A: sintakses un code_guard pārbaude
    A->>T: skripta teksts + viena banks.csv rinda (bez slepenajiem mainīgajiem)
    T-->>A: likmes vai kļūda
    L->>A: „Apstiprināt un nosūtīt uz VM”
    A->>V: kontrolsummas pārbaude → SFTP → commit (autors, apraksts)
    A->>V: unlock
    A->>R: git push (pilna scrapers/ + config/ kopija)
    opt Palaist VM
        L->>A: „Palaist VM”
        A->>V: run --skripts <nosaukums>
        V-->>A: katras rindas statuss
    end
```

### 2.3. Koda mapes (programmas repozitorijs)

| Mape | Saturs |
|---|---|
| `scrapers/` | `base.py` (sesija, skaitļu, datumu un termiņu parsēšana, Playwright, banku saraksta pārbaude), `models.py` (datu struktūras `Rate`, `BankEntry`, `EntryResult`), `_veidne.py` (skripta paraugs MI), sākotnējie banku skripti `<banka>_<produkts>.py` un palīgfaili `<banka>_common.py` |
| `runner/` | VM daļa: `run_all.py` (skrāpēšana), `db.py` (datubāze), `store.py` (`likmes-cmd banks/sheets/save/lock`), `locks.py`, `sheets.py`, `export.py` (Excel), `history.py`, `manual.py` (manuālās likmes), `registry.py` (Uzņēmumu reģistrs), `notify.py` (e-pasts), `git_sync.py`, `run_log.py` |
| `app/` | Shiny lietotne: `app.py`, `auth.py` (parole), `llm.py`, `tools.py` (MI rīki), `script_test.py` un `script_runner.py` (tests apakšprocesā), `code_guard.py` (skripta teksta pārbaude), `vm_*.py` (darbs ar VM failiem, Git, atzīmēm, versiju), `analytics.py`, `anomalies.py`, `excel_data.py`, `excel_grid.py` |
| `app/tabs/` | Saskarnes sadaļas: `sakums.py`, `izmainas.py`, `skripti*.py`, `lapas.py`, `rinda.py`, `manuali.py`, `parskats.py`, `analitika*.py`, `faili.py`, `iestatijumi.py`, `vm_code.py` |
| `app/www/` | JavaScript un CSS: koda redaktors (CodeMirror), Excel filtrs, likmju ielīmēšana, stili |
| `sync/` | `vm.py` (SSH/SFTP), `backup.py` (rezerves kopijas push) |
| `vm/` | `setup.sh` (VM uzstādīšana), `likmes-cmd`, `likmes-export`, `env.example`, `vm.gitignore` |
| `config/` | Sākotnējais `banks.csv` un `excel_lapas.csv` (pēc uzstādīšanas galvenā kopija ir VM) |
| `tests/` | `pytest` testi; `tests/paraugi/` — saglabāti banku lapu HTML paraugi un sagaidāmie rezultāti; `fake_vm.py` — VM imitācija lietotnes testiem |

### 2.4. VM mapes (`VM_APP_DIR`, pēc noklusējuma `/opt/likmes`)

| Ceļš | Saturs | Īpašnieks / tiesības |
|---|---|---|
| `scrapers/`, `config/` | banku skripti un konfigurācija; vietējais Git repozitorijs (`.git/` ir `VM_APP_DIR` saknē) | `likmes`, grupa `likmes-edit` (rakstīt drīkst arī `posit`) |
| `runner/` | kopīgie moduļi (nosūta poga „Atjaunināt VM kodu”) | tāpat kā augstāk |
| `data/likmes.db` | SQLite datubāze (sk. 3. sadaļu) | `likmes` |
| `data/vesture/` | `likmes_*.csv` un `statuss_*.csv` katram skrāpēšanas notikumam | `likmes` |
| `data/pedejais_kopsavilkums.json`, `data/pedeja_visu_banku_skrapesana.txt`, `data/registry_cache.json` | pēdējais kopsavilkums, pēdējās visu banku skrāpēšanas laiks, Uzņēmumu reģistra kešs (7 dienas) | `likmes` |
| `output/` | Excel faili `likmes_GGGG-MM-DD.xlsx` | `likmes` |
| `logs/` | `run_all.log`, `cron.log`, `visu_banku_skrapesana.jsonl` | `likmes` |
| `.env` | SMTP iestatījumi | `likmes`, tiesības 600 |
| `venv/` | Python virtuālā vide ar Playwright un Chromium | `likmes` |
| `mcp_server/` | MCP servera kods (tikai, ja ieslēgts ar `setup_mcp.sh`) | `root`; serviss darbojas kā `likmes-mcp` |
| `/etc/likmes-mcp.env` | MCP nosaukums un žetons | `root`, tiesības 600 |

---

## 3. Datubāze `data/likmes.db` (SQLite)

Datubāze atrodas tikai VM. Tajā ir banku saraksts ar pēdējā skrāpēšanas notikuma statusu, rezultātu tabulu (Excel lapu) saraksts un bloķēšanas atzīmes. Shēma ir definēta failos `runner/db.py` un `runner/locks.py`. Tabulas tiek izveidotas automātiski (`CREATE TABLE IF NOT EXISTS`), kad datubāze tiek atvērta pirmo reizi.

SQLite tika izvēlēts tāpēc, ka tam nav vajadzīgs atsevišķs serveris un tas ir Python standarta bibliotēkā. Galvenais iemesls bija **transakcijas**: banku saraksts un lapas tiek saglabāti kopā, un bloķēšanas atzīmi divi lietotāji nevar ieņemt vienlaikus. Ar CSV failiem to nevar nodrošināt.

### 3.1. Tabula `bankas` — banku saraksts un pēdējais statuss

Viena rinda nozīmē vienu saiti, vienu produkta veidu un vienu skriptu. Saskarnē šo rindu sauc par „produktu”.

| Kolonna | Tips | Noklusējums | Nozīme |
|---|---|---|---|
| `id` | INTEGER PRIMARY KEY | — | rindas numurs; nosaka secību sarakstā |
| `regcode` | TEXT NOT NULL | `''` | Latvijas bankai — reģistrācijas numurs; ārzemju bankai — valsts kods (piem., `LT`) |
| `url` | TEXT NOT NULL | `''` | saite uz lapu ar likmju tabulu |
| `segments` | TEXT NOT NULL | `''` | `Mājsaimniecība` vai `Uzņēmums` |
| `valsts` | TEXT NOT NULL | `''` | valsts kods (`LV`, `LT`, `EE`…), ko nosaka no `regcode` |
| `produkts` | TEXT NOT NULL | `''` | `noguldījums` vai `krājkonts` (saskarnē — „produkta veids”) |
| `skripts` | TEXT NOT NULL | `''` | skripta nosaukums bez `.py` mapē `scrapers/` |
| `lapas` | TEXT NOT NULL | `''` | rezultātu tabulas, atdalītas ar semikolu; `lapa:N` — rindas vieta tabulā; tukšs — rinda nav nevienā tabulā |
| `nosaukums` | TEXT NOT NULL | `''` | produkta nosaukums rezultātu tabulā (≤ 100 zīmes); tukšs — skripta `PAVEIDS` |
| `banka` | TEXT NOT NULL | `''` | bankas nosaukums pēdējā skrāpēšanas notikumā |
| `statuss` | TEXT NOT NULL | `'nav palaists'` | `izdevās`, `kļūda`, `Traucē robots` vai `nav palaists` |
| `likmju_skaits` | INTEGER NOT NULL | `0` | cik likmju iegūts |
| `kluda` | TEXT NOT NULL | `''` | kļūdas teksts |
| `laiks` | TEXT NOT NULL | `''` | skrāpēšanas notikuma laiks `GGGG-MM-DD HH:MM` |

- **Statusa atslēga:** `regcode`, `url`, `segments`, `produkts`, `skripts`. Ja mainās kāda no šīm vērtībām, rindas statuss kļūst „nav palaists”. Ja mainās `lapas` vai `nosaukums`, statuss saglabājas.
- **Saraksta kontrolsumma:** SHA-256 no saraksta kolonnu CSV teksta (bez statusa kolonnām). Lietotne to salīdzina pirms saglabāšanas.
- Saraksts tiek aizvietots vienā transakcijā (`BEGIN IMMEDIATE`), lai skrāpēšanas notikums tajā pašā brīdī nevarētu ierakstīt statusu, kas tiktu pārrakstīts.

### 3.2. Tabula `excel_lapas` — rezultātu tabulas

| Kolonna | Tips | Noklusējums | Nozīme |
|---|---|---|---|
| `id` | INTEGER PRIMARY KEY | — | secība = Excel faila lapu secība |
| `lapa` | TEXT NOT NULL UNIQUE COLLATE NOCASE | — | lapas nosaukums (≤ 31 zīme, bez `[ ] : * ? / \ ;`, nav `Info`); unikāls, nešķirojot lielos un mazos burtus |
| `veids` | TEXT NOT NULL | — | `krājkonts` vai `noguldījums` |
| `termini` | TEXT NOT NULL | `''` | noguldījumu lapām — termiņi mēnešos, atdalīti ar semikolu (1–600) |

Lapa `Info` šajā tabulā nav, jo tā vienmēr tiek pievienota Excel faila beigās automātiski. Pirms saglabāšanas tiek pārbaudīts, ka katra rindas lapa (`bankas.lapas`) ir šajā tabulā un ir tā paša veida kā rindas produkta veids (`check_refs`).

### 3.3. Tabula `bloki` — bloķēšanas atzīmes

| Kolonna | Tips | Nozīme |
|---|---|---|
| `objekts` | TEXT PRIMARY KEY | ko labo: `scrapers/<nosaukums>.py`, `config/banks.csv` vai `config/excel_lapas.csv` |
| `lietotajs` | TEXT NOT NULL | kas labo (lietotāja vārds) |
| `laiks` | TEXT NOT NULL | kad atzīme ieņemta vai atjaunota (`GGGG-MM-DD HH:MM:SS`) |

Atzīme tiek ieņemta vienā transakcijā. Primārā atslēga nodrošina, ka vienam objektam ir tikai viena atzīme. Ja atzīme nav atjaunota 60 minūtes, tā beidzas automātiski. `likmes-cmd save` atsaka saglabāšanu, ja objektu tur cits lietotājs.

### 3.4. Saistība ar CSV failiem Git vēsturē

Galvenā kopija ir datubāzē. Pēc katras izmaiņas VM pārraksta divus CSV failus, lai izmaiņām būtu Git vēsture un rezerves kopija:

- `config/banks.csv` — tabulas `bankas` saraksta kolonnas (`regcode,url,segments,valsts,produkts,skripts,lapas,nosaukums`), bez statusa;
- `config/excel_lapas.csv` — tabula `excel_lapas` (`lapa,veids,termini`).

Lietotne šos failus tieši nemaina. Tā nolasa datus ar `likmes-cmd banks` / `sheets` un saglabā ar `likmes-cmd save`. Saglabājot VM zem commit slēdzenes un vienā transakcijā pārbauda kontrolsummas un bloķēšanas atzīmes, saglabā datus, pārraksta abus CSV failus un izveido vienu commit.

**Inicializācija un pāreja no vecā formāta** (`runner/db.py` `connect`):

- ja tabula `excel_lapas` ir tukša, tā tiek aizpildīta no `config/excel_lapas.csv` (ja VM ir vecais `excel_termini.csv`, no tā vispirms tiek izveidots `excel_lapas.csv`);
- ja tabula `bankas` ir tukša, tā tiek aizpildīta no `config/banks.csv`, un pēdējais statuss tiek ņemts no `data/vesture/statuss_*.csv`;
- vecā kolonna `baltija` tiek pārveidota par `lapas`, un kolonna `nosaukums` tiek pievienota, ja tās nav.

### 3.5. Dati ārpus datubāzes

| Fails | Formāts | Saturs |
|---|---|---|
| `config/manualas_likmes.csv` | CSV, Git | manuāli ievadītās likmes rindām, kurās traucē robotu pārbaude: rindas atslēga, `paveids`, `termins_men`, `likme`, `min_summa`, `ievadits`, `ievadija` |
| `config/mi_noteikumi.md`, `config/analitikas_noteikumi.md` | Markdown, Git | MI asistenta un MI analītikas pastāvīgie noteikumi |
| `data/vesture/likmes_GGGG-MM-DD_HH-MM-SS.csv` | CSV (UTF-8 ar BOM) | visas noskrāpētās likmes (formāts — `DATU_FORMATS.md`) |
| `data/vesture/statuss_GGGG-MM-DD_HH-MM-SS.csv` | CSV (UTF-8 ar BOM) | katras rindas statuss tajā skrāpēšanas notikumā |
| `logs/visu_banku_skrapesana.jsonl` | JSON rindas | pēdējo 200 visu banku skrāpēšanu ieraksti ārējai sistēmai |
| `output/likmes_GGGG-MM-DD.xlsx` | Excel | rezultāta fails |

### 3.6. Komanda `likmes-cmd`

Posit lietotājam (`posit`) caur `sudo` atļauts palaist tikai šo komandu (lietotāja `likmes` vārdā). Komanda pārbauda argumentus.

| Komanda | Nozīme |
|---|---|
| `run [--regcode N] [--skripts NOSAUKUMS]` | skrāpēšana (bez argumentiem — visas bankas); vienlaikus notiek tikai viens skrāpēšanas notikums (`flock data/.run.lock`) |
| `commit AUTORS APRAKSTS` | commit vietējā Git (`flock data/.git.lock`) |
| `banks`, `sheets`, `locks` | banku saraksts ar statusu, rezultātu tabulas (ar kontrolsummu), aktīvās atzīmes |
| `save AUTORS APRAKSTS KS_BANKS KS_LAPAS < dati.json` | saraksta un/vai lapu saglabāšana ar kontrolsummu pārbaudi |
| `lock` / `unlock AUTORS OBJEKTS` | bloķēšanas atzīme |

---

## 4. Drošība (īsumā)

- **Lietotnes parole.** Posit Connect Cloud bezmaksas plānā saturs ir publisks, tāpēc lietotne prasa vienu kopīgu paroli. Vides mainīgajā `APP_PASSWORD_HASH` glabājas PBKDF2 jaucējvērtība (600 000 iterāciju), nevis pati parole. Pēc 3 nepareizām parolēm pēc kārtas paroli stundu nevar ievadīt neviens. Kamēr parole nav pareiza, lietotne nesazinās ar VM un MI.
- **VM piekļuve.** Pieteikties var tikai ar SSH atslēgu: `setup.sh` izslēdz paroles pieteikšanos un `root` pieteikšanos. Mākoņa ugunsmūrī ir atvērts tikai SSH ports (izņēmums — MCP serveris, sk. zemāk). Lietotne pārbauda VM servera atslēgu (`VM_HOST_KEY`).
- **Atsevišķi VM lietotāji.** `likmes` veic skrāpēšanu un Git darbības, un tam nav čaulas. `posit` ir lietotnes savienojumam: tas drīkst rakstīt tikai `scrapers/`, `config/`, `runner/` un caur `sudo` palaist tikai `likmes-cmd`. Ārējās sistēmas lietotājs drīkst izpildīt tikai `likmes-export`.
- **Skripta tests.** Tests notiek atsevišķā apakšprocesā ar laika limitu un pagaidu mapi, bez slepenajiem mainīgajiem. Pirms tam `app/code_guard.py` pārbauda skripta tekstu: atļauti tikai likmju nolasīšanai vajadzīgie moduļi, un aizliegti `open`, `eval`, `exec`, `.environ`, `/proc`, `.env` u.tml.
- **Atslēgas.** Atslēgas un paroles glabājas tikai `.env` failos vai Posit slepenajos mainīgajos, nekad kodā vai Git. Rezerves repozitorija deploy key ir tikai Posit lietotnei, un tai ir rakstīšanas tiesības tikai rezerves repozitorijā.
- **Pakotnes.** Versijas `requirements.txt` ir fiksētas (`==`). Pirms izvietošanas jāpalaiž `pip-audit -r requirements.txt`.
- **MCP serveris (izņēmums — ports 443).** Ja MCP serveris ieslēgts (8. sadaļa), ugunsmūrī atvērts arī TCP 443. Tas ir nepieciešams MCP servera nodrošināšanai, jo Claude pārlūkā savienojas no Anthropic serveriem, nevis no lietotāja datora. Risku mazina: atsevišķs lietotājs `likmes-mcp` ar systemd ierobežojumiem (lasāms tikai `output/` un kods; `.env`, `data/`, `.git`, `logs/` — nepieejami), serveris klausās tikai `127.0.0.1`, HTTPS nodrošina Caddy, adresē slepens žetons (bez tā — 404, žurnālos netiek rakstīts), Host galvenes pārbaude, rīki tikai lasa.

---

## 5. Lietotnes palaišana lokāli (izstrāde)

Vajadzīgs Python 3.12 un piekļuve VM (SSH atslēga un VM servera atslēga).

```powershell
# 1. Virtuālā vide un atkarības
python -m venv .venv
.venv\Scripts\Activate.ps1          # Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
playwright install chromium         # skripta testam lietotnē

# 2. Iestatījumi
copy .env.example .env              # aizpildi vērtības (sk. 6.4); .env netiek pievienots Git

# 3. Parole: vai nu jaucējvērtība, vai paroles izslēgšana lokāli
python app/auth.py                  # izdrukā APP_PASSWORD_HASH vērtību
#   vai .env:  APP_PASSWORD_DISABLED=1   (tikai lokāli!)

# 4. Palaišana
shiny run app/app.py                # atver http://127.0.0.1:8000
```

**Testi un drošības pārbaude:**

```powershell
pytest                               # visi testi (VM tiek imitēta, tīkls nav vajadzīgs)
$env:PYTHONUTF8=1; pip-audit -r requirements.txt
```

**Skrāpēšana lokāli bez VM** (piem., lai pārbaudītu skriptu):

```powershell
python -m runner.run_all --skripts citadele_krajkonts
```

Tad dati tiek ierakstīti lokālajās mapēs `data/` un `output/`, kas netiek pievienotas Git.

---

## 6. Izvietošana

### 6.1. Linux VM

Darbojas vienādi Google Cloud un Azure VM (Ubuntu 24.04 LTS).

1. **Izveido VM** mākoņa konsolē. Ugunsmūrī no interneta atver tikai SSH portu 22. Izstrādē tas ir atvērts visiem (izstrādātāja IP adrese mainās), ieviešanā — tikai Posit Connect servera adresei.
2. **Izveido atslēgu pāri Posit savienojumam** (savā datorā): `ssh-keygen -t ed25519 -f likmes_posit -C posit`.
3. **Nokopē programmas kodu uz VM**, piem., `git archive --prefix=likmes-src/ -o likmes-src.tar.gz HEAD`, nosūti un atarhivē.
4. **Palaid uzstādīšanu:**
   ```bash
   sudo bash likmes-src/vm/setup.sh --posit-key "$(cat likmes_posit.pub)"
   ```
   Skripts iestata laika joslu `Europe/Riga`, uzstāda pakotnes, izveido lietotājus `likmes` un `posit` un grupu `likmes-edit`, mapes un tiesības, `venv` ar Playwright un Chromium, vietējo Git, `likmes-cmd`, `likmes-export`, `sudo` noteikumu, logrotate un izslēdz paroles pieteikšanos. Skriptu var palaist atkārtoti: tas atjaunina kopīgos moduļus, bet nepārraksta VM esošos banku skriptus, `config/` failus un `.env`.
5. **Aizpildi SMTP iestatījumus:** `sudo -u likmes nano /opt/likmes/.env` (sk. 6.4).
6. **Pārbaudes skrāpēšana:** `sudo -u likmes /usr/local/bin/likmes-cmd run`.
7. **Grafiks** (iestata ar roku):
   ```bash
   sudo crontab -u likmes -e
   # pirmdienās 06:00 pēc Rīgas laika:
   0 6 * * 1 /usr/local/bin/likmes-cmd run >>/opt/likmes/logs/cron.log 2>&1
   ```
   > Google VM grafiks 2026-12-20 vēl **nav iestatīts**: visi līdzšinējie Excel faili ir izveidoti ar pogu „Palaist visas bankas”.
8. **VM servera atslēga** lietotnes mainīgajam `VM_HOST_KEY`: `cat /etc/ssh/ssh_host_ed25519_key.pub`.
9. **(Neobligāti) Ārējās sistēmas lietotājs:**
   ```bash
   sudo bash likmes-src/vm/setup.sh --export-user <vārds> "ssh-ed25519 AAAA… arejais"
   ```
   Šis lietotājs var izpildīt tikai `likmes-export pedejais [N]` un `likmes-export excel likmes_GGGG-MM-DD.xlsx`.
10. **(Neobligāti) MCP serveris** Claude pārlūkā: `sudo bash likmes-src/vm/setup_mcp.sh <nosaukums>` un ugunsmūrī TCP 443 (sk. 8. sadaļu; izstrādes Google VM jau uzstādīts).

**VM koda atjaunināšana vēlāk:** kopīgos moduļus (`base.py`, `models.py`, `runner/`) nosūta lietotnes poga „Atjaunināt VM kodu” (cilnē „Mainīt iestatījumus”). Komandas `likmes-cmd` un `likmes-export` atjaunina tikai `setup.sh` (3.–4. solis ar jaunāko kodu).

### 6.2. Lietotne: pašreizējā vide (Posit Connect Cloud no GitHub)

1. Programmas kods ir GitHub repozitorijā. Posit Connect Cloud ir piekļuve tikai šim repozitorijam.
2. Posit Connect Cloud izveido jaunu saturu no GitHub: ieejas punkts `app/app.py`, Python **3.12**. Atkarības tiek instalētas no `requirements.txt`.
3. Sadaļā **Variables** ievada visus 6.4 tabulas Posit mainīgos. Slepenās vērtības atzīmē kā *secret*. SSH atslēgas (`VM_SSH_KEY`, `BACKUP_SSH_KEY`) var ievadīt kā tekstu vai base64.
4. Ieslēgta automātiskā publicēšana pēc katra `git push` uz `main`.
5. Chromium skripta testam tiek lejupielādēts automātiski pirmajā testā. Posit failu sistēma ir pagaidu, tāpēc pēc pārstartēšanas tas notiek atkārtoti.
6. **Rezerves repozitorijs:** atsevišķs privāts GitHub repozitorijs, kuram pievienots *deploy key* ar rakstīšanas tiesībām. Tā privātā atslēga ir `BACKUP_SSH_KEY`, adrese (`git@github.com:…`) — `BACKUP_REPO_URL`.

### 6.3. Ieviešanas vide (organizācijas Posit Connect, Open WebUI, GitLab, Azure)

Pāreja notiek, mainot tikai iestatījumus, nevis kodu.

**Programmas kods un lietotne:**

1. Programmas repozitoriju pārnes uz GitLab (privāts).
2. Izvietošana organizācijas Posit Connect, piem., ar GitLab CI:
   ```bash
   pip install rsconnect-python
   rsconnect deploy shiny . --entrypoint app/app.py --server "$CONNECT_SERVER" --api-key "$CONNECT_API_KEY"
   ```
   Pirms izvietošanas — `pytest` un `pip-audit -r requirements.txt`.
3. Ja organizācijas Posit Connect lietotājus autentificē pats, lietotāja vārds tiek ņemts no pieteikšanās. Paroli var atstāt vai izslēgt ar `APP_PASSWORD_DISABLED=1`.

**MI asistents (Open WebUI):**

```
LLM_PROVIDER=openwebui
LLM_URL=https://<open-webui-adrese>
LLM_API_KEY=<Open WebUI API atslēga>
LLM_MODEL=<modelis, kas atbalsta rīku izsaukšanu un attēlus>
```

Pēc pārejas MI plūsmas jāpārbauda ar izvēlēto modeli: labošana ar MI, „Ievadīt ar MI” no ekrānšāviņa, analītika un anomālijas.

**Rezerves repozitorijs:** jauns privāts GitLab repozitorijs ar *deploy key* (rakstīšanas tiesības). Posit mainīgajos nomaina `BACKUP_REPO_URL` un `BACKUP_SSH_KEY`.

**VM pārcelšana no Google uz Azure.** Galvenā skriptu, `config/` failu un vēstures kopija ir Google VM, nevis programmas repozitorijā, tāpēc ar `setup.sh` vien nepietiek:

1. Azure VM palaiž to pašu `vm/setup.sh` (6.1. sadaļa), bet cron grafiku vēl neiestata.
2. Google VM izņem cron rindu un pārliecinās, ka nenotiek skrāpēšana un neviens nelabo skriptus.
3. No Google VM uz Azure VM pārnes `scrapers/`, `config/`, `.git/`, `data/` un `output/`, atjauno īpašniekus un tiesības. `.env` un `venv/` nepārnes.
4. Azure VM aizpilda `.env` (SMTP). Posit mainīgajos nomaina `VM_HOST`, `VM_SSH_KEY`, `VM_HOST_KEY`, `BACKUP_REPO_URL`, `BACKUP_SSH_KEY`.
5. Pārbauda, ka skriptu un vēstures failu skaits sakrīt un ka skrāpēšana, e-pasts un rezerves kopijas push izdodas. Tikai tad Azure VM iestata cron. Google VM dzēš tikai ar lietotāja atļauju, un veco GitHub deploy key atsauc.

### 6.4. Vides mainīgie

**Posit Connect (vai lokālais `.env`):**

| Mainīgais | Slepens | Nozīme |
|---|---|---|
| `APP_PASSWORD_HASH` | jā | paroles jaucējvērtība (`python app/auth.py`); bez tās lietotni lietot nevar |
| `APP_PASSWORD_DISABLED` | — | `1` — paroli neprasa (tikai lokāli vai serverī ar Posit pieteikšanos) |
| `VM_HOST` | — | VM IP adrese vai DNS nosaukums |
| `VM_USER` | — | `posit` |
| `VM_APP_DIR` | — | `/opt/likmes` |
| `VM_SSH_KEY` | jā | Posit lietotāja privātā atslēga (lokāli — ceļš uz failu; Posit — teksts vai base64) |
| `VM_HOST_KEY` | — | VM servera publiskā atslēga (`ssh-ed25519 AAAA…`); obligāta |
| `BACKUP_REPO_URL` | — | rezerves repozitorija SSH adrese |
| `BACKUP_SSH_KEY` | jā | rezerves repozitorija deploy key privātā atslēga |
| `LLM_PROVIDER` | — | `anthropic` (izstrāde) vai `openwebui` (ieviešana) |
| `LLM_API_KEY` | jā | MI pakalpojuma API atslēga |
| `LLM_MODEL` | — | modelis (Claude — neobligāts; Open WebUI — obligāts) |
| `LLM_URL` | — | tikai Open WebUI: tā adrese |

**VM `/opt/likmes/.env`:**

| Mainīgais | Slepens | Nozīme |
|---|---|---|
| `SMTP_HOST` | — | SMTP serveris; tukšs — e-pasts netiek sūtīts (kopsavilkums paliek žurnālā un lietotnē) |
| `SMTP_PORT` | — | `587` (STARTTLS) vai `465` (SSL); ports 25 netiek lietots |
| `SMTP_USER`, `SMTP_PASSWORD` | jā (parole) | SMTP pieteikšanās (Gmail — lietotnes parole) |
| `SMTP_FROM` | — | sūtītāja adrese |
| `EMAIL_TO` | — | saņēmēji, atdalīti ar komatu |

---

## 7. Ierobežojumi

**Datu un skrāpēšanas ierobežojumi**

- Excel fails tiek izveidots **tikai tad, ja skrāpēšana izdevusies visām rindām, kuru likmes nonāk rezultātu tabulās**. Ja kaut vienai neizdodas, Excel netiek veidots, bet lietotnē paliek pieejams pēdējais veiksmīgais fails.
- Tiek skrāpētas tikai **EUR** likmes, un katram produktam tikai **viens paveids** (to nosaka skripta `PAVEIDS`). Ja skripts nevar viennozīmīgi atrast izvēlēto paveidu, tā ir kļūda.
- **Robotu aizsardzība.** Ja bankas lapā ir robotu pārbaude, skripts likmes iegūt nevar, un sistēma to apiet nemēģina. Likmes jāievada manuāli, un visu banku skrāpēšanai tām jābūt ievadītām no jauna pēc iepriekšējās visu banku skrāpēšanas (vai tās pašas dienas laikā). Citādi Excel netiek izveidots.
- Skripti ir atkarīgi no banku lapu uzbūves. Kad banka to maina, skripts jālabo (ar roku vai ar MI).
- Analītika izmanto **tikai izveidotos Excel failus**. Vienas bankas palaišanas un vēstures CSV faili analītikā netiek izmantoti.
- Manuāli ievadītie termiņi, kuriem rezultātu tabulā nav kolonnas, Excel failā netiek iekļauti (tie paliek vēsturē).

**Arhitektūras ierobežojumi**

- **Viena VM.** Datubāze, vēsture un skriptu galvenā kopija ir vienā VM. Rezerves repozitorijā ir tikai `scrapers/` un `config/`, tāpēc šī programma vēstures un Excel failu (`data/`, `output/`) kopiju neveido. To paredzēts darīt ar atsevišķu procesu, kas rezultātus no VM nogādās lokālajā vidē, lai tie būtu pasargāti, ja VM pazūd.
- **Vienlaikus notiek tikai viens skrāpēšanas notikums** (`flock`). Otrs pieprasījums gaida, līdz pirmais beidzas.
- **Divi lietotāji.** Bloķēšana paredzēta nelielam lietotāju skaitam. Atzīme beidzas pēc 60 minūšu neaktivitātes. Ja lietotājs aizver pārlūku bez pogas „Beigt darbu”, otrs lietotājs var gaidīt līdz atzīmes beigām.
- **Posit failu sistēma ir pagaidu.** Pēc pārstartēšanas Chromium tiek lejupielādēts no jauna (pirmais tests ir lēnāks), un kešs tiek notīrīts.
- **Paroles kļūdu skaitītājs** ir lietotnes atmiņā: tas atiestatās, kad Posit lietotni pārstartē, un nav kopīgs vairākiem lietotnes procesiem.
- **MI noteikumu izmaiņas** sāk darboties pēc lapas pārlādēšanas, jo noteikumi tiek nolasīti sarunas sākumā.
- **Viena saruna — viens skripts.** Pārejot pie cita skripta, iepriekšējā MI saruna tiek notīrīta.

**Vides un pakalpojumu ierobežojumi**

- **Open WebUI modelim** jāatbalsta rīku izsaukšana (tool calling), un manuālajai ievadei no ekrānšāviņa — arī attēli. Mazāks modelis var strādāt sliktāk nekā Claude.
- **SMTP ar paroli.** Ja organizācijas pasta serveris to neatļauj (piem., Microsoft 365), jāmaina sūtīšanas veids modulī `runner/notify.py` (piem., Microsoft Graph API).
- **Zināma ievainojamība.** Pakotnei `orjson` 3.13.0 ir zināmas ievainojamības (PYSEC-2026-4403…4406). Labotas versijas vēl nav, un to prasa `shiny` un `chatlas`. Kad iznāk labota versija, jāatjaunina `requirements.txt`.
- **Python 3.12+** ir obligāts (fiksētās pakotņu versijas neatbalsta 3.11).

**Neizpildītais (2026-12-21)**

- 6. posms — pārcelšana uz Azure VM, organizācijas Posit Connect, Open WebUI un GitLab — vēl nav veikts.
- Google VM nav iestatīts nedēļas cron grafiks.
- Ārējās sistēmas lietotājs nav izveidots (sistēma vēl nav izvēlēta).

---

## 8. MCP serveris

MCP serveris ļauj likmju izmaiņas analizēt **Claude pārlūkā** (vai citā MCP klientā, piem., Open WebUI): lietotājs pievieno savienotāju un čatā jautā, piem., „Kā mainījušās 12 mēnešu noguldījumu likmes pēdējos 2 mēnešos?”. Serveris ir neobligāts, un to ieslēdz apzināti.

**Kāpēc VM, nevis Posit Connect.** Posit Connect Cloud (izstrādes vide) atbalsta tikai Shiny, Streamlit, Bokeh, Dash, Quarto un Jupyter, nevis API vai MCP serverus. Organizācijas Posit Connect MCP serverus atbalsta, bet izstrādes laikā tā nav. Tāpēc serveris darbojas VM, kur Excel faili jau atrodas: tos lasa tieši no `output/`, bez SSH.

**Stāvoklis (2026-12-21).** MCP serveris ir uzstādīts un darbojas izstrādes **Google VM**:

- VM ārējā IP adrese ir statiska; nosaukums — `<IP ar defisēm>.sslip.io`;
- Caddy ir ieguvis Let's Encrypt sertifikātu; pārbaude bez žetona atgriež `404`;
- Google ugunsmūrī izveidots noteikums `likmes-mcp-https` (ienākošs, TCP 443, avots `0.0.0.0/0`, tīkla birka `likmes-mcp`), un VM pievienota birka `likmes-mcp`;
- claude.ai pievienots pielāgots savienotājs „Banku likmes” (pieteikšanās veids — „No sign-in”); žetons pēc uzstādīšanas vienreiz nomainīts (`--new-token`).

**Uzbūve.**

```
Claude pārlūkā ──(Anthropic serveri)──► https://<nosaukums>/<žetons>/mcp
                                         │ ports 443
                                     Caddy (HTTPS, Let's Encrypt)
                                         │ 127.0.0.1:8765
                                     likmes-mcp serviss: mcp_server/server.py
                                         │ tikai lasīšana
                                     output/likmes_*.xlsx
```

- Kods: `mcp_server/server.py` (bibliotēka `mcp` 2.4, Streamable HTTP, bez sesijām). Datu lasīšana un anomālijas — tie paši moduļi, ko lietotnes analītika (`app/excel_data.py`, `app/anomalies.py`, `app/bank_rows.py`); `setup_mcp.sh` tos nokopē uz `VM_APP_DIR/mcp_server/`.
- Dati: tikai veiksmīgie Excel faili (tāpat kā analītikā lietotnē); vēstures CSV un datubāze netiek lasīti.

**Rīki** (visi tikai lasīšanai, rezultāts — teksts vai CSV):

| Rīks | Parametri | Rezultāts |
|---|---|---|
| `list_results` | — | Excel failu datumi; jaunākā faila rezultātu tabulas, to veids, kolonnas un bankas |
| `get_table` | `sheet`, `date` (tukšs — jaunākais) | viena rezultātu tabula kā Excel failā |
| `rate_history` | `sheet`, `column`, `bank` (neobligāti) | likmes visos failos pēc datuma |
| `compare_files` | `date`, `previous` (tukši — jaunākais pret iepriekšējo) | mainījušās likmes visās tabulās (bija → tagad) |
| `find_anomalies` | — | anomālijas pēc tiem pašiem noteikumiem kā lietotnē |

**Ieslēgšana VM** (pēc `setup.sh` ar kodu, kurā ir `mcp`):

0. VM ārējo IP adresi padara statisku (Google: VPC network → IP addresses → Promote to static IP address), citādi pēc VM pārstartēšanas adrese un līdz ar to savienotāja adrese var mainīties. IP adresi uzzina ar `curl -s https://api.ipify.org`.
1. `sudo bash likmes-src/vm/setup_mcp.sh <nosaukums>` — nosaukums, piem., `34-1-2-3.sslip.io` (VM publiskā IP adrese ar defisēm; bezmaksas, domens nav jāpērk; ieviešanā var būt organizācijas domens). Skripts izveido lietotāju `likmes-mcp`, nokopē kodu, izveido žetonu un `/etc/likmes-mcp.env`, systemd servisu `likmes-mcp` un uzstāda Caddy.
2. Mākoņa ugunsmūrī atver **TCP 443** (Google: firewall rule ar tīkla birku, Azure: NSG noteikums). Skripts beigās parāda komandas.
3. Pārbaude: `curl -s -o /dev/null -w '%{http_code}\n' https://<nosaukums>/` → `404`. Atbilde `000` nozīmē, ka savienojums neizveidojās: ports 443 vēl nav atvērts (VM nav birkas) vai Caddy vēl nav ieguvis sertifikātu — `sudo systemctl restart caddy` un `sudo journalctl -u caddy -n 25` (jābūt „certificate obtained successfully”).
4. Claude pārlūkā: Settings → Plugins → „Find and add more plugins” → „Add custom connector”, adrese `https://<nosaukums>/<žetons>/mcp`; nosaukumu („Banku likmes”) un pieteikšanās veidu („No sign-in”) Claude nosaka pats. Adresi var parādīt atkārtoti: `sudo bash -c '. /etc/likmes-mcp.env; echo "https://$MCP_HOST/$MCP_TOKEN/mcp"'` (adrese ir slepena — to nerāda ekrānšāviņos). Pielāgotu savienotāju pieejamība atkarīga no Claude plāna.

Ja nosaukums ievadīts nepareizi, `setup_mcp.sh` palaiž vēlreiz ar pareizo: nosaukums tiek pārrakstīts, žetons paliek. Citas komandas: `setup_mcp.sh --new-token` (jauna adrese; arī tad, ja adrese nonākusi svešās rokās), `setup_mcp.sh --off` (izslēgt; pēc tam aizver portu 443). Atkārtots `setup.sh` atjaunina MCP koda kopiju, ja MCP ir ieslēgts. Žurnāls: `journalctl -u likmes-mcp`.

**Drošība un ierobežojumi.**

- Tas ir vienīgais izņēmums noteikumam „no interneta atvērts tikai SSH”, un tas nepieciešams MCP servera nodrošināšanai: Claude pārlūkā savienojas no Anthropic serveriem ar mainīgām adresēm, tāpēc portu nevar ierobežot pēc IP.
- Piekļuvi aizsargā tikai slepenā adrese (žetons ≥ 32 zīmes). Kas zina adresi, var lasīt likmes (tikai likmes, nekā cita). OAuth pieteikšanās nav ieviesta.
- Serveris ir **viens process vienā VM** kopā ar skrāpēšanu; tas paredzēts nedaudziem lietotājiem.
- Pārceļot uz Azure: tas pats `setup_mcp.sh` ar jauno nosaukumu, NSG noteikums 443, savienotājs claude.ai jāpievieno no jauna (jauna adrese).
