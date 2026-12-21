# Banku likmju skrāpētājs

Sistēma reizi nedēļā automātiski iegūst termiņnoguldījumu un krājkontu **EUR** procentu likmes no Latvijas un Baltijas banku mājaslapām. Tā saglabā likmju vēsturi, izveido Excel failu `likmes_GGGG-MM-DD.xlsx` un e-pastā paziņo, kas izdevās un kas ne. Tīmekļa lietotne (Shiny) ļauj rezultātus analizēt un ar MI asistenta palīdzību salabot skrāpēšanas skriptus, kad banka maina savas lapas uzbūvi.

Šis fails ir **uzstādīšanas instrukcija**: kā palaist lietotni lokāli, kā pārcelt sistēmu no izstrādes vides uz reālo (ieviešanas) vidi un kā to uzstādīt no nulles. Citi dokumenti:

| Dokuments | Saturs |
|---|---|
| [LIETOTAJA_PAMACIBA.md](LIETOTAJA_PAMACIBA.md) | lietotāja pamācība (redzama arī lietotnē: „Sākums” → „Atvērt lietotāja ceļvedi”) |
| [TEHNISKAIS_APRAKSTS.md](TEHNISKAIS_APRAKSTS.md) | uzbūve, datubāze, drošība, ierobežojumi, MCP serveris |
| [Agents.md](Agents.md) | pilns prasību apraksts |
| [DATU_FORMATS.md](DATU_FORMATS.md), [SINONIMI.md](SINONIMI.md) | likmju datu formāts un terminu sinonīmi |

---

## Saturs

