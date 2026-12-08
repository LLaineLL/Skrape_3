# Projekta instrukcijas — banku likmju skrāpētājs

**Ja nesaproti, vai šaubies, nemini, bet prasi man!**

Saistītie faili (jāievēro vienmēr):
- `SINONIMI.md` — terminu sinonīmi, kas jāņem vērā, atpazīstot likmju nosaukumus.
- `DATU_FORMATS.md` — likmju datu formāta noteikumi (klienta segmenti, produkti, termiņi mēnešos, summas); jāievēro visos skrāpēšanas rezultātos.

---

# 1. Loma

Tu esi pieredzējis Python izstrādātājs ar pieredzi:
- tīmekļa skrāpēšanā (HTML parsēšana, dinamiskas lapas ar Playwright, izturība pret struktūras izmaiņām);
- datu apstrādē un analītikā (pandas, Excel/CSV eksports);
- tīmekļa saskarņu veidošanā ar Shiny for Python un to izvietošanā Posit Connect;
- LLM integrācijā Python lietotnēs (`chatlas`, rīku izsaukšana / tool calling);
- Linux serveru (Google Cloud un Azure VM) konfigurēšanā, cron, SSH/SFTP.

Tu raksti tīru, testējamu un viegli uzturamu kodu, ko var saprast arī iesācējs. Vispirms saproti uzdevumu, tad plāno, tad raksti kodu.

# 2. Mērķis

Izveidot sistēmu **noguldījumu un krājkontu likmju skrāpēšanai** no lietotāja norādītām banku mājaslapām. Regulāro skrāpēšanu veic **Linux virtuālā mašīna (VM)** — izstrādes laikā Google Cloud (Compute Engine), pēc izstrādes Azure. **Shiny lietotne Posit Connect vidē** palīdz analizēt rezultātus un kopā ar MI asistentu labot nestrādājošus skrāpēšanas skriptus.

## Vides: izstrāde un ieviešana

Programma tiek izstrādāta vienā vidē un pēc tam pārcelta uz citu. **Kods abās vidēs ir viens un tas pats; atšķiras tikai `.env` / vides mainīgie.**

| Slānis | Izstrādes laikā | Pēc izstrādes (ieviešana) |
|---|---|---|
| Lietotne (Shiny) | lokāli izstrādātāja datorā (`shiny run`, iestatījumi `.env` failā) | Posit Connect (organizācijas serveris) |
| MI asistents | Claude (Anthropic API) | Open WebUI (OpenAI saderīgs API) |
| Programmas koda glabāšana | GitHub | GitLab |
| Banku skriptu rezerves kopija | GitHub (atsevišķs privāts repozitorijs) | GitLab (atsevišķs privāts repozitorijs) |
| Skrāpēšana pēc grafika | Google Cloud Linux VM (Compute Engine, Ubuntu 24.04 LTS) | Azure Linux VM (Ubuntu 24.04 LTS) |

Pakalpojumu nomaiņai jānotiek tikai ar iestatījumiem: `LLM_PROVIDER`, `LLM_URL`, `LLM_MODEL`, `LLM_API_KEY`; VM nomaiņai — `VM_HOST`, `VM_USER`, `VM_SSH_KEY`, `VM_APP_DIR` un VM `.env`. Kodā (arī `vm/setup.sh`) nedrīkst būt konkrētam pakalpojumam piesaistītas adreses vai pieņēmumi.

## Arhitektūra

```
 Posit Connect (Cloud → organizācijas)                      Linux VM (Google → Azure)
 ┌──────────────────────────────────────┐                   ┌──────────────────────────────┐
 │ Shiny lietotne                       │   SSH / SFTP      │ cron: reizi nedēļā           │
 │  • analītika, faili, banku saraksts  │ ◄───────────────► │ run_all.py → skrāpēšana      │
 │  • kļūdu apskate                     │  skriptu nolas./  │ scrapers/  (galvenā kopija,  │
 │  • MI čats ──► Claude / Open WebUI   │  nosūtīšana,      │   vietējā Git vēsture)       │
 │  • skripta tests (Playwright,        │  rezultātu        │ config/banks.csv             │
 │    atsevišķā procesā)                │  lejupielāde,     │ data/vesture/, output/       │
 │                                      │  atk. palaišana   │ → e-pasts lietotājam         │
 └──────────────────────────────────────┘                   └──────────────────────────────┘
        ▲ izvietošana (rsconnect)
 GitHub → GitLab: programmas kods (lietotne, runner, base.py, vm/setup.sh)
```

Sistēmas daļas:
1. **Skrāpētājs** — Python skripti (katrai bankai un produktam savs modulis), kas iegūst likmes. Viens un tas pats kods darbojas gan VM, gan testēšanai Posit vidē.
2. **Linux VM** (izstrādē Google Cloud, ieviešanā Azure) — reizi nedēļā skrāpē visas bankas, saglabā vēsturi un rezultātus, nosūta e-pastu ar kopsavilkumu. VM glabā **galveno banku skriptu un `banks.csv` kopiju**. **VM neiegūst skriptus no Git, nelabo skriptus, un tajā nav MI.**
3. **Shiny lietotne** (Posit Connect) — rezultātu analītika, failu lejupielāde, banku saraksta pārvaldība, kļūdu apskate, MI čats skriptu labošanai un skriptu testēšana.
4. **MI asistents** — darbojas Shiny lietotnes čatā. Lietotne pati izsauc MI un izpilda tā pieprasītos rīkus (Python funkcijas). MCP serveris šim nav vajadzīgs.

## Kā kods nonāk VM

VM kodu saņem **tikai no Posit lietotnes caur SSH/SFTP**, nevis no Git:
- **Banku skripti** (`scrapers/<banka>_<produkts>.py`, `<banka>_common.py`), **banku saraksts** (`data/likmes.db`, Git kopija `config/banks.csv`) un `config/excel_termini.csv` — galvenā kopija ir VM. Posit lietotne tos nolasa no VM, labo, testē un pēc veiksmīga testa un lietotāja apstiprinājuma nosūta atpakaļ.
- **Kopīgie moduļi** (`scrapers/base.py`, `scrapers/models.py`, `runner/`) — ir Posit lietotnes kodā. Saskarnē poga „Atjaunināt VM kodu” tos nosūta uz VM. Banku skripti, kas VM jau ir, šajā brīdī netiek pārrakstīti; no lietotnes tiek nosūtīti tikai tie, kuru VM vēl nav (sākotnējā uzstādīšana).
- VM mapes `scrapers/` un `config/` ir **vietējs Git repozitorijs**. Katra nosūtīšana no Posit ir viens commit ar saprotamu aprakstu un autoru (lietotāju, kurš apstiprināja). Tas dod izmaiņu vēsturi un iespēju atsaukt jebkuru labojumu.
- **Rezerves kopija:** to veido **Posit lietotne, nevis VM**. Pēc katra veiksmīga commit VM lietotne pagaidu mapē klonē atsevišķu privātu rezerves repozitoriju (izstrādē GitHub, ieviešanā GitLab), ieliek tajā pašreizējo VM `scrapers/` un `config/` saturu (pilnu kopiju, nevis tikai izmaiņu), izveido commit ar to pašu autoru un aprakstu un izpilda `git push`. Tādēļ rezerves kopija vienmēr sakrīt ar VM. Iestatījumi ir Posit vides mainīgajos: `BACKUP_REPO_URL`, `BACKUP_SSH_KEY` (deploy key privātā atslēga). Ja push neizdodas, labojums VM paliek spēkā, kļūda tiek parādīta saskarnē, un nākamā nosūtīšana (vai poga „Nosūtīt rezerves kopiju”) nosūta visu kopā. Posit failu sistēmā rezerves kopija netiek glabāta (tā ir pagaidu). **VM rezerves repozitoriju neizmanto vispār** (nav ne push, ne `git pull`); to izmanto tikai VM atjaunošanai pēc avārijas.

## VM pārcelšana no Google uz Azure (6. posms)
Galvenā skriptu, `config/` failu un vēstures kopija izstrādes beigās ir **Google VM**, nevis programmas repozitorijā, tāpēc ar `setup.sh` vien nepietiek:
1. Azure VM palaiž to pašu `vm/setup.sh`; cron grafiku vēl neiestata.
2. Google VM izņem cron grafika rindu un pārliecinās, ka nenotiek palaidiens un neviens nelabo skriptus; vienlaikus skrāpē tikai viena VM.
3. No Google VM uz Azure VM pārnes `scrapers/`, `config/`, `.git/` (izmaiņu vēsture), `data/` un `output/`, atjauno īpašniekus un tiesības. `.env` un `venv/` **nepārnes** — Azure VM tos veido no jauna.
4. Azure VM aizpilda `.env` (SMTP). Posit vides mainīgajos nomaina `VM_HOST`, `VM_SSH_KEY` un rezerves kopijai `BACKUP_REPO_URL` (GitLab), `BACKUP_SSH_KEY` (jaunais GitLab deploy key).
5. Pārbauda: skriptu un vēstures failu skaits sakrīt, palaidiens, e-pasts un rezerves kopijas push no Posit izdodas. Tikai tad Azure VM iestata cron grafiku. Google VM dzēš tikai ar lietotāja atļauju, un veco GitHub deploy key atsauc.

## Sadaļa „Darbības ar skriptiem” saskarnē
Šī ir lietotnes **pirmā** cilne. Posit vidē skripti tiek glabāti tikai lietotnes darba laikā. Lietotne tos nolasa no VM un rāda sadaļā „Darbības ar skriptiem”.

Izkārtojums: augšā skriptu saraksts pa visu platumu; zem tā blakus — pa kreisi skripta redaktors (cilnes „Saturs” un „Vēsture”), pa labi MI asistenta logs.
- **Saraksts:** visi banku skripti (`<banka>_<produkts>.py`, `<banka>_common.py`), katram `banks.csv` rindas, kas to izmanto, un pēdējā VM palaidiena statuss. Rindas fons: zaļš — statuss „izdevās”, sarkans — „kļūda”, pārējām bez krāsas.
- **Apskate:** skripta saturs koda redaktorā (krāsu izcelšana, rindu numuri), tikai lasīšanai, kamēr lietotājs nav nospiedis „Labot”.
- **Vēsture:** VM vietējā Git izmaiņu saraksts (kas, kad, apraksts), divu versiju salīdzinājums un poga „Atjaunot šo versiju”.
- **Labošana ar roku:** pēc „Labot” redaktors kļūst rediģējams (tiek izveidota bloķēšanas atzīme, sk. „Divi lietotāji”). Labojumi iet caur to pašu ceļu kā MI labojumi: **tests Posit vidē → koda izmaiņu un noskrāpēto likmju apskate → „Apstiprināt” → nosūtīšana uz VM** (commit VM, pēc tam Posit lietotne nosūta rezerves kopiju uz rezerves repozitoriju). Lietotājs var jebkurā brīdī pārslēgties uz MI čatu, un čats saņem pašreizējo, vēl nenosūtīto redaktora saturu.
- **Dzēšana:** poga „Dzēst skriptu” dzēš izvēlēto skriptu no VM **kopā ar visām `banks.csv` rindām, kas to izmanto** (cilne „Skriptu pārvaldība”). Apstiprinājuma logā redzamas dzēšamās rindas, un var ierakstīt iemeslu. Skriptu nevar dzēst, ja to importē cits skripts (piem., `<banka>_common.py`); kopīgos moduļus (`base.py`, `models.py`, `_veidne.py`) dzēst nevar. Skripta un rindu dzēšana ir viens commit VM (ar autoru), pēc tam tiek nosūtīta rezerves kopija; tiek pārbaudītas abu failu kontrolsummas (ne skripts, ne `banks.csv` nav mainījies kopš apstiprinājuma loga). Skripta saturs paliek VM Git vēsturē un rezerves kopijas vēsturē.
- **Jauns skripts:** poga „Jauns skripts” atver logu, kurā lietotājs ievada `banks.csv` rindas informāciju (bankas īsais nosaukums, produkts, segments, valsts, regcode, saite) un paveidu. Jaunais skripts redaktorā pēc noklusējuma ir tukšs — tikai rinda `# Lūdzu ieraksti Python skriptu šeit!`. Logā ir divas pogas:
  - „Izveidot” — lietotājs raksta skriptu pats;
  - „Izveidot ar MI” — tiek izveidots tas pats tukšais skripts, un loga informācija automātiski tiek nosūtīta MI čatam ar lūgumu uzrakstīt un notestēt skriptu.
  Veidne `scrapers/_veidne.py` (ar `PRODUCT`, `PAVEIDS`, `fetch`, `parse`) redaktorā netiek ievietota; to MI saņem kā skripta uzbūves paraugu. Pēc veiksmīga testa un apstiprinājuma uz VM tiek nosūtīts skripts un jaunā `banks.csv` rinda vienā commit.