1. [Kā sistēma ir uzbūvēta](#1-kā-sistēma-ir-uzbūvēta)
2. [Kas vajadzīgs pirms sākuma](#2-kas-vajadzīgs-pirms-sākuma)
3. [Lokālā palaišana (izstrādātāja datorā)](#3-lokālā-palaišana-izstrādātāja-datorā)
4. [Ceļš A: pāreja no izstrādes vides uz reālo vidi](#4-ceļš-a-pāreja-no-izstrādes-vides-uz-reālo-vidi)
5. [Ceļš B: jauna uzstādīšana no nulles](#5-ceļš-b-jauna-uzstādīšana-no-nulles)
6. [MCP serveris (neobligāti)](#6-mcp-serveris-neobligāti)
7. [Ārējās sistēmas lietotājs (neobligāti)](#7-ārējās-sistēmas-lietotājs-neobligāti)
8. [Vides mainīgie](#8-vides-mainīgie)
9. [Uzturēšana](#9-uzturēšana)
10. [Biežākās problēmas](#10-biežākās-problēmas)

---

## 1. Kā sistēma ir uzbūvēta

```
 Posit Connect                                      Linux VM (Ubuntu 24.04)
 ┌─────────────────────────────────┐                ┌───────────────────────────────┐
 │ Shiny lietotne                  │   SSH / SFTP   │ cron: reizi nedēļā            │
 │  • analītika, faili             │ ◄────────────► │ likmes-cmd run → skrāpēšana   │
 │  • banku produkti, skripti      │                │ scrapers/, config/ (vietējais │
 │  • MI čats ──► Claude/Open WebUI│                │   Git — galvenā kopija)       │
 │  • skripta tests (Playwright)   │                │ data/ (vēsture), output/ (xlsx)│
 └───────────┬─────────────────────┘                │ → e-pasts (SMTP)              │
             │ git push (rezerves kopija)           └───────────────────────────────┘
             ▼
 Rezerves repozitorijs (scrapers/ + config/)
```

- **VM** skrāpē bankas pēc grafika un glabā **galveno** skriptu, banku saraksta, vēstures un Excel failu kopiju. VM neiegūst kodu no Git, un tajā nav MI.
- **Lietotne** ar VM sazinās tikai caur SSH/SFTP: nolasa rezultātus, nosūta labotos skriptus (katrs labojums — Git commit VM) un pēc katra labojuma nosūta `scrapers/` un `config/` kopiju uz rezerves repozitoriju.
- **Kods abās vidēs ir viens un tas pats.** Atšķiras tikai vides mainīgie (sk. [8. nodaļu](#8-vides-mainīgie)).

| Slānis | Izstrādes vide | Reālā (ieviešanas) vide |
|---|---|---|
| Lietotne | lokāli (`shiny run`) un Posit Connect Cloud | organizācijas Posit Connect |
| MI asistents | Claude (Anthropic API) | Open WebUI (OpenAI saderīgs API) |
| Programmas kods | GitHub | GitLab |
| Skriptu rezerves kopija | GitHub (privāts repozitorijs) | GitLab (privāts repozitorijs) |
| Skrāpēšana pēc grafika | Google Cloud VM | Azure VM |

---

## 2. Kas vajadzīgs pirms sākuma

Pirms sākt, sagādā (atzīmē ✔):

- [ ] **Azure abonements** ar tiesībām izveidot virtuālo mašīnu, publisko IP adresi un tīkla drošības grupu (NSG).
- [ ] **Organizācijas Posit Connect** konts ar publicēšanas tiesībām (*Publisher*) un API atslēga; serverī jābūt **Python 3.12**. No IT uzzini Posit Connect servera **izejošo IP adresi** (to atļaus VM ugunsmūris).
- [ ] **GitLab**: tiesības izveidot divus privātus repozitorijus — programmas kodam un skriptu rezerves kopijai.
- [ ] **Open WebUI**: adrese, API atslēga un modeļa nosaukums. Modelim jāatbalsta **rīku izsaukšana** (tool calling) un **attēli** (manuālo likmju ievadei no ekrānšāviņa).
- [ ] **SMTP** dati no IT: serveris, ports (587 vai 465), lietotājs, parole, sūtītāja adrese, saņēmēji.
- [ ] **Dators** ar `git`, `ssh`, `scp` un Python 3.12 (Windows 10/11 tie ir; komandas zemāk der PowerShell un Linux/macOS terminālim).
- [ ] Ceļam A — **piekļuve izstrādes Google VM** (SSH) un **pašreizējā Posit Connect Cloud** satura iestatījumiem.

> **Slepenās vērtības** (paroles, atslēgas, IP adreses, MCP adrese) nekad neraksti kodā, Git, dokumentos vai ekrānšāviņos. Tās glabājas tikai Posit slepenajos mainīgajos un VM failā `.env`.

---

## 3. Lokālā palaišana (izstrādātāja datorā)

Vajadzīgs Python 3.12 un piekļuve VM (Posit SSH atslēga un VM servera atslēga, sk. [4.3](#43-vm-uzstādīšana)).

```powershell
# 1. Kods un virtuālā vide
git clone <programmas repozitorija adrese> likmes
cd likmes
python -m venv .venv
.venv\Scripts\Activate.ps1          # Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
playwright install chromium         # skripta testam lietotnē

# 2. Iestatījumi
copy .env.example .env              # Linux/macOS: cp .env.example .env
#    aizpildi .env (sk. 8. nodaļu); .env netiek pievienots Git

# 3. Parole: izveido jaucējvērtību un ieliec .env kā APP_PASSWORD_HASH=...
python app/auth.py
#    vai tikai lokāli: APP_PASSWORD_DISABLED=1

# 4. Palaišana — atver http://127.0.0.1:8000
shiny run app/app.py
```

Testi un drošības pārbaude (VM tiek imitēta, tīkls nav vajadzīgs):

```powershell
pytest
$env:PYTHONUTF8=1; pip-audit -r requirements.txt    # Linux/macOS: PYTHONUTF8=1 pip-audit -r requirements.txt
```

Viena skripta skrāpēšana lokāli bez VM (dati — lokālajās mapēs `data/` un `output/`, kas netiek pievienotas Git):

```powershell
python -m runner.run_all --skripts citadele_krajkonts
```

---

## 4. Ceļš A: pāreja no izstrādes vides uz reālo vidi

Galvenā skriptu, banku saraksta un vēstures kopija ir **izstrādes Google VM**, nevis programmas repozitorijā. Tāpēc jaunu VM uzstāda ar `setup.sh` un pēc tam **pārnes datus** no Google VM. Soļu secība ir svarīga: vienlaikus skrāpē tikai viena VM, un Google VM paliek darbā, līdz Azure VM ir pārbaudīta.

Kopējais laiks: ~2–3 stundas.

### 4.1. GitLab repozitoriji

**Programmas kods:**

1. GitLab izveido jaunu **privātu** projektu (piem., `likmes`) bez README (tukšu).
2. Savā datorā, programmas mapē:
   ```bash
   git remote add gitlab git@<gitlab-serveris>:<grupa>/likmes.git
   git push gitlab main
   ```
3. Pārbaudi, ka GitLab redzami faili `app/`, `runner/`, `scrapers/`, `vm/`, `requirements.txt`.

**Rezerves repozitorijs** (tajā lietotne pēc katra labojuma ieliek VM `scrapers/` un `config/` kopiju):

1. GitLab izveido otru **privātu, tukšu** projektu (piem., `likmes-rezerve`).
2. Savā datorā izveido atslēgu pāri (bez paroles — spied Enter):
   ```bash
   ssh-keygen -t ed25519 -f likmes_backup -C likmes-backup
   ```
   Rodas divi faili: `likmes_backup` (privātā atslēga) un `likmes_backup.pub` (publiskā).
3. GitLab rezerves projektā: **Settings → Repository → Deploy keys → Add new key**. Nosaukums `likmes-posit`, laukā **Key** ielīmē `likmes_backup.pub` saturu, atzīmē **„Grant write permissions to this key”**, spied **Add key**.
4. Pieraksti projekta SSH adresi (**Code → Clone with SSH**, piem., `git@<gitlab-serveris>:<grupa>/likmes-rezerve.git`) — tā būs `BACKUP_REPO_URL`. Privātā atslēga `likmes_backup` būs `BACKUP_SSH_KEY` ([4.7](#47-lietotne-organizācijas-posit-connect)).

> Deploy key drīkst rakstīt **tikai** rezerves repozitorijā. Nepievieno to programmas koda repozitorijam.

### 4.2. Azure VM izveide

Azure portālā (<https://portal.azure.com>):

1. **Create a resource → Virtual machine → Create**.
2. Cilne **Basics**:
   - *Resource group* — jauna, piem., `likmes-rg`;
   - *Virtual machine name* — piem., `likmes-vm`;
   - *Region* — tuvākais organizācijas atļautais (piem., *North Europe* vai *Sweden Central*);
   - *Image* — **Ubuntu Server 24.04 LTS – x64 Gen2**;
   - *Size* — vismaz **2 vCPU, 4 GiB RAM** (piem., `Standard_B2s`); Chromium ar mazāku atmiņu strādā nestabili;
   - *Authentication type* — **SSH public key**; *Username* — piem., `azureuser`; *SSH public key source* — „Generate new key pair” (lejupielādē `.pem` failu un glabā drošā vietā) vai „Use existing public key”;
   - *Public inbound ports* — **Allow selected ports**, *Select inbound ports* — **SSH (22)** (vēlāk to ierobežo 6. punktā).
3. Cilne **Disks** — *OS disk type* **Standard SSD**, izmērs pēc noklusējuma (30 GiB) pietiek.
4. Cilne **Networking** — *Public IP* → **Create new**, *Assignment* **Static**. **IP adresei jābūt statiskai**: lietotne VM atrod pēc adreses `VM_HOST`, un mainīga (dinamiska) adrese var mainīties, kad VM aptur un ieslēdz. Tad lietotne vairs nevar sazināties ar VM, līdz Posit mainīgajā `VM_HOST` ievada jauno adresi (un, ja ieslēgts MCP serveris, mainās arī tā adrese). Ja VM jau izveidota ar dinamisku adresi: VM lapā **Networking → Network settings** → publiskās IP adreses nosaukums → **Configuration → Assignment: Static → Save**.
5. **Review + create → Create**. Kad gatavs, VM lapā pieraksti **Public IP address** — tā būs `VM_HOST`.
6. **Ugunsmūris (NSG):** VM lapā **Networking → Network settings** → noteikums `SSH` (ports 22) → **Source: IP Addresses**, *Source IP addresses* — **Posit Connect servera izejošā IP adrese** un tavas (administratora) IP adrese, atdalītas ar komatu → **Save**. Citus ienākošos portus neatver.
7. Pārbaudi pieslēgšanos no sava datora:
   ```bash
   ssh -i <ceļš uz .pem> azureuser@<VM_HOST>
   ```

### 4.3. VM uzstādīšana

1. **Posit savienojuma atslēga.** Savā datorā (bez paroles — Enter):
   ```bash
   ssh-keygen -t ed25519 -f likmes_posit -C posit
   ```
   `likmes_posit.pub` dod `setup.sh`, privāto `likmes_posit` — Posit mainīgajam `VM_SSH_KEY`.

2. **Nogādā programmas kodu uz VM** (programmas mapē savā datorā, jaunākā `main` versija):
   ```bash
   git archive --prefix=likmes-src/ -o likmes-src.tar.gz HEAD
   scp -i <ceļš uz .pem> likmes-src.tar.gz azureuser@<VM_HOST>:~
   ```
   VM terminālī:
   ```bash
   tar -xzf likmes-src.tar.gz
   ```

3. **Palaid uzstādīšanu** VM (publiskās atslēgas saturu ielīmē pēdiņās — viena rinda `ssh-ed25519 AAAA… posit`):
   ```bash
   sudo bash likmes-src/vm/setup.sh --posit-key "<likmes_posit.pub saturs>"
   ```
   Skripts (~5–10 min) iestata laika joslu `Europe/Riga`, uzstāda pakotnes, izveido lietotājus `likmes` (skrāpēšana) un `posit` (lietotnes savienojums), mapes `/opt/likmes`, Python vidi ar Playwright un Chromium, vietējo Git, komandu `likmes-cmd`, žurnālu rotāciju un izslēdz pieteikšanos ar paroli. Beigās jābūt `Gatavs`.

   > **Cron grafiku vēl NEIESTATI** — to dara tikai [4.9](#49-grafiks-un-vecās-vides-izslēgšana) solī.

4. **VM servera atslēga** (vajadzīga Posit mainīgajam `VM_HOST_KEY`):
   ```bash
   cat /etc/ssh/ssh_host_ed25519_key.pub
   ```
   Pieraksti visu rindu `ssh-ed25519 AAAA… root@…` (pēdējo daļu `root@…` var atmest).

### 4.4. Izstrādes Google VM apturēšana

Pēc šī soļa līdz pārejas beigām **neviens nelabo skriptus** lietotnē. Pasaki to lietotājiem.

Google VM terminālī:

1. Izņem grafiku — dzēš rindu ar `likmes-cmd run` (ja tādas nav, grafiks nav iestatīts):
   ```bash
   sudo crontab -u likmes -l          # apskatīt
   sudo crontab -u likmes -e          # izdzēst rindu un saglabāt
   ```
2. Pārliecinies, ka nenotiek skrāpēšana un neviens nelabo:
   ```bash
   pgrep -af run_all || echo "skrāpēšana nenotiek"
   sudo -u likmes /usr/local/bin/likmes-cmd locks      # jābūt tukšam sarakstam
   ```
   Ja `run_all` darbojas, pagaidi, līdz tas beidzas. Ja ir bloķēšanas atzīmes, lūdz lietotājam beigt darbu ar „Beigt darbu” (vai pagaidi 60 min).

### 4.5. Datu pārnešana uz Azure VM

Pārnes `scrapers/`, `config/`, `.git/` (izmaiņu vēsture), `data/` (datubāze, vēsture) un `output/` (Excel faili). **`.env` un `venv/` nepārnes** — Azure VM tos jau izveidoja `setup.sh`.

1. Google VM — arhīvs:
   ```bash
   sudo tar -C /opt/likmes -czf ~/likmes-dati.tar.gz scrapers config .git data output
   sudo chown $USER ~/likmes-dati.tar.gz
   ls -l ~/likmes-dati.tar.gz
   ```
2. Caur savu datoru (VM viena otru neredz):
   ```bash
   scp <google-lietotājs>@<GOOGLE_VM_IP>:~/likmes-dati.tar.gz .
   scp -i <ceļš uz .pem> likmes-dati.tar.gz azureuser@<VM_HOST>:~
   ```
   (Google VM var pieslēgties arī ar `gcloud compute scp`.)
3. Azure VM — `setup.sh` izveidotos sākotnējos failus aizstāj ar pārnestajiem:
   ```bash
   sudo rm -rf /opt/likmes/scrapers/* /opt/likmes/config/* /opt/likmes/.git /opt/likmes/data/* /opt/likmes/output/*
   sudo tar -C /opt/likmes -xzf ~/likmes-dati.tar.gz
   sudo chown -R likmes:likmes /opt/likmes/.git /opt/likmes/data /opt/likmes/output
   sudo chown -R likmes:likmes-edit /opt/likmes/scrapers /opt/likmes/config
   ```
4. Atjauno tiesības un kopīgos moduļus — palaid `setup.sh` vēlreiz (tas nepārraksta banku skriptus, `config/` un `.env`; ja kopīgie moduļi atšķiras, izveido commit „Uzstādīšana…”):
   ```bash
   sudo bash likmes-src/vm/setup.sh --posit-key "<likmes_posit.pub saturs>"
   ```
5. Salīdzini failu skaitu — **abās** VM jābūt vienādiem skaitļiem:
   ```bash
   ls /opt/likmes/scrapers/*.py | wc -l
   ls /opt/likmes/data/vesture | wc -l
   ls /opt/likmes/output | wc -l
   sudo -u likmes git -C /opt/likmes log --oneline | wc -l
   ```

### 4.6. E-pasts un pārbaudes skrāpēšana

1. Aizpildi SMTP iestatījumus (vērtības — [8.2](#82-vm-optlikmesenv)):
   ```bash
   sudo -u likmes nano /opt/likmes/.env
   ```
   Saglabā: Ctrl+O, Enter, Ctrl+X.
2. Viena skripta pārbaude (Excel netiek veidots, e-pasts tiek sūtīts):
   ```bash
   sudo -u likmes /usr/local/bin/likmes-cmd run --skripts <kāds skripts, piem., citadele_krajkonts>
   tail -n 20 /opt/likmes/logs/run_all.log
   ```
   Jābūt „izdevās” un jāpienāk e-pastam. Ja e-pasts nepienāk — [10. nodaļa](#10-biežākās-problēmas).

### 4.7. Lietotne organizācijas Posit Connect

**Publicēšana.** Ieteicamais veids — no GitLab CI ar `rsconnect` (tad publicē tieši GitLab saturu, bez lokāliem failiem). Projekta saknē izveido `.gitlab-ci.yml`:

```yaml
deploy:
  image: python:3.12
  rules:
    - if: $CI_COMMIT_BRANCH == "main"
  script:
    - pip install -r requirements.txt rsconnect-python pip-audit
    - pytest -q
    - PYTHONUTF8=1 pip-audit -r requirements.txt
    - rsconnect deploy shiny . --entrypoint app/app.py --title "Banku likmes"
        --server "$CONNECT_SERVER" --api-key "$CONNECT_API_KEY"
        --app-id "$CONNECT_APP_ID"
```

- GitLab projektā **Settings → CI/CD → Variables** pievieno `CONNECT_SERVER` (Posit Connect adrese), `CONNECT_API_KEY` (*Masked*, *Protected*). Pirmajā reizē `--app-id` rindu izlaid; pēc pirmās publicēšanas Posit Connect satura lapā nolasi satura ID (**Info → Content ID**) un pievieno mainīgo `CONNECT_APP_ID`, lai turpmāk tiktu atjaunināts tas pats saturs.
- Ja `rsconnect` ziņo, ka ieejas punkts nav atrasts, lieto `--entrypoint app.app:app`.
- Ja publicē no sava datora, dari to no **tīras** `git clone` kopijas: `rsconnect` iepako visu mapi, un lokālais `.env` ar atslēgām nedrīkst nonākt serverī.

**Iestatījumi Posit Connect** (satura lapā **Settings**):

1. **Runtime / Python version** — 3.12.
2. **Vars** — pievieno visus [8.1](#81-posit-connect-vai-lokālais-env) tabulas mainīgos. Slepenos (`APP_PASSWORD_HASH`, `VM_SSH_KEY`, `BACKUP_SSH_KEY`, `LLM_API_KEY`) atzīmē kā *secret*.
   - `APP_PASSWORD_HASH` — savā datorā `python app/auth.py` (ievadi jauno kopīgo paroli divreiz), nokopē izdrukāto vērtību.
   - `VM_SSH_KEY` un `BACKUP_SSH_KEY` — privātās atslēgas teksts. Ja lauks nepieņem vairākas rindas, ievadi base64:
     ```powershell
     [Convert]::ToBase64String([IO.File]::ReadAllBytes("likmes_posit"))     # Windows PowerShell
     ```
     ```bash
     base64 -w0 likmes_posit                                                  # Linux
     ```
   - MI: `LLM_PROVIDER=openwebui`, `LLM_URL`, `LLM_MODEL`, `LLM_API_KEY`.
3. **Access** — atļauj tikai lietotnes lietotājiem. Ja Posit Connect pats pieprasa pieteikšanos, lietotāja vārds tiek ņemts no tās; kopīgo paroli var atstāt vai izslēgt ar `APP_PASSWORD_DISABLED=1`.
4. Pēc mainīgo saglabāšanas Posit Connect lietotni pārstartē.

> Posit Connect jāspēj izveidot izejošu savienojumu ar VM (ports 22), GitLab (ports 22, rezerves kopija), Open WebUI un banku lapām (skripta tests). Ja organizācijas tīkls to ierobežo, lūdz IT atļaut.

### 4.8. Pārbaude

Pārbaudi katru punktu (jā/nē). Tikai ja visi ir „jā”, turpini ar 4.9.

- [ ] Lietotne atveras, prasa vārdu un paroli, pēc tam redzama „Sākums”.
- [ ] „Mainīt iestatījumus” — VM ir jaunākā VM koda versija (poga izvēlnē nav sarkana).
- [ ] „Veikt izmaiņas” → „Skripti” — redzami visi skripti un produkti, tāpat kā izstrādes vidē.
- [ ] „Faili” — redzami visi iepriekšējie Excel faili.
- [ ] Kāda skripta „Apskatīt/labot skriptu” → „Skripta vēsture” — redzama izmaiņu vēsture no izstrādes laika.
- [ ] „Testēt lietotnē” kādam skriptam — tests izdodas (pirmais tests ir lēnāks: Posit lejupielādē Chromium).
- [ ] Neliela izmaiņa (piem., komentārs skriptā) → „Apstiprināt un nosūtīt uz VM” — nav kļūdas par rezerves kopiju, un GitLab rezerves projektā redzams jauns commit.
- [ ] MI čats (Open WebUI): „Labot ar MI” atbild un izmanto rīkus; „Ievadīt ar MI” nolasa likmes no ekrānšāviņa; „Analītika” → „Izveidot analītiku ar MI” izveido grafikus.
- [ ] „Skriptu iedarbināšana virtuālajā mašīnā (VM)” → „Palaist visas bankas” — Excel fails izveidots un pienācis e-pasts. (Ja ir produkti „Traucē robots”, vispirms ievadi to likmes no jauna.)

### 4.9. Grafiks un vecās vides izslēgšana

1. **Azure VM grafiks** — pirmdienās 06:00 pēc Rīgas laika:
   ```bash
   sudo crontab -u likmes -e
   ```
   Faila beigās pievieno rindu un saglabā:
   ```
   0 6 * * 1 /usr/local/bin/likmes-cmd run >>/opt/likmes/logs/cron.log 2>&1
   ```
   Pārbaude: `sudo crontab -u likmes -l`. Pēc pirmās pirmdienas — `tail /opt/likmes/logs/cron.log`.
2. **Vecā vide** (tikai pēc atbildīgās personas atļaujas):
   - GitHub rezerves repozitorijā atsauc veco deploy key (**Settings → Deploy keys → Delete**);
   - Posit Connect Cloud izstrādes saturu aptur vai dzēš;
   - Anthropic konsolē atsauc izstrādes API atslēgu;
   - Google VM: ja MCP serveris bija ieslēgts — [6. nodaļa](#6-mcp-serveris-neobligāti); pēc tam VM aptur (**Stop**) un pēc dažām nedēļām, kad Azure darbojas stabili, dzēš.

---

## 5. Ceļš B: jauna uzstādīšana no nulles

Lieto, ja izstrādes vides nav vai sistēmu vajag uzstādīt citur (arī VM atjaunošanai pēc avārijas).

1. **GitLab repozitoriji** — kā [4.1](#41-gitlab-repozitoriji).
2. **Azure VM** — kā [4.2](#42-azure-vm-izveide).
3. **Sākotnējie skripti.** `setup.sh` VM ieliek skriptus no programmas repozitorija mapes `scrapers/` un banku sarakstu un rezultātu tabulas no `config/banks.csv`, `config/excel_lapas.csv` — tikai tos, kuru VM vēl nav.
   - **VM atjaunošana pēc avārijas:** jaunākie skripti un saraksti ir rezerves repozitorijā. Pirms `setup.sh` (4.3. 2. solis) programmas koda mapē `likmes-src/` aizstāj mapju `scrapers/` un `config/` saturu ar rezerves repozitorija saturu:
     ```bash
     git clone git@<gitlab-serveris>:<grupa>/likmes-rezerve.git rezerve   # ar deploy key vai savu atslēgu
     cp rezerve/scrapers/*.py likmes-src/scrapers/
     cp rezerve/config/* likmes-src/config/
     ```
     Likmju vēsture un Excel faili rezerves kopijā nav — tie sāksies no jauna.
4. **VM uzstādīšana** — kā [4.3](#43-vm-uzstādīšana).
5. **E-pasts un pārbaude** — kā [4.6](#46-e-pasts-un-pārbaudes-skrāpēšana).
6. **Lietotne** — kā [4.7](#47-lietotne-organizācijas-posit-connect).
7. **Pārbaude** — kā [4.8](#48-pārbaude) (izņemot punktus par vēsturi un iepriekšējiem Excel failiem).
8. **Grafiks** — kā [4.9](#49-grafiks-un-vecās-vides-izslēgšana) 1. punkts.

---

## 6. MCP serveris (neobligāti)

MCP serveris ļauj likmju izmaiņas analizēt **Claude pārlūkā** (vai citā MCP klientā) — tikai lasīšanai, tikai veiksmīgie Excel faili. Tas atver VM ugunsmūrī **TCP 443** no interneta, tāpēc to ieslēdz tikai tad, ja tas ir vajadzīgs. Uzbūve un drošība — [TEHNISKAIS_APRAKSTS.md 8. sadaļa](TEHNISKAIS_APRAKSTS.md#8-mcp-serveris).

**Ieslēgšana Azure VM:**

1. VM publiskajai IP adresei jābūt **statiskai** (4.2. 4. solis).
2. Izvēlies nosaukumu: VM IP adrese ar defisēm + `.sslip.io` (piem., IP `<a.b.c.d>` → `<a-b-c-d>.sslip.io`) vai organizācijas domēna vārds, kas norāda uz VM IP.
3. VM:
   ```bash
   sudo bash likmes-src/vm/setup_mcp.sh <nosaukums>
   ```
4. Azure NSG: **Networking → Network settings → Create port rule → Inbound**: *Destination port* **443**, *Protocol* **TCP**, *Source* **Any**, *Name* `likmes-mcp-https` → **Add**.
5. Pārbaude no sava datora — jāatgriež `404` (bez žetona adrese nav pieejama):
   ```bash
   curl -s -o /dev/null -w '%{http_code}\n' https://<nosaukums>/
   ```
   `000` nozīmē, ka ports 443 nav atvērts vai sertifikāts vēl nav iegūts: `sudo systemctl restart caddy`, `sudo journalctl -u caddy -n 25`.
6. Savienotāja adrese (**slepena** — nesūti, neraksti dokumentos, nerādi ekrānšāviņos):
   ```bash
   sudo bash -c '. /etc/likmes-mcp.env; echo "https://$MCP_HOST/$MCP_TOKEN/mcp"'
   ```
7. Claude pārlūkā: **Settings → Plugins → „Find and add more plugins” → „Add custom connector”**, laukā *Server URL* ielīmē adresi → **Add**. Lietošana — [LIETOTAJA_PAMACIBA.md 4.3](LIETOTAJA_PAMACIBA.md#43-likmju-analīze-claude-pārlūkā-mcp-savienotājs).

**Pārejā no Google VM:** Google VM `sudo bash likmes-src/vm/setup_mcp.sh --off`, Google Cloud konsolē **VPC network → Firewall** dzēš noteikumu `likmes-mcp-https`; claude.ai vecais savienotājs jāizdzēš un jāpievieno jaunais (jauna adrese).

**Citas komandas:** `setup_mcp.sh --new-token` — jauna slepenā adrese (vecā vairs nedarbojas); `setup_mcp.sh --off` — izslēgt (pēc tam NSG noteikumu 443 dzēš). Žurnāls: `journalctl -u likmes-mcp`.

---

## 7. Ārējās sistēmas lietotājs (neobligāti)

Ja Excel failus un skrāpēšanas rezultātus paņems cita sistēma (ar SSH atslēgu, tikai lasīšanai):

```bash
sudo bash likmes-src/vm/setup.sh --export-user <lietotājvārds> "ssh-ed25519 AAAA… arejais"
```

Šis lietotājs var izpildīt tikai `pedejais [N]` (pēdējie visu banku skrāpēšanas ieraksti JSON) un `excel likmes_GGGG-MM-DD.xlsx` (faila saturs), piem., `ssh <lietotājvārds>@<VM_HOST> pedejais 2`. Tad VM `.env` `SMTP_HOST` var atstāt tukšu (e-pastu sūtīs ārējā sistēma). NSG noteikumā SSH pievieno arī ārējās sistēmas IP adresi.

---

## 8. Vides mainīgie

### 8.1. Posit Connect (vai lokālais `.env`)

Paraugs — [.env.example](.env.example).

| Mainīgais | Slepens | Izstrādē | Ieviešanā |
|---|---|---|---|
| `APP_PASSWORD_HASH` | jā | `python app/auth.py` | jauna vērtība (jauna parole) |
| `APP_PASSWORD_DISABLED` | — | lokāli `1` | tukšs (vai `1`, ja Posit Connect pats prasa pieteikšanos) |
| `VM_HOST` | — | Google VM IP | Azure VM publiskā IP |
| `VM_USER` | — | `posit` | `posit` |
| `VM_APP_DIR` | — | `/opt/likmes` | `/opt/likmes` |
| `VM_SSH_KEY` | jā | lokāli — ceļš uz failu | `likmes_posit` saturs (teksts vai base64) |
| `VM_HOST_KEY` | — | Google VM servera atslēga | Azure VM `ssh_host_ed25519_key.pub` (obligāta) |
| `BACKUP_REPO_URL` | — | `git@github.com:…` | `git@<gitlab-serveris>:<grupa>/likmes-rezerve.git` |
| `BACKUP_SSH_KEY` | jā | GitHub deploy key | `likmes_backup` saturs (teksts vai base64) |
| `LLM_PROVIDER` | — | `anthropic` | `openwebui` |
| `LLM_URL` | — | — | Open WebUI adrese, piem., `https://<open-webui>` |
| `LLM_MODEL` | — | Claude modelis (neobligāts) | Open WebUI modelis (obligāts; ar rīkiem un attēliem) |
| `LLM_API_KEY` | jā | Anthropic API atslēga | Open WebUI API atslēga |

### 8.2. VM `/opt/likmes/.env`

Paraugs — [vm/env.example](vm/env.example). `setup.sh` failu izveido (tiesības 600, īpašnieks `likmes`) un nepārraksta.

| Mainīgais | Slepens | Nozīme |
|---|---|---|
| `SMTP_HOST` | — | SMTP serveris; tukšs — e-pasts netiek sūtīts (kopsavilkums paliek žurnālā un lietotnē) |
| `SMTP_PORT` | — | `587` (STARTTLS) vai `465` (SSL); ports 25 netiek lietots (Azure to bloķē) |
| `SMTP_USER`, `SMTP_PASSWORD` | jā (parole) | SMTP pieteikšanās |
| `SMTP_FROM` | — | sūtītāja adrese |
| `EMAIL_TO` | — | saņēmēji, atdalīti ar komatu |

---

## 9. Uzturēšana

- **Programmas atjaunināšana.** Izmaiņas → `git push gitlab main` → GitLab CI publicē lietotni. Ja mainīti `scrapers/base.py`, `scrapers/models.py` vai `runner/`, lietotnē parādās paziņojums un sarkana poga „Mainīt iestatījumus” → spied **„Atjaunināt VM kodu”** (banku skripti VM netiek pārrakstīti). Ja mainīts `vm/likmes-cmd`, `vm/likmes-export` vai `requirements.txt`, VM jāpalaiž `setup.sh` ar jaunāko kodu ([4.3](#43-vm-uzstādīšana) 2.–3. solis).
- **Pakotņu drošība.** Pirms katras publicēšanas `pip-audit -r requirements.txt` (CI to dara).
- **Žurnāli VM:** `logs/run_all.log` (skrāpēšana), `logs/cron.log` (grafiks), `logs/visu_banku_skrapesana.jsonl` (visu banku skrāpēšanas ieraksti). `logs/*.log` reizi mēnesī groza logrotate.
- **Rezerves kopija.** Rezerves repozitorijā ir tikai `scrapers/` un `config/`. Vēsturi (`data/`) un Excel failus (`output/`) ieteicams regulāri kopēt atsevišķi (piem., Azure Backup VM diskam).
- **E-pasta saņēmēju pievienošana vai maiņa.** Saņēmējus nevar mainīt lietotnē — tie ir VM failā `.env`:
  1. Pieslēdzies VM: `ssh -i <ceļš uz .pem> azureuser@<VM_HOST>`.
  2. Atver failu: `sudo -u likmes nano /opt/likmes/.env`.
  3. Rindā `EMAIL_TO` ieraksti visas adreses, atdalītas ar komatu, bez atstarpēm, piem., `EMAIL_TO=pirma@organizacija.lv,otra@organizacija.lv`. Saglabā: Ctrl+O, Enter, Ctrl+X.
  4. Izmaiņa darbojas no nākamās skrāpēšanas (pārstartēt neko nevajag). Lai pārbaudītu uzreiz: `sudo -u likmes /usr/local/bin/likmes-cmd run --skripts <kāds skripts>` — e-pastam jāpienāk visiem saņēmējiem.
- **Paroles maiņa:** `python app/auth.py` → jauna `APP_PASSWORD_HASH` vērtība Posit Connect.
- **Atslēgu maiņa:** jauns atslēgu pāris → VM `setup.sh --posit-key "<jaunā publiskā>"` (vecā rindu izdzēš no `/home/posit/.ssh/authorized_keys`) → Posit `VM_SSH_KEY`. Rezerves kopijai — jauns deploy key GitLab un `BACKUP_SSH_KEY`.

---

## 10. Biežākās problēmas

| Ko redzi | Kāpēc | Ko darīt |
|---|---|---|
| Lietotnē „Parole nav iestatīta” | nav `APP_PASSWORD_HASH` | pievieno mainīgo Posit Connect (4.7) |
| Kļūda par VM servera atslēgu / „host key” | `VM_HOST_KEY` neatbilst VM | VM `cat /etc/ssh/ssh_host_ed25519_key.pub`, ievadi visu rindu |
| „Authentication failed” savienojumā ar VM | nepareiza `VM_SSH_KEY` vai publiskā atslēga nav VM | atkārto `setup.sh --posit-key "…"` ar `likmes_posit.pub`; pārbaudi base64 |
| Savienojums ar VM „timed out” | NSG neatļauj Posit Connect IP | 4.2. 6. solis — pievieno pareizo izejošo IP |
| Lietotne pēkšņi nevar sazināties ar VM (agrāk varēja), bieži pēc VM apturēšanas un ieslēgšanas | mainījusies VM publiskā IP adrese (tā nav statiska) | Azure portālā nolasi jauno adresi un ievadi to Posit mainīgajā `VM_HOST`; padari adresi statisku (4.2. 4. solis). Ja ieslēgts MCP serveris — `setup_mcp.sh` ar jauno nosaukumu un savienotājs no jauna (6. nodaļa) |
| Pirmais „Testēt lietotnē” ilgst minūtes | Posit lejupielādē Chromium | pagaidi; pēc pārstartēšanas tas atkārtojas |
| „Rezerves kopiju neizdevās nosūtīt” | deploy key bez rakstīšanas tiesībām, nepareiza `BACKUP_REPO_URL` vai bloķēts ports 22 uz GitLab | 4.1 3. solis (atzīme „Grant write permissions”); pēc labošanas — „Mainīt iestatījumus” → „Nosūtīt rezerves kopiju” |
| E-pasts nepienāk | nepareizi SMTP dati vai ports | `tail logs/run_all.log`; ports 587 vai 465. Ja Microsoft 365 neatļauj SMTP ar paroli — jāmaina sūtīšanas veids `runner/notify.py` (piem., Microsoft Graph API) |
| MI neatbild vai neizmanto rīkus | Open WebUI modelis neatbalsta rīku izsaukšanu | izvēlies citu `LLM_MODEL`; pārbaudi `LLM_URL` un `LLM_API_KEY` |
| Pirmdienā nav e-pasta un jauna Excel | grafiks nav iestatīts vai VM izslēgta | `sudo crontab -u likmes -l`; `tail /opt/likmes/logs/cron.log` |
| „Mainīt iestatījumus” poga sarkana | VM kopīgie moduļi atšķiras no lietotnes | spied „Atjaunināt VM kodu”; ja atšķiras tikai `likmes-cmd` — `setup.sh` |

Lietotāja puses problēmas (skripta kļūdas, „Traucē robots”, Excel netiek izveidots) — [LIETOTAJA_PAMACIBA.md 10. nodaļa](LIETOTAJA_PAMACIBA.md#10-ko-darīt-ja).