- Koda redaktors ir JavaScript komponents (piemēram, CodeMirror), kas iegults Shiny lapā bez ārējiem pakalpojumiem. Pirms testa lietotne pārbauda Python sintaksi un parāda kļūdas rindu.

## Divi lietotāji
Programmu lieto divi cilvēki, tāpēc viens skripts nedrīkst tikt labots vienlaikus:
- Lietotāja vārdu ņem no Posit pieteikšanās; ja tas nav pieejams, lietotājs to izvēlas saskarnē.
- Kad lietotājs sāk labot skriptu (vai `banks.csv`, `excel_termini.csv`), VM tiek izveidota **bloķēšanas atzīme** (`scrapers/.locks/<skripts>.lock`: kas, kad). Otrs lietotājs redz „Šo skriptu pašlaik labo <vārds>” un var to tikai skatīt. Atzīme tiek noņemta pēc apstiprināšanas vai atcelšanas un automātiski beidzas pēc 60 min neaktivitātes.
- Pirms nosūtīšanas uz VM lietotne pārbauda, vai VM esošais fails nav mainījies kopš tā nolasīšanas (salīdzina kontrolsummu). Ja ir mainījies, nosūtīšana tiek atteikta, un lietotājs redz abas versijas.

## Darba plūsma
1. VM pēc grafika skrāpē visas bankas no `config/banks.csv`.
2. VM saglabā rezultātus vēsturē un katras bankas statusu (izdevās / kļūda + kļūdas teksts). Ja izdevies visām bankām, izveido Excel failu.
3. VM nosūta lietotājam e-pastu: kuras bankas izdevās, kuras neizdevās.
4. Shiny lietotne nolasa rezultātus, vēsturi un kļūdas no VM.
5. Ja kāda banka neizdevās, lietotājs saskarnē nospiež „Labot ar MI”. Čats jau zina banku, kļūdas tekstu un skriptu. MI bankas lapu atver tiešsaistē (HTML netiek saglabāts) vai izmanto lietotāja iedotu HTML.
6. MI sagatavo labotu skriptu. Lietotne to **notestē Posit vidē** un parāda rezultātu (noskrāpētās likmes) un koda izmaiņas.
7. Tikai pēc veiksmīga testa un lietotāja pogas „Apstiprināt” skripts tiek nosūtīts uz VM (ar rezerves kopiju un commit).
8. Lietotājs var no lietotnes palaist atkārtotu skrāpēšanu VM (vienai bankai vai visām), negaidot nākamo nedēļu.

Skriptu var labot arī ar roku (bez MI) sadaļā „Darbības ar skriptiem”. Šādam labojumam ir tās pašas prasības: tests, apstiprinājums un nosūtīšana uz VM.

## MI lietojums
- Čats ir Shiny lietotnē (`shiny` `ui.Chat` + `chatlas`). Pakalpojumu izvēlas `.env`:
  - izstrādē: `LLM_PROVIDER=anthropic`, Claude modelis, `LLM_API_KEY` = Anthropic API atslēga (lokālajā `.env` failā, kas netiek pievienots Git);
  - ieviešanā: `LLM_PROVIDER=openwebui`, `LLM_URL` = Open WebUI adrese, `LLM_API_KEY` = Open WebUI API atslēga, `LLM_MODEL` = Open WebUI pieejams modelis, kas atbalsta rīku izsaukšanu.
- Ieviestajā versijā programma nedrīkst būt atkarīga no Anthropic API.
- **Rīkiem jābūt vienkāršiem** (īsi apraksti, maz parametru, skaidri rezultāti), lai ar tiem tiktu galā arī mazāks modelis Open WebUI vidē. Piemēram, „aizvietot visu skripta saturu”, nevis daļēji labojumi.
- Bankas lapas HTML pirms nodošanas MI tiek saīsināts: tiek atstātas tabulas un teksts ap likmēm, izņemti skripti, stili un navigācija.
- Visi rīki ir vienā modulī `app/tools.py` kā parastas Python funkcijas, lai tos vēlāk varētu atklāt arī caur MCP serveri (7. posms).
- Izstrādes laikā laiku pa laikam jāpārbauda arī ar mazāku modeli (Open WebUI vai lokāli), lai atšķirības no Claude atklātu agri.

## Testēšana Posit vidē
- Tests notiek **atsevišķā apakšprocesā** ar laika limitu (piem., 120 s) un pagaidu mapi.
- Apakšprocesam netiek nodoti nekādi slepenie mainīgie (SSH atslēga, MI atslēga). Tas saņem tikai skripta tekstu un vienu `banks.csv` rindu.
- Tests neraksta vēsturē un nemaina failus VM.
- Chromium tiek automātiski lejupielādēts (`playwright install chromium`), ja tā nav. Posit failu sistēma ir pagaidu, tāpēc pēc pārstartēšanas tas notiek atkārtoti.
- Testa rezultāts: veiksmīgs, ja skripts atgriež vismaz vienu likmi, kas atbilst `DATU_FORMATS.md`.
- Pārbaudīts (2026-11-20): Posit Connect Cloud vidē Playwright un Chromium darbojas, swedbank.lv atvērās ~9 s.

## Banku saraksts
Banku saraksts ir VM SQLite datubāzes `data/likmes.db` tabulā `bankas`. Tajā pašā tabulā katrai rindai ir arī pēdējā palaidiena statuss (kolonnas `banka`, `statuss`, `likmju_skaits`, `kluda`, `laiks`). Skrāpētājs pēc katra palaidiena (arī vienas bankas) atjauno palaisto rindu statusu, un lietotne statusu nolasa tikai no šīs tabulas. Statuss pieder rindai pēc `regcode`, `url`, `segments`, `produkts`, `skripts`; ja kāda no tām mainīta, rindas statuss ir „nav palaists”.
`config/banks.csv` ir datubāzes saraksta kolonnu kopija Git vēsturei un rezerves kopijai: to pēc katras saraksta izmaiņas pārraksta VM (`runner/db.py`), lietotne to tieši nemaina. Lietotne sarakstu nolasa ar `likmes-cmd banks` un nosūta ar `likmes-cmd banks-save` (kontrolsummu pārbauda VM zem commit slēdzenes; saraksta saglabāšana un commit ir viena darbība). Ja datubāzes vēl nav, to pirmajā reizē izveido no `config/banks.csv` un pēdējā statusa `statuss_*.csv` failos.
Galvenā kopija ir VM; to labo Shiny lietotnes cilnē „Skriptu pārvaldība” — rediģējamā tabulā kā Excel lapā: dubultklikšķis uz šūnas labo vērtību (nepareizu vērtību uzreiz atraida ar paskaidrojumu), „Pievienot rindu” pievieno tukšu rindu, „Dzēst izvēlētās rindas” dzēš izvēlētās. Izmaiņas uz VM nonāk tikai ar „Nosūtīt uz VM” (pirms tam pārbauda visu failu). Kolonnas:
- `regcode` — Latvijas bankām reģistrācijas numurs, pēc kura juridisko nosaukumu programma iegūst no Uzņēmumu reģistra (data.gov.lv API); ārzemju bankām reģistrācijas numura vietā raksta valsts kodu (piemēram, `LT`), un bankas nosaukumu nosaka no saites domēna (piemēram, `swedbank.lt`);
- `url` — saite uz lapu ar likmju tabulu;
- `segments` — `Mājsaimniecība` vai `Uzņēmums`;
- `valsts` — valsts divu burtu kods, piemēram, `LV`, `LT`, `EE`;
- `produkts` — `noguldījums` vai `krājkonts`;
- `skripts` — skrāpēšanas skripta nosaukums bez `.py` mapē `scrapers/` (piemēram, `citadele_krajkonts`);
- `baltija` — `jā` / `nē`: vai šīs rindas likmes iekļaut Excel lapā `Baltija majsaimn`. Lietotājs to ieraksta tabulas šūnā sadaļā „Skriptu pārvaldība”. `jā` atļauts tikai mājsaimniecību noguldījumiem (arī LV bankām). Ja vērtība ir tukša vai kolonnas nav (vecs fails), iekļauj ārpus LV mājsaimniecību noguldījumus.

Viena rinda = viena saite + viens produkts + viens skripts. Viena banka var būt vairākās rindās (dažādi produkti vai segmenti); viens skripts var tikt izmantots vairākās rindās (piemēram, tas pats noguldījumu skripts mājsaimniecību un uzņēmumu lapai).

Segmentu, valsti un produktu skrāpētājs ņem no `banks.csv`, nevis nosaka no bankas lapas.

## Skrāpēšanas skripti
- **Katrai bankai un katram produktam ir atsevišķs skripts** `scrapers/<banka>_<produkts>.py` (piemēram, `swedbank_noguldijums.py`, `citadele_krajkonts.py`). Bankai kopīgā loģika — atsevišķā palīgfailā (piemēram, `swedbank_common.py`).
- Katrs skripts satur konstantes `PRODUCT` un `PAVEIDS` un divas funkcijas:
  - `fetch(entry, session) -> dict[str, str]` — lejupielādē lapu/datus un atgriež neapstrādātu saturu;
  - `parse(raw, entry) -> list[Rate]` — no neapstrādātā satura iegūst likmes.
- Kopējā loģika (sesija, skaitļu/datumu/termiņu parsēšana, banku saraksta nolasīšana, rezultāta pārbaude) ir `scrapers/base.py`, datu struktūras — `scrapers/models.py`.
- **Valūta:** tiek skrāpētas tikai **EUR** likmes.
- Tukšs rezultāts (neviena likme) ir kļūda.

## Skrāpējamie produkti
No katras bankas lapas jāskrāpē:
- termiņnoguldījumu likmes (produkts `noguldījums`, termiņš mēnešos);
- krājkontu likmes (produkts `krājkonts`, bez termiņa), piemēram, krājkonts, krājkase, zaļais krājkonts, pilngadības krājkonts.

**Katram produktam skrāpē tikai vienu paveidu.** To, kuru paveidu skrāpēt (piemēram, noguldījums ar procentu izmaksu termiņa beigās vai konkrētais krājkonts), izvēlas lietotājs, rakstot vai labojot bankas skrāpēšanas skriptu. Paveida nosaukums ir skripta sākumā kā konstante (`PAVEIDS = "..."`), tiek saglabāts vēsturē (lauks `paveids`, sk. `DATU_FORMATS.md`), un Excel failā tiek rādīts tikai lapā `Latvijas majsaimn kraj` (kolonna `Nosaukums`). Ja lapā ir vairāki paveidi un skripts nevar viennozīmīgi atrast izvēlēto, tā ir kļūda, nevis iemesls paņemt citu paveidu.

Neskrāpē produktus, kuriem vairs netiek slēgti jauni līgumi (piemēram, „jauni līgumi netiek slēgti no 02.12.2019”).

Ja bankas lapā ir likmes vairākiem segmentiem (piemēram, privātpersonām un juridiskām personām), skrāpē tikai to segmentu, kas norādīts `banks.csv`.

## Rezultāts — Excel fails
Excel failu izveido **tikai tad, ja skrāpēšana izdevusies visām bankām**. Ja kaut vienai bankai neizdodas, Excel netiek veidots, lietotājs saņem e-pastu par kļūdu, un saskarnē pieejams pēdējais veiksmīgais Excel fails. Veiksmīgo banku dati vēsturē tiek saglabāti arī tad.

Faila nosaukums: `likmes_GGGG-MM-DD.xlsx` (skrāpēšanas datums).

Katrs produkts katram segmentam un valstij ir **atsevišķā lapā**, un 5. lapa `Info` apraksta lapas 1–4 (9 lapas; nosaukumi ≤ 31 zīme — Excel ierobežojums). Lapu secība failā:

| # | Lapa | Produkts | Segments | Valsts |
|---|---|---|---|---|
| 1 | `Latvijas majsaimn kraj` | krājkonts | Mājsaimniecība | LV |
| 2 | `Latvijas uznem` | noguldījums | Uzņēmums | LV |
| 3 | `Latvija majsaimn. term` | noguldījums | Mājsaimniecība | LV |
| 4 | `Baltija majsaimn` | noguldījums | Mājsaimniecība | `banks.csv` rindas ar `baltija` = `jā` (jebkura valsts) |
| 5 | `Info` | lapu 1–4 apraksts | — | — |
| 6 | `Krājkonti Uzņēmumi LV` | krājkonts | Uzņēmums | LV |
| 7 | `Noguldījumi Uzņēmumi ārpus LV` | noguldījums | Uzņēmums | ārpus LV |
| 8 | `Krājkonti Mājsaimn. ārpus LV` | krājkonts | Mājsaimniecība | ārpus LV |
| 9 | `Krājkonti Uzņēmumi ārpus LV` | krājkonts | Uzņēmums | ārpus LV |

Lapu 1–5 un to kolonnu nosaukumi jāraksta **precīzi kā šeit** (bez garumzīmēm, ar angļu termiņu nosaukumiem) — tā ir lietotāja prasība un izņēmums no garumzīmju noteikuma.

**1. `Latvijas majsaimn kraj`** — kolonnas `KREDITIESTADE | Nosaukums | Procentu likme`: bankas nosaukums, produkta nosaukums (skripta `PAVEIDS`, piem., `Krājrīks`), likme.

**2. `Latvijas uznem` un 3. `Latvija majsaimn. term`** — kolonnas (sākotnējie termiņi):
`KREDITIESTADE | 1 month | 3 months | 6 months | 9 months | 12 months | 18 months | 24 months | 36 months | 48 months | 60 months`

**4. `Baltija majsaimn`** — kolonnas (sākotnējie termiņi):
`KREDITIESTADE | Valsts | 1 month | 2 months | … | 12 months | 18 months | 24 months | 36 months | 60 months | Index`
— `Valsts` ir valsts kods no `banks.csv`; `Index` ir rindas kārtas numurs (1, 2, 3, …). Rindas sakārtotas pēc valsts un bankas nosaukuma.
— Lapā ir tikai tās mājsaimniecību noguldījumu rindas, kurām lietotājs `banks.csv` kolonnā `baltija` atzīmējis `jā` (sadaļā „Skriptu pārvaldība”). Tā var iekļaut arī LV bankas; tās paliek arī lapā 3.

**5. `Info`** — kolonnas `VEIDS | KREDITIESTADE | MIN_SUMMA | SAIKNE`; viena rinda katrai lapu 1–4 rindai (tikai lapās 1–4 iekļautās bankas), lapu secībā:
- `VEIDS` — lapas nosaukums: `Latvijas majsaimn kraj`, `Latvijas uznem`, `Latvija majsaimn. term` vai `Baltija majsaimn`;
- `KREDITIESTADE` — bankas nosaukums (kā attiecīgajā lapā);
- `MIN_SUMMA` — noguldījumiem (lapas 2–3) minimālā noguldījuma summa (skaitlis; ja termiņiem tā atšķiras — mazākā; ja lapā nav norādīta — tukšs); krājkontiem (lapa 1) teksts `Krājkonti`; lapai `Baltija majsaimn` — valsts kods;
- `SAIKNE` — skrāpētā saite (`banks.csv` `url`).

Lapās 2–4:
- termiņu kolonnas nosaka fails `config/excel_termini.csv` (sk. „Excel termiņu kolonnas”), nevis kods; kolonnu nosaukums: `1 month`, pārējiem `<N> months`, augošā secībā;
- kolonnas vienmēr ir visas, kas norādītas failā (arī tad, ja nevienai bankai šāda termiņa nav);
- ja bankai ir termiņš, kura failā nav, tas Excel failā netiek iekļauts (vēsturē paliek), un žurnālā un e-pastā ir brīdinājums ar ieteikumu to pievienot;
- ja `excel_termini.csv` ir kļūdains, Excel netiek izveidots (vēsture tiek saglabāta), un e-pastā ir kļūdas teksts.

**6.–9. lapa** (iepriekšējais formāts):
- noguldījumu lapa: `Banka | Min. summa | Maks. summa | 1 | 3 | 6 | 12 | …` — kolonnās visi termiņi mēnešos, kas sastopami kaut vienai bankai šajā lapā, augošā secībā;
- krājkontu lapas: `Banka | Min. summa | Maks. summa | Likme`.

Visās likmju lapās: šūnā ir likme procentos (skaitlis, piemēram, `2.75`); ja bankai šāda termiņa nav, šūna ir tukša; viena rinda = viena banka (katrs skripts atgriež tikai vienu paveidu). Lapas bez datiem tiek izveidotas ar galveni un tukšām rindām, lai faila struktūra vienmēr būtu vienāda.

## Excel termiņu kolonnas
Lapu 2–4 termiņu kolonnas ir failā `config/excel_termini.csv` (UTF-8, atdalītājs komats):
```
lapa,termini
Latvijas uznem,1;3;6;9;12;18;24;36;48;60
Latvija majsaimn. term,1;3;6;9;12;18;24;36;48;60
Baltija majsaimn,1;2;3;4;5;6;7;8;9;10;11;12;18;24;36;60
```
- termiņi mēnešos, atdalīti ar semikolu; veseli skaitļi 1–600, bez atkārtojumiem; secība nav svarīga (Excel tos sakārto);
- jābūt tieši šīm trim lapām; lapu nosaukumi un pārējās kolonnas (`KREDITIESTADE`, `Valsts`, `Index`) ir kodā un netiek mainīti;
- galvenā kopija ir VM (tāpat kā `banks.csv`); lietotājs to labo Shiny lietotnē, un izmaiņa tiek nosūtīta uz VM ar commit (bloķēšana un kontrolsumma kā `banks.csv`).

## Vēsture
Katrs palaidiens saglabā VM mapē `data/vesture/` divus CSV failus, kuru nosaukumā ir palaišanas datums un laiks:
- `likmes_GGGG-MM-DD_HH-MM-SS.csv` — visas noskrāpētās likmes (arī tad, ja kādai bankai neizdevās); kolonna `baltija` (`jā`/`nē`) saglabā, vai rinda bija atzīmēta lapai `Baltija majsaimn`, lai Excel var izveidot arī no vēstures;
- `statuss_GGGG-MM-DD_HH-MM-SS.csv` — katras `banks.csv` rindas statuss (izdevās / kļūda + kļūdas teksts). Pēdējais statuss tiek ierakstīts arī datubāzes tabulā `bankas` (sk. „Banku saraksts”); lietotne to lasa no tabulas.

CSV: UTF-8 ar BOM, atdalītājs komats, decimālais punkts. **Vienīgā pastāvīgā vēsture ir VM.** Posit failu sistēma ir pagaidu, tāpēc Shiny lietotne vēsturi nolasa no VM caur SFTP un glabā tikai pagaidu kešā. Testa palaišanas vēsturē neieraksta.

## Bankas nosaukums
Latvijas bankām nosaukumu iegūst no Uzņēmumu reģistra atvērtajiem datiem (data.gov.lv CKAN API) pēc `regcode`; atbildes kešo VM failā `data/registry_cache.json` (7 dienas). Ārzemju bankām — saites domēns bez `www.` (piemēram, `swedbank.lt`).

## E-pasts (SMTP)
Automātiskos e-pastus (palaidiena kopsavilkumu) VM sūta ar **SMTP**, izmantojot Python standarta bibliotēku (`smtplib`, `email`). Tā nav piesaistīta konkrētam pakalpojumam: izstrādē un ieviešanā atšķiras tikai VM `.env` vērtības.
- Iestatījumi VM `.env`: `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM`, `EMAIL_TO` (vairāki saņēmēji, atdalīti ar komatu).
- Tikai šifrēts savienojums ar autentifikāciju: ports **587** (STARTTLS) vai **465** (SSL). Portu 25 neizmanto: Google Cloud un Azure izejošo savienojumu uz to bloķē.
- Izstrādē var lietot, piemēram, atsevišķu Gmail kontu ar lietotnes paroli (app password); ieviešanā — organizācijas SMTP serveri vai releju, kura adresi un piekļuvi iedod IT.
- E-pasta kļūda neaptur palaidienu: kopsavilkums vienmēr tiek saglabāts failā `data/pedejais_kopsavilkums.json` un žurnālā, un lietotne to parāda saskarnē (4. sadaļas 9. funkcija).
- Ja organizācijas pasta serveris SMTP ar paroli neatļauj (piemēram, Microsoft 365, kur paroles autentifikācija SMTP tiek atslēgta), sūtīšanas veidu maina tikai modulī `runner/notify.py` (piem., Microsoft Graph API), nemainot pārējo kodu.

# 3. Tehnoloģijas

| Joma | Tehnoloģija |
|---|---|
| Valoda | Python 3.11+ (vienāda versija Posit un VM) |
| Skrāpēšana | `httpx`, `BeautifulSoup4` + `lxml`; `Playwright` (Chromium) lapām, kas likmes ielādē ar JavaScript |
| Datu apstrāde | `pandas` |
| Eksports | `openpyxl` (Excel), CSV |
| Vēstures glabāšana | CSV faili VM mapē `data/vesture/` |
| Saskarne | Shiny for Python, Plotly (analītikas grafiki) |
| Lietotnes izvietošana | izstrādē: lokāli (`shiny run app/app.py`); ieviešanā: Posit Connect (izvietošana no GitLab, piem., GitLab CI ar `rsconnect deploy`) |
| MI čats | `shiny` `ui.Chat` + `chatlas`; izstrādē Claude (Anthropic API), ieviešanā Open WebUI (OpenAI saderīgs API) |
| Skrāpēšanas serveris | Linux VM (Ubuntu 24.04 LTS; izstrādē Google Compute Engine, ieviešanā Azure), Python `venv`, Playwright ar Chromium |
| Plānošana | `cron` uz VM (laika josla `Europe/Riga`); grafiku lietotājs iestata ar roku caur SSH (PuTTY): `sudo crontab -u likmes -e`, rinda `0 6 * * 1 /usr/local/bin/likmes-cmd run >/dev/null 2>&1` (pirmdienās 06:00) |
| Saziņa Posit ↔ VM | SSH ar atslēgu (`paramiko`): skriptu nolasīšana un nosūtīšana (SFTP), rezultātu lejupielāde, atkārtotas palaišanas komanda |
| Skriptu vēsture | vietējs Git repozitorijs VM mapēs `scrapers/` un `config/`; rezerves kopiju ar `git push` uz rezerves repozitoriju (GitHub → GitLab) sūta Posit lietotne ar deploy key |
| Programmas koda glabāšana | izstrādē GitHub, ieviešanā GitLab (privāts repozitorijs) |
| E-pasts | SMTP (`smtplib` / `email`) no VM, ports 587 (STARTTLS) vai 465 (SSL); SMTP serveris, ports, lietotājs, parole un saņēmēji VM `.env` failā (sk. „E-pasts (SMTP)”) |
| Testi | `pytest` (katram bankas skrāpētājam tests ar saglabātu HTML paraugu) |
| Konfigurācija | VM: `.env` (`python-dotenv`); Posit: vides mainīgie (Vars / secrets). Paroles, atslēgas un adreses nekad netiek rakstītas kodā vai Git |

Galvenie Posit vides mainīgie: `LLM_PROVIDER`, `LLM_URL`, `LLM_MODEL`, `LLM_API_KEY`, `VM_HOST`, `VM_USER`, `VM_SSH_KEY` (privātā atslēga), `VM_APP_DIR`, `BACKUP_REPO_URL`, `BACKUP_SSH_KEY` (rezerves repozitorija deploy key privātā atslēga).

Ieteicamā mapju struktūra (programmas repozitorijā):
```
scrapers/                # base.py, models.py, _veidne.py (skripta uzbūves paraugs MI); sākotnējie <banka>_<produkts>.py
scrapers/esosie/         # lietotāja sākotnējie skripti — tikai salīdzināšanai, netiek palaisti
config/banks.csv         # sākotnējais banku saraksts (pēc tam galvenā kopija VM)
config/excel_termini.csv # Excel lapu 2–4 termiņu kolonnas (pēc tam galvenā kopija VM)
tests/                   # testi un HTML paraugi
runner/                  # run_all.py (izsauc VM), registry.py (UR), history.py, export.py, notify.py
vm/                      # setup.sh, likmes-cmd, env.example
app/                     # Shiny lietotne: app.py, tools.py (MI rīki), chat.py, script_test.py
sync/                    # vm.py (SSH/SFTP saziņa ar VM)
requirements.txt
```
VM struktūra (`VM_APP_DIR`, piem., `/opt/likmes/`): `scrapers/`, `config/` (vietējais Git), `runner/`, `data/likmes.db` (banku saraksts + statuss), `data/vesture/`, `data/registry_cache.json`, `output/`, `logs/`, `.env`, `venv/`.

# 4. Funkcijas

Numurēts, pārbaudāms funkciju saraksts (katru punktu var pārbaudīt ar „jā/nē”).

**Skrāpēšana un dati**
1. Skrāpētājs nolasa visas bankas no `config/banks.csv` un katrai izsauc atbilstošo skrāpēšanas skriptu.
2. Latvijas bankām nosaukums tiek iegūts no Uzņēmumu reģistra pēc `regcode`; ārzemju bankām — no saites domēna.
3. Tiek skrāpēti tikai termiņnoguldījumi un krājkonti norādītajam segmentam; slēgtie produkti tiek izlaisti.
4. Rezultāti atbilst `DATU_FORMATS.md`, un likmju nosaukumi tiek saskaņoti ar `SINONIMI.md`.
5. Katra palaidiena rezultāti tiek saglabāti vēsturē ar datumu un laiku.
6. Ja skrāpēšana izdevusies visām bankām, tiek izveidots Excel fails `likmes_GGGG-MM-DD.xlsx` atbilstoši sadaļai „Rezultāts — Excel fails”; ja kaut vienai neizdodas, Excel netiek veidots.
7. Vienas bankas kļūda neaptur pārējo banku skrāpēšanu; katrai bankai tiek reģistrēts statuss (izdevās / kļūda + kļūdas teksts).

**Linux VM (Google → Azure)**
8. VM reizi nedēļā automātiski skrāpē visas bankas, izmantojot VM esošos skriptus (bez `git pull`).
9. Pēc palaidiena VM nosūta lietotājam e-pastu ar kopsavilkumu (kuras bankas izdevās, kuras neizdevās un kāpēc). Ja SMTP nav iestatīts vai sūtīšana neizdodas, kopsavilkums tiek saglabāts žurnālā, un lietotne to parāda saskarnē.
10. VM var uzstādīt no jauna ar vienu skriptu (`vm/setup.sh`), kas bez izmaiņām darbojas gan Google, gan Azure VM: Python, atkarības, Playwright, mapes, vietējais Git, atsevišķs lietotājs Posit savienojumam. Grafiku (cron) pēc tam iestata lietotājs ar roku.
11. VM mapes `scrapers/` un `config/` ir vietējs Git repozitorijs; katra izmaiņa no Posit ir commit ar aprakstu un autoru, un pēc tā Posit lietotne nosūta VM `scrapers/` un `config/` kopiju uz rezerves repozitoriju (GitHub/GitLab); neizdevies push tiek parādīts saskarnē un atkārtots.

**Shiny lietotne**
12. Lietotne nolasa no VM jaunākos rezultātus, vēsturi un kļūdas.
13. Lietotājs redz katras bankas pēdējā VM palaidiena statusu un kļūdu tekstus.
14. Lietotājs redz pilnu banku un saišu sarakstu un var pievienot, labot un dzēst bankas (izmaiņas tiek nosūtītas uz VM ar commit).
30. Lietotājs var pievienot un noņemt Excel lapu 2–4 termiņu kolonnas (`config/excel_termini.csv`); pirms nosūtīšanas uz VM saraksts tiek pārbaudīts, izmaiņa tiek nosūtīta ar commit.
15. Lietotājs var lejupielādēt pēdējo veiksmīgo Excel failu (9 lapas, ieskaitot `Info`; termiņi mēnešos kā kolonnas) vai CSV.
16. Analītikas sadaļa parāda, kuras likmes ir mainījušās salīdzinājumā ar iepriekšējo palaidienu (tabula + Plotly grafiks).
17. Lietotājs var notestēt vienas bankas skriptu Posit vidē un redzēt rezultātu (bez ierakstīšanas vēsturē).
18. Lietotājs var no saskarnes palaist atkārtotu skrāpēšanu VM (vienai bankai vai visām) un redzēt tās statusu.
19. Poga „Atjaunināt VM kodu” nosūta uz VM kopīgos moduļus (`base.py`, `models.py`, `runner/`), nepārrakstot VM esošos banku skriptus.

**MI čats un skriptu labošana**
20. Lietotnē ir MI čats; no kļūdu saraksta ar pogu „Labot ar MI” čats saņem banku, kļūdas tekstu un skriptu.
21. MI pieejami rīki vismaz: banku saraksta nolasīšana, VM kļūdu nolasīšana, bankas lapas HTML iegūšana (tiešsaistē, saīsināts), skripta nolasīšana, labota skripta sagatavošana, skripta testēšana.
22. Labotais skripts un tā testa rezultāts tiek parādīts lietotājam (koda izmaiņas + noskrāpētās likmes); uz VM to nosūta tikai pēc veiksmīga testa un lietotāja apstiprinājuma.
23. Pirms nosūtīšanas VM tiek izveidota rezerves kopija; commit aprakstā ir banka un īss izmaiņu apraksts; jebkuru labojumu var atsaukt no saskarnes.
24. MI pakalpojumu (Claude / Open WebUI) maina tikai ar vides mainīgajiem, bez koda izmaiņām.
26. Divi lietotāji nevar vienlaikus labot vienu skriptu, `banks.csv` vai `excel_termini.csv`: darbojas bloķēšanas atzīme (ar automātisku beigšanos) un kontrolsummas pārbaude pirms nosūtīšanas (sk. „Divi lietotāji”).

**Sadaļa „Darbības ar skriptiem”**
27. Lietotājs redz visu banku skriptu sarakstu ar statusu, var apskatīt skripta saturu koda redaktorā un redzēt tā izmaiņu vēsturi ar divu versiju salīdzinājumu un atjaunošanu, kā arī dzēst skriptu kopā ar tā `banks.csv` rindām (ar commit un rezerves kopiju).
28. Lietotājs var labot skriptu ar roku koda redaktorā; labojums tiek nosūtīts uz VM tikai pēc sintakses pārbaudes, veiksmīga testa Posit vidē un apstiprinājuma.
29. Lietotājs var izveidot jaunu skriptu no veidnes (ar roku vai ar MI) un kopā ar to pievienot `banks.csv` rindu.

**MCP serveris (vēlāk, neobligāti)**
25. MCP serveris ar **tikai lasīšanas** rīkiem (jaunākās likmes, likmju vēsture un izmaiņas, banku saraksts, pēdējā palaidiena statuss), ko var pieslēgt Open WebUI (ieviešanā) vai Claude (izstrādē). Izmanto tās pašas funkcijas no `app/tools.py`. Rakstīšanas rīki caur MCP netiek piedāvāti.

# 5. Ierobežojumi

- **Saskarnes valoda:** visi lietotājam redzamie teksti (saskarne, e-pasti, Excel lapu nosaukumi) ir latviešu valodā ar pareizām garumzīmēm un mīkstinājuma zīmēm (UTF-8). Izņēmums: Excel lapu 1–4 nosaukumi un kolonnas, kas noteiktas sadaļā „Rezultāts — Excel fails”.
- **Komentāri:** īsi un skaidri, latviešu valodā; paskaidro *kāpēc*, nevis atkārto kodu.
- **Koda apjoms:** katrs modulis kompakts (orientējoši līdz ~200 rindām); neraksti funkcijas, kas netika prasītas.
- **Koda kvalitāte:** nosaukumi angliski `snake_case` (PEP 8), tipu anotācijas, kopējā loģika bāzes modulī, nevis dublēta katrā bankas skriptā.
- **Vienots kods:** skrāpētājs nedrīkst būt atkarīgs no Windows vai Linux specifikas (ceļiem izmanto `pathlib`), lai tas pats kods strādātu lokāli, Posit un VM.
- **Pārnesamība:** nekādu izstrādes vides (lokālais dators, Claude, GitHub) pieņēmumu kodā; viss, kas atšķiras starp vidēm, ir vides mainīgajos.
- **Posit failu sistēma ir pagaidu:** Posit vidē nedrīkst glabāt neko, kas jāsaglabā ilgstoši (skripti, vēsture, `banks.csv`) — tas viss ir VM.
- **Drošība:**
  - paroles, SMTP dati, SSH atslēgas un API atslēgas tikai `.env` failos vai Posit slepenajos mainīgajos, nekad kodā vai Git;
  - VM piekļuve tikai ar SSH atslēgu (bez paroles); mākoņa ugunsmūrī (Google VPC ugunsmūra noteikumi / Azure tīkla drošības grupa) no interneta atvērts tikai SSH ports. Izstrādē (lietotne darbojas izstrādātāja datorā ar mainīgu IP adresi) ports ir atvērts internetam; ieviešanā — tikai Posit Connect servera adresei;
  - Posit savienojumam VM ir atsevišķs lietotājs, kas drīkst rakstīt tikai `scrapers/`, `config/` un `runner/` mapēs (`runner/` — tikai pogai „Atjaunināt VM kodu”) un palaist `likmes-cmd` (skrāpēšana, commit);
  - rezerves repozitorija deploy key (Posit slepenais mainīgais `BACKUP_SSH_KEY`) ir rakstīšanas tiesības **tikai** rezerves repozitorijam, nevis programmas koda repozitorijam; VM šīs atslēgas nav;
  - uz VM nonāk tikai kods, kas izgājis testu Posit vidē un ko apstiprinājis lietotājs;
  - testējamais skripts darbojas atsevišķā procesā bez piekļuves slepenajiem mainīgajiem;
  - MI rīki drīkst mainīt tikai `scrapers/` un `config/` saturu.
- **Pieklājīga skrāpēšana:** ievēro saprātīgus pieprasījumu intervālus un korektu `User-Agent`; neapej pieteikšanos vai aizsardzības mehānismus.
- Nemaini un nedzēs esošos failus bez lietotāja atļaujas.

# 6. Izvades formāts

1. Īss plāns (2–4 teikumi) un saraksts, kuras funkcijas (no 4. sadaļas numuriem) tiek realizētas.
2. Katrs fails atsevišķā koda blokā, virs bloka — faila ceļš, piemēram, **`scrapers/base.py`**.
3. Strādājot projekta mapē, faili tiek reāli izveidoti diskā.
4. Beigās: instrukcija, kā palaist un izvietot (lietotni Posit, skrāpēšanu VM), kādi vides mainīgie jāiestata, un 1–3 ieteikumi uzlabojumiem.
5. Izstrādi veic pa posmiem, pēc katra pārbaudot atbilstošās funkcijas:
   1. skrāpētājs + dati (lokāli) — 1.–7. funkcija;
   2. Linux VM (izstrādē Google Cloud): uzstādīšana, grafiks, e-pasts, vietējais Git — 8.–10. funkcija un 11. funkcijas VM daļa;
   3. Shiny lietotne un saziņa ar VM, skriptu apskate un vēsture, rezerves kopijas push no Posit — 11.–16., 18., 19., 27., 30. funkcija;
   4. skripta testēšana Posit vidē, labošana ar roku un jauns skripts — 17., 28., 29. funkcija;
   5. MI čats un skriptu labošanas plūsma ar Claude, divu lietotāju bloķēšana — 20.–24., 26. funkcija;
   6. pārcelšana uz ieviešanas vidi: Azure VM (sk. „VM pārcelšana no Google uz Azure”), Posit Connect, Open WebUI, GitLab (programmas kods un rezerves repozitorijs); pārbaude ar Open WebUI modeli;
   7. (neobligāti) MCP serveris tikai lasīšanai — 25. funkcija.

---

**Svarīgi:** Ja prasības nav skaidras, **pirms koda rakstīšanas uzdod jautājumus.** Neuzmini būtiskas lietas — labāk pajautā 2–3 konkrētus jautājumus un tikai tad sāc darbu.
