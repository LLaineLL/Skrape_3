# Projekta instrukcijas — banku likmju skrāpētājs

**Ja nesaproti, vai šaubies, nemini, bet prasi man!**

Saistītie faili (jāievēro vienmēr):
- `SINONIMI.md` — terminu sinonīmi, kas jāņem vērā, atpazīstot likmju nosaukumus.
- `DATU_FORMATS.md` — likmju datu formāta noteikumi (klienta segmenti, produkti, termiņi mēnešos, summas); jāievēro visos skrāpēšanas rezultātos.

Projekta dokumentācija (kad mainās saskarne, uzstādīšana vai uzbūve, jāatjauno attiecīgais dokuments):
- `README.md` — uzstādīšana soli pa solim: lokālā palaišana, pāreja no izstrādes vides uz ieviešanas vidi, jauna uzstādīšana, vides mainīgie; uzstādīšanas instrukciju galvenais avots.
- `LIETOTAJA_PAMACIBA.md` — lietotāja pamācība; tā pati redzama lietotnē („Sākums” → „Atvērt lietotāja ceļvedi”), tāpēc saskarnes izmaiņām jāatjauno arī tā.
- `TEHNISKAIS_APRAKSTS.md` — uzbūve, datubāze, drošība, ierobežojumi, MCP serveris (uzstādīšanai — kopsavilkums ar saitēm uz `README.md`).
- `PREZENTACIJA.html` — projekta prezentācija; `Uzvednes.md` — uzvedņu žurnāls.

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

Pakalpojumu nomaiņai jānotiek tikai ar iestatījumiem: `LLM_PROVIDER`, `LLM_URL`, `LLM_MODEL`, `LLM_API_KEY`; VM nomaiņai — `VM_HOST`, `VM_USER`, `VM_SSH_KEY`, `VM_HOST_KEY`, `VM_APP_DIR` un VM `.env`. Kodā (arī `vm/setup.sh`) nedrīkst būt konkrētam pakalpojumam piesaistītas adreses vai pieņēmumi.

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
4. **MI asistents** — darbojas Shiny lietotnes čatā. Lietotne pati izsauc MI un izpilda tā pieprasītos rīkus (Python funkcijas). MCP serveris lietotnes čatam nav vajadzīgs.
5. **MCP serveris** (neobligāts, VM; `mcp_server/server.py`, ieslēdz `vm/setup_mcp.sh`) — veiksmīgo Excel failu likmes **tikai lasīšanai** ārējiem MI klientiem, piem., Claude pārlūkā (pielāgots savienotājs). Sk. 25. funkciju.

## Kā kods nonāk VM

VM kodu saņem **tikai no Posit lietotnes caur SSH/SFTP**, nevis no Git:
- **Banku skripti** (`scrapers/<banka>_<produkts>.py`, `<banka>_common.py`), **banku saraksts** un **Excel lapas** (`data/likmes.db`, Git kopijas `config/banks.csv` un `config/excel_lapas.csv`) — galvenā kopija ir VM. Posit lietotne tos nolasa no VM, labo, testē un pēc veiksmīga testa un lietotāja apstiprinājuma nosūta atpakaļ.
- **Kopīgie moduļi** (`scrapers/base.py`, `scrapers/models.py`, `runner/`) — ir Posit lietotnes kodā. Saskarnē poga „Atjaunināt VM kodu” tos nosūta uz VM. Banku skripti, kas VM jau ir, šajā brīdī netiek pārrakstīti; no lietotnes tiek nosūtīti tikai tie, kuru VM vēl nav (sākotnējā uzstādīšana).
- VM mapes `scrapers/` un `config/` ir **vietējs Git repozitorijs**. Katra nosūtīšana no Posit ir viens commit ar saprotamu aprakstu un autoru (lietotāju, kurš apstiprināja). Tas dod izmaiņu vēsturi un iespēju atsaukt jebkuru labojumu.
- **Rezerves kopija:** to veido **Posit lietotne, nevis VM**. Pēc katra veiksmīga commit VM lietotne pagaidu mapē klonē atsevišķu privātu rezerves repozitoriju (izstrādē GitHub, ieviešanā GitLab), ieliek tajā pašreizējo VM `scrapers/` un `config/` saturu (pilnu kopiju, nevis tikai izmaiņu), izveido commit ar to pašu autoru un aprakstu un izpilda `git push`. Tādēļ rezerves kopija vienmēr sakrīt ar VM. Iestatījumi ir Posit vides mainīgajos: `BACKUP_REPO_URL`, `BACKUP_SSH_KEY` (deploy key privātā atslēga). Ja push neizdodas, labojums VM paliek spēkā, kļūda tiek parādīta saskarnē, un nākamā nosūtīšana (vai poga „Nosūtīt rezerves kopiju”) nosūta visu kopā. Posit failu sistēmā rezerves kopija netiek glabāta (tā ir pagaidu). **VM rezerves repozitoriju neizmanto vispār** (nav ne push, ne `git pull`); to izmanto tikai VM atjaunošanai pēc avārijas.

## VM pārcelšana no Google uz Azure (6. posms)
Galvenā skriptu, `config/` failu un vēstures kopija izstrādes beigās ir **Google VM**, nevis programmas repozitorijā, tāpēc ar `setup.sh` vien nepietiek (soli pa solim ar komandām — `README.md` 4. nodaļa):
1. Azure VM palaiž to pašu `vm/setup.sh`; cron grafiku vēl neiestata.
2. Google VM izņem cron grafika rindu un pārliecinās, ka nenotiek palaidiens un neviens nelabo skriptus; vienlaikus skrāpē tikai viena VM.
3. No Google VM uz Azure VM pārnes `scrapers/`, `config/`, `.git/` (izmaiņu vēsture), `data/` un `output/`, atjauno īpašniekus un tiesības. `.env` un `venv/` **nepārnes** — Azure VM tos veido no jauna.
4. Azure VM aizpilda `.env` (SMTP). Posit vides mainīgajos nomaina `VM_HOST`, `VM_SSH_KEY`, `VM_HOST_KEY` (Azure VM servera atslēga) un rezerves kopijai `BACKUP_REPO_URL` (GitLab), `BACKUP_SSH_KEY` (jaunais GitLab deploy key).
5. Pārbauda: skriptu un vēstures failu skaits sakrīt, palaidiens, e-pasts un rezerves kopijas push no Posit izdodas. Tikai tad Azure VM iestata cron grafiku. Google VM dzēš tikai ar lietotāja atļauju, un veco GitHub deploy key atsauc.
6. Ja MCP serveris ir ieslēgts (25. funkcija): Azure VM — statiska IP adrese, `sudo bash vm/setup_mcp.sh <jaunais nosaukums>`, tīkla drošības grupā (NSG) ienākošais TCP 443; claude.ai savienotāju pievieno no jauna (jauna adrese); Google VM — `setup_mcp.sh --off` un ugunsmūra noteikumu `likmes-mcp-https` dzēš.

## Sadaļa „Veikt izmaiņas” saskarnē
Šī ir lietotnes **pirmā** sadaļa. Tajā ir trīs cilnes vienā rindā, bultas formā (likmju ceļš: skripts nolasa likmes → banku produkts nosaka, kurās Excel lapās tās nonāk → rezultātu tabulas; šaurā ekrānā — parastas cilnes), katrai zem nosaukuma īss paskaidrojums ar treknu pirmo vārdu: **„Skripti”** — „**kā** likmes nolasa: apskatīt, labot, testēt” (sk. zemāk), **„Banku produkti”** — „**kurās** Excel lapās nonāk likmes” (agrāk „Skripti un banku saraksts”; aprakstīta šeit) un **„Rezultātu tabulas”** — „**Excel** faila lapas: veids, termiņi, secība” (agrāk „Rezultātu tabulu saraksts”; sk. „Excel lapas”). Kods: `app/tabs/izmainas.py` (cilnes), `app/tabs/skripti_pivot.py`, `app/tabs/skripti.py`, `app/tabs/lapas.py`. Posit vidē skripti tiek glabāti tikai lietotnes darba laikā. Lietotne tos nolasa no VM un rāda cilnē „Veikt izmaiņas” → „Banku produkti”.

- **„Skripti”** (lai lietotājs jūt, ka labo skriptu, nevis produktu): tabula ar kolonnām Darbības (pa kreisi, kā pārējās tabulās), Statuss, Banka → Lapa (rezultātu tabula) → Paveids → Skripts; viss izvērsts un grupēts (bankas nosaukums redzams tikai grupas pirmajā rindā, kā apvienotā šūna; lapa — katrā rindā; jaunas bankas sākumā trekna līnija), Excel filtri kā pārējās tabulās. Produkts, kas ir vairākās rezultātu tabulās, redzams katrā; produkti bez rezultātu tabulas — „— (nav nevienā rezultātu tabulā)”; skripti bez produktiem (piem., `<banka>_common.py`) — pie tās bankas, kuras skriptu nosaukumi sākas tāpat. Paveids — kā rezultātu tabulā: produkta „Nosaukums rezultātu tabulā”, ja tas ir (ja tas atšķiras no skripta `PAVEIDS` — „<nosaukums> (skriptā PAVEIDS: <paveids>)”), citādi skripta pašreizējā konstante `PAVEIDS` no VM faila (redzama uzreiz pēc skripta nosūtīšanas uz VM; ja to nevar nolasīt — no pēdējām likmēm). Pogas — tikai skripta pogas: „Apskatīt/labot skriptu” (skriptam, kura VM vēl nav, — „Ar MI testēt vietni”) un „Ievadīt likmes” (manuāliem produktiem un produktiem ar kļūdu). Virs tabulas „+ Pievienot skriptu” un „Pārlādēt”. Virs tabulas arī ātrā atlase „Rādīt:” — „Visi”, „Traucē robots — likmes jāievada manuāli (N)”, „Kļūda (N)” (iestata kolonnas Statuss filtru); rindas ar statusu „Traucē robots” iekrāsotas gaiši dzeltenas, ar „kļūda” — gaiši sarkanas visā platumā. Cilnēs „Skripti” un „Banku produkti” virs tabulas zils paskaidrojums: „Traucē robots” — likmes ievadītas manuāli; statuss kļūst „izdevās”, kad skripts notestēts lietotnē, nosūtīts uz VM un VM skrāpēšana izdodas. Katra saglabāšana VM (produkts, skripts, rezultātu tabula, manuālās likmes) un poga „Pārlādēt” jebkurā cilnē (ar smilšu pulksteni un paziņojumu „Dati pārlādēti no VM”) atjauno visas „Veikt izmaiņas” cilnes. Skripta logs ir tas pats, kas cilnē „Banku produkti” (tas ir ārpus cilnēm). Cilne „Info” cilnē „Banku produkti” un lapa `Info` Excel failā paliek.

Izkārtojums cilnē „Banku produkti”: augšā viena tabula pa visu platumu (bez virsraksta). Rezultātu tabulu cilnēs katrā rindā (pirmajā kolonnā „Darbības”) ir tikai produkta pogas: ▲/▼ (produkta secība šajā rezultātu tabulā un Excel faila lapā — katrai tabulai sava; katra pārvietošana ir commit VM), „Apskatīt/labot produktu” (produkta labošana) un „Dzēst”. Skripta pogas („Apskatīt/labot skriptu” vai „Ar MI testēt vietni”, „Ievadīt likmes”) ir cilnē „Info” (kopā ar „Apskatīt/labot produktu” un „Dzēst”), cilnē „Skripti neietekmē rezultātu tabulas” (visas pogas; skriptiem bez produkta — „Pievienot produktu”, „Dzēst skriptu” un „Apskatīt/labot skriptu”; palīgfailiem `<banka>_common.py` — tikai „Apskatīt/labot skriptu”) un cilnē „Skripti”. Produkta labošana un dzēšana notiek uznirstošā logā; „Apskatīt/labot skriptu” atver vienu uznirstošo logu pāri tabulai: pa kreisi cilnes „Skripts” un „Skripta vēsture”, pa labi MI asistents (logs ir lapas daļa, tāpēc redaktors un saruna saglabājas; aizver ar „×” vai „Aizvērt skriptu”, labošanas laikā — tikai pēc apstiprināšanas vai atcelšanas). Kamēr neviens skripts nav atvērts (vai pēc pogas „Aizvērt skriptu”), šī daļa nav redzama; tā parādās arī, sākot jaunu skriptu. Poga „+ Pievienot skriptu” ir tikai cilnē „Skripti” (virs tabulas), ne cilnē „Banku produkti”. Banku saraksts un skripti ir vienā cilnē, bet produkta un skripta izmaiņas ir atdalītas: produkts nosaka, KURU lapu skrāpē un kurās rezultātu tabulās likmes nonāk; skripts nosaka, KĀ likmes tiek nolasītas. Katrai daļai ir paskaidrojums un sava saglabāšanas poga.
- **Tabula kā Excel fails:** virs tabulas cilnes ar rezultātu tabulu (Excel faila lapu) nosaukumiem (no `excel_lapas.csv`, bez `Info`), aiz tām „Info” (kā Excel faila lapa `Info`: katras rezultātu tabulas produkti ar likmēm tabulu secībā — VEIDS, KREDITIESTADE, MIN_SUMMA, SAIKNE no pēdējām zināmajām likmēm; bez pogām ▲/▼; grupas virsraksts „Info — aizpildās automātiski pēc skriptu veiksmīgas iedarbināšanas”) un pēdējā „Skripti neietekmē rezultātu tabulas”: produkti, kas nenonāk nevienā lapā (visu banku palaidienā un cron VM tās izlaiž; tās var palaist ar roku, likmes paliek tikai vēsturē), un skripti bez produktiem (VM tos nepalaiž; piem., `<banka>_common.py`). Kolonnu secība: pa kreisi viss, kas attiecas uz skriptu — Darbības (produkta pogas), Skripts, Statuss, Laiks; pa labi saglabātie dati — tās pašas kolonnas kā Excel failā (noguldījumu lapām — to termiņu kolonnas) ar pēdējām zināmajām likmēm (cilnē „Skripti neietekmē rezultātu tabulas” — Banka, Produkts, Segments, Valsts). Virs kolonnām grupu virsraksti: zils „Darbības ar skriptiem” un zaļš „Rezultāts pēc skriptu veiksmīgas iedarbināšanas” (cilnē „Skripti neietekmē rezultātu tabulas” — „Produkts banku sarakstā (nav nevienā rezultātu tabulā)”), grupas atdala bieza līnija. Lapas nosaka produkta kolonna `lapas` (tāpat kā Excel faila veidošanā); produkts, kas ir vairākās lapās, redzams visās. Cilne ir sarkana, ja tajā ir vismaz viens produkts ar statusu „kļūda”, citādi dzeltena, ja tajā ir produkts ar statusu „Traucē robots”. Izskats tuvināts Excel (režģa līnijas, pelēka galvene, skaitļi pa labi, zaļa aktīvā cilne). Statusa šūna: zaļa — „izdevās”, sarkana — „kļūda”, pelēka — skripts bez produkta. Filtrs kā Excel automātiskais filtrs: katras kolonnas (izņemot „Darbības”) virsrakstā poga ▾ ar vērtību sarakstu (izvēles rūtiņas, „(Atlasīt visu)”, meklēšana, „Labi”, „Atcelt”, „Notīrīt filtru”); sarakstā — vērtības no rindām, kas atbilst pārējo kolonnu filtriem; kolonnas ar filtru poga ir zaļa, zem tabulas „Rādītas N no M rindām” un „Notīrīt visus filtrus”. Filtrē pārlūkā (`app/excel_grid.py`, `app/www/excel_filter.js`); filtri katrai cilnei atsevišķi un saglabājas, kad tabula tiek pārzīmēta (pārlādēšana, saglabāšana), bet ne pēc lapas pārlādēšanas pārlūkā. Tabulā šūnas nelabo un rindu neizvēlas — darbības sāk ar rindas pogām.
- **Produkts un rezultātu tabulas** (uznirstošais logs, atveras ar „Apskatīt/labot produktu” / „Pievienot produktu”): produkta forma (regcode, saite, segments, produkts, skripts, „Rezultātu tabulas” — izvēle no `excel_lapas.csv` lapām, var izvēlēties vairākas; `Info` netiek izvēlēta, tā aizpildās automātiski; „Nosaukums rezultātu tabulā” — tukšs nozīmē skripta `PAVEIDS`), statuss un kļūdas teksts. Mainot laukus, uzreiz redzams, kurās rezultātu tabulās produkts būs. Pogas: „Saglabāt produktu VM” (skriptam bez produkta — pievieno jaunu produktu), „Atcelt izmaiņas” (ja izmaiņu nav — logs „Nav izmaiņu” ar pogu „Aizvērt”, kas aizver arī formu), „Skrāpēt skriptu VM”, „Dzēst produktu”. Pirms saglabāšanas pārbauda visu sarakstu (kā skrāpētājs) un vai skripts paredzēts produkta veidam; commit apraksts tiek veidots automātiski (kurš produkts, kas mainīts) un var pievienot komentāru. Poga „Aizvērt” aizver logu un atmet nesaglabātās izmaiņas. Poga „Dzēst” tabulas rindā atver dzēšanas apstiprinājumu uzreiz.
- **Skripts:** paskaidrojumā redzams, cik un kurus produktus skripts ietekmē; zem tā — pēdējā VM palaidiena kļūdas teksts katram šī skripta produktam ar statusu „kļūda” (banka, produkts, segments, laiks).
- **Apskate:** skripta saturs koda redaktorā (krāsu izcelšana, rindu numuri), tikai lasīšanai, kamēr lietotājs nav nospiedis „Labot”. Zem redaktora — „Testa produkts” un „Testēt lietotnē”: VM esošās versijas tests Posit vidē (tāpat kā labojot, bet bez 2. soļa; nekas netiek saglabāts); ja produkts ir „Traucē robots” un tests izdodas, paskaidrojums, ka ar „Labot” → tests → „Apstiprināt un nosūtīt uz VM” manuālās likmes tiek izņemtas.
- **Vēsture:** VM vietējā Git izmaiņu saraksts (kas, kad, apraksts), divu versiju salīdzinājums un poga „Atjaunot šo versiju”: izvēlētā versija atveras labošanai (pa kreisi pašreizējā VM versija, pa labi atjaunojamā; ielādes laikā smilšu pulkstenis) un uz VM nonāk tāpat kā labojums — pēc „Testēt lietotnē” un „Apstiprināt un nosūtīt uz VM” (commit apraksts „atjaunota versija …”).
- **Labošana (ar roku un ar MI):** pēc „Labot” (vai kad MI sāk labot) tiek izveidota bloķēšanas atzīme (sk. „Divi lietotāji”), un esošam skriptam redzami **divi redaktori blakus** (CodeMirror merge, `app/www/codemirror/addon/merge/`): pa kreisi VM versija (tikai lasīšanai), pa labi jaunā versija, ko var labot ar roku; atšķirības izceltas (izņemtais — sarkans, pievienotais — zaļš). Jaunam skriptam — tikai jaunā skripta saturs vienā redaktorā. Ceļš uz VM ir divos soļos (vienādi labojot ar roku, ar MI, atjaunojot vēstures versiju un veidojot jaunu skriptu; zem „1. solis” zils paskaidrojums — kas redzams kurā pusē un ka uz VM izmaiņas nonāks tikai pēc testa lietotnē un apstiprināšanas): **1. solis** — izmaiņu apskate, MI testa rezultāts (ja MI testēja tieši šo tekstu), testa produkts, pogas „Testēt lietotnē” (sintakses pārbaude un tests Posit vidē) un „Atcelt izmaiņas”; **2. solis** (tikai pēc veiksmīga „Testēt lietotnē” tieši pašreizējam tekstam) — lietotnes testa likmes, ziņojums „Izmaiņas vēl nav nogādātas VM, lai tās būtu spēkā nākamajā skrāpēšanas reizē.”, izmaiņu apraksts un „Apstiprināt un nosūtīt uz VM” (commit VM, pēc tam Posit lietotne nosūta rezerves kopiju uz rezerves repozitoriju). MI tests 2. soli neatver; ja pēc testa kods mainīts, atkal jātestē lietotnē. Lietotājs var jebkurā brīdī pārslēgties uz MI čatu, un čats saņem pašreizējo, vēl nenosūtīto redaktora saturu.
- **Dzēšana:** poga „Dzēst skriptu” dzēš izvēlēto skriptu no VM **kopā ar visiem produktiem (`banks.csv` rindām), kas to izmanto**. Poga „Dzēst produktu” logā „Produkts un rezultātu tabulas” dzēš tikai produktu. Apstiprinājuma logā redzami dzēšamie produkti, un var ierakstīt iemeslu. Skriptu nevar dzēst, ja to importē cits skripts (piem., `<banka>_common.py`); kopīgos moduļus (`base.py`, `models.py`, `_veidne.py`) dzēst nevar. Skripta un produktu dzēšana ir viens commit VM (ar autoru), pēc tam tiek nosūtīta rezerves kopija; tiek pārbaudītas abu failu kontrolsummas (ne skripts, ne `banks.csv` nav mainījies kopš apstiprinājuma loga). Skripta saturs paliek VM Git vēsturē un rezerves kopijas vēsturē.
- **Jauns skripts:** poga „+ Pievienot skriptu” (cilnē „Skripti” virs tabulas) atver logu, kurā lietotājs ievada produkta (`banks.csv` rindas) informāciju (bankas īsais nosaukums, produkts, segments, regcode, saite) un paveidu. Jaunais skripts redaktorā satur tikai rindu `# Lūdzu ieraksti Python skriptu šeit!` un (ja paveids ievadīts) `PAVEIDS = "<paveids>"`. Logā ir trīs pogas:
  - „Izveidot” — lietotājs raksta skriptu pats;
  - „Izveidot ar MI” — tiek izveidots tas pats skripts, un loga informācija automātiski tiek nosūtīta MI čatam ar lūgumu uzrakstīt un notestēt skriptu. Šādi atvērtā skripta logā poga „Labot ar MI” nav redzama (MI skriptu jau raksta);
  - „Ievadīt likmes manuāli” — ja bankas lapā traucē robotu pārbaude: skripta vietā atveras „Likmes manuāli” jaunajam produktam (paveids — no loga; sk. „Likmes manuāli”). Ja to atver no skripta labošanas logā, paveids arī tiek ņemts no loga „Pievienot skriptu”. Kamēr neviena likme nav ievadīta, apskates vietā ir padoms (nevis kļūda).
  - **„Atpakaļ uz formu”** (jauna skripta labošanas 1. solī un jaunas bankas manuālajā ievadē): atver logu „Pievienot skriptu” ar iepriekš ievadītajām vērtībām (banka, produkts, segments, regcode, saite, paveids, rezultātu tabulas), lai izlabotu, piem., segmentu; skripts vai ievadītās likmes netiek saglabātas, bloķēšanas atzīmes tiek noņemtas.
  - **Segmenta brīdinājums:** ja produkta segments neatbilst izvēlētās rezultātu tabulas nosaukumam (nosaukumā „uzņēm…” — Uzņēmums, „mājsaimn…” — Mājsaimniecība, bez garumzīmēm arī), logā „Pievienot skriptu”, logā „Produkts un rezultātu tabulas” un manuālajā ievadē redzams dzeltens brīdinājums; saglabāt var (tas nav aizliegums).
  Veidne `scrapers/_veidne.py` (ar `PRODUCT`, `PAVEIDS`, `fetch`, `parse`) redaktorā netiek ievietota; to MI saņem kā skripta uzbūves paraugu. Pēc veiksmīga testa un apstiprinājuma uz VM tiek nosūtīts skripts un jaunais produkts (`banks.csv` rinda) vienā commit. Pēc nosūtīšanas (arī labotam skriptam) atveras logs „Skripts nosūtīts uz VM” ar pogām „Palaist VM” un „Vēlāk” (poga „Palaist VM” paliek redzama arī skripta daļā); palaišanas laikā atsevišķā logā redzams, ka skrāpēšana notiek, un beigās tajā pašā logā — katra produkta statuss un kļūdas teksts, kas palaiž skrāpēšanu VM visiem šī skripta produktiem (Excel netiek veidots); kad tā beidzas, lietotājs redz katra produkta statusu, un tabula tiek atjaunota.
- **Kompakts izskats** (`app/www/styles.css` beigās, Bootstrap 5.3 CSS mainīgie, bez Sass): burti 14 px, visas pogas mazas (tabulu pogas vēl mazākas), mazas atstarpes laukos, logos un kartītēs. Formās īsie lauki blakus (`ui.layout_columns` ar klasi `form-grid`; šaurā ekrānā — viens zem otra), garie paskaidrojumi — uznirstošā padomā vai sakļaujamā „Ko nozīmē pogas?”.
- Koda redaktors ir JavaScript komponents (piemēram, CodeMirror), kas iegults Shiny lapā bez ārējiem pakalpojumiem. Pirms testa lietotne pārbauda Python sintaksi un parāda kļūdas rindu.
- **Likmes manuāli (traucē robots):** dažu banku lapās ir robotu pārbaude („Vai esi robots?”), tāpēc skripts likmes iegūt nevar. Pie manuālas ievades lietotājs parasti nonāk pēc skripta testiem, tāpēc atsevišķas pogas „+ Pievienot likmes manuāli” virs tabulām nav. Manuālo ievadi atver poga „Ievadīt likmes manuāli” skripta labošanas logā 1. solī (blakus „Testēt lietotnē” — bieži tieši rakstot vai testējot skriptu kļūst skaidrs, ka lapu skrāpēt nevar; pēc apstiprinājuma skripta izmaiņas netiek saglabātas, bloķēšanas atzīme tiek noņemta, un tajā pašā logā atveras „Likmes manuāli” testa produktam; jaunam skriptam — jaunais produkts, kas uz VM nonāks kopā ar likmēm), poga „Ievadīt likmes manuāli” logā „Produkts un rezultātu tabulas” un tabulas rindas poga „Ievadīt likmes” (cilnēs „Skripti”, „Info”, „Skripti neietekmē rezultātu tabulas”) (arī produktiem ar statusu „kļūda”; pēc nosūtīšanas statuss kļūst „Traucē robots”; to logā pie pogām paskaidro piezīme).
  - Tajā pašā uznirstošajā logā skripta vietā atveras „Likmes manuāli”: saite uz bankas lapu, „Rezultātu tabulas, kurās būs likmes” (tā pati izvēle kā logā „Produkts un rezultātu tabulas”; mainot to, mainās termiņu kolonnas, ievadītās likmes paliek; esošam produktam izmaiņa nonāk banku sarakstā tajā pašā commit kā likmes), paveids (nosaukums rezultātu tabulā), likmes — tabulā kā Excel (virsrakstu rinda un viena šūnu rinda): noguldījumiem — kolonna katram produkta rezultātu tabulu termiņam (ja produkts nav nevienā noguldījumu tabulā — 1, 3, 6, 9, 12, 18, 24, 36, 48, 60 mēn.) un „Min. summa (EUR)”, krājkontiem — viena kolonna „Procentu likme”; šūnās — iepriekš ievadītās vai pēdējās noskrāpētās likmes. Likmes var iekopēt kā no Excel (Ctrl+V, `app/www/rates_paste.js`): vairākas šūnas — pēc kārtas no izvēlētās šūnas; divas kolonnas „termiņš | likme” (piem., „3 mēn.”, „1 gads”) — pēc termiņa; rinda ar termiņu virsrakstiem (piem., no rezultātu Excel faila) un zem tās likmes — pēc virsraksta. Enter un bultiņas pārvietojas pa šūnām. Zem laukiem — apskate (tās pašas pārbaudes kā skripta rezultātam, `DATU_FORMATS.md`), komentārs un pogas „Apstiprināt un nosūtīt uz VM”, „Atcelt”. MI čats paliek blakus.
  - „Ievadīt ar MI”: čatā uzreiz redzama saite un lūgums iedot likmju tabulas ekrānšāviņu (čata poga „+” vai Ctrl+V; der arī nokopēts teksts). MI nolasa likmes un ar rīku `set_manual_rates` aizpilda laukus; uz VM tās nosūta tikai lietotājs pēc apskates. Ieviešanā Open WebUI modelim jāatbalsta attēli.
  - „Ar MI testēt vietni” (tabulā — produktiem bez skripta): MI atver lapu (`fetch_page` atpazīst robotu pārbaudi) un pasaka, vai tā atveras bez robotu pārbaudes; ja atveras — piedāvā uzrakstīt skriptu (parastā ceļā: tests, apstiprinājums), citādi lūdz ekrānšāviņu. `fetch_page(browser=true)` Chromium lejupielādē pats, ja tā nav (tāpat kā tests).
  - „Izveidot skriptu ar MI” (logā „Likmes manuāli”, blakus „Atcelt”): manuālā ievade aizveras (ievadītās likmes netiek saglabātas), produkta skripts uzreiz atveras labošanai (jaunai bankai — jauns skripts kopā ar produktu un izvēlētajām rezultātu tabulām), un MI tiek lūgts atvērt lapu (ja vajag — ar Chromium), uzrakstīt un notestēt skriptu; saruna par to pašu skriptu netiek notīrīta. Tālāk parastā ceļā (tests lietotnē, apstiprinājums — tad manuālās likmes tiek izņemtas); ja neizdodas — 1. solī „Ievadīt likmes manuāli”.
  - Nosūtot: viens commit VM ar `config/manualas_likmes.csv` (jaunai bankai — arī produkts banku sarakstā; skripta faila VM vēl var nebūt, nosaukums `<banka>_<produkts>`), rezerves kopija, un VM šim produktam palaiž skrāpēšanu, kas ieraksta likmes vēsturē. Produkts tabulā ir ar statusu **„Traucē robots”** (dzeltens). Ja VM nav jaunākā VM koda versija, nosūtīšana tiek atteikta.
  - Kad produkta skripts atkal izdodas (tests + „Apstiprināt un nosūtīt uz VM”), tā paša commit laikā produkta likmes tiek izņemtas no `manualas_likmes.csv`, un pēc skrāpēšanas VM produkts ir parasts.

## Divi lietotāji
Programmu lieto divi cilvēki, tāpēc viens skripts nedrīkst tikt labots vienlaikus:
- Lietotāja vārdu ņem no Posit pieteikšanās; ja tas nav pieejams, atverot lietotni, uzreiz atveras logs „Ievadi savu vārdu” (bez vārda lietotni lietot nevar; lauks ir tukšs; pārlūks iepriekšējo vārdu atceras un piedāvā izvēlnē zem lauka). Logs ir jau lapas HTML, tāpēc redzams lapas ielādes brīdī; kamēr nav savienojuma ar serveri, lauki un poga „Turpināt” ir atslēgti un redzams „Savienojas ar lietotni…”.
- **Lietotnes parole** (Posit Connect Cloud bezmaksas plānā saturs ir publisks): tajā pašā logā zem vārda ir lauks „Parole” (viena kopīga parole). Kamēr parole nav pareiza, lietotne nesazinās ar VM un MI — cilņu servera daļa (VM koda versijas pārbaude, dati, čati) tiek palaista tikai pēc pareizas paroles (`app/auth.py`). Posit vides mainīgajā `APP_PASSWORD_HASH` glabājas paroles jaucējvērtība (PBKDF2), ne pati parole; to izveido `python app/auth.py`. Pēc 3 nepareizām parolēm pēc kārtas paroli **stundu nevar ievadīt neviens** (arī pareizo; logā „Paroli varēs ievadīt pēc HH:MM”); skaitītājs ir lietotnes atmiņā un atiestatās, kad Posit lietotni pārstartē. Ja `APP_PASSWORD_HASH` nav iestatīts, lietotni lietot nevar (logā „Parole nav iestatīta”), lai aizmirsts iestatījums neatstātu to atvērtu visiem; lokālai izstrādei (vai serverim ar Posit pieteikšanos) `.env` var ielikt `APP_PASSWORD_DISABLED=1`. Ja vārds nāk no Posit pieteikšanās un parole ir prasīta, logā jāievada tikai parole. Augšējās joslas labajā pusē redzams „Lietotni tagad lieto: <vārds>” ar saiti „Mainīt”. Navigācija ir izvēlne kreisajā pusē: augšā **„Sākums”** (mājiņas ikona; atveras pirmais pēc vārda un paroles — četros teikumos, ko lietotne dara; poga „Atvērt lietotāja ceļvedi” (logā `LIETOTAJA_PAMACIBA.md`; saturu serveris sūta tikai pēc pareizas paroles; satura rādītāja saites ritina logu); shēma „Kā rodas rezultāta fails un kad tas netiek izveidots” (soļi: skrāpēšana sākas → skripti nolasa likmes → manuāli ievadītās likmes (jāievada no jauna pirms katras visu banku skrāpēšanas) → rezultātu tabulas → rezultāta fails; zem katra soļa sarkanā lodziņā, kad tas neizdodas, zem faila — brīdinājums par termiņiem bez kolonnas; apakšā — ko darīt, ja neizdevās); un plūsmas shēma: Lietotājs → Shiny lietotne ⟷ (SSH/SFTP) Linux VM → banku mājaslapas; zem lietotnes MI asistents un rezerves repozitorijs, zem VM e-pasts; `app/tabs/sakums.py`), zem tās divi virsraksti: **„Darbības”** — „Veikt izmaiņas” (cilnes „Banku produkti” un „Rezultātu tabulas”; rezultātu tabulas = Excel faila lapas), „Skriptu iedarbināšana virtuālajā mašīnā (VM)”, „Mainīt iestatījumus”; **„Skrāpēšanas rezultātu analīze”** — „Analītika”, „Faili”. Zem sadaļām poga **„Beigt darbu”**: logs „Vai tiešām vēlies iziet no programmas?” (ja kaut kas tiek labots — ka nesaglabātās izmaiņas tiks atmestas), pēc „Iziet” sesija tiek aizvērta, bloķēšanas atzīmes noņemtas un redzams „Darbs beigts” ar saiti „Atvērt programmu no jauna”. Aizverot vai pārlādējot pārlūka cilni bez šīs pogas, pārlūks jautā, vai tiešām iziet (jautājuma tekstu nosaka pārlūks). Pārlūka poga „Atpakaļ” atver to pašu logu „Vai tiešām vēlies iziet no programmas?” (lietotne pēc pirmās darbības lapā ieliek vēsturē starpsoli); pēc „Iziet” pārlūks aiziet uz iepriekšējo lapu, „Atcelt” atstāj lietotni atvērtu.
- Kad lietotājs sāk labot skriptu (vai `banks.csv`, `excel_lapas.csv`), VM tiek izveidota **bloķēšanas atzīme** — rinda VM datubāzes `data/likmes.db` tabulā `bloki` (objekts, kas, kad; `runner/locks.py`, komandas `likmes-cmd lock|unlock|locks`). Atzīmi ieņem vienā datubāzes transakcijā, tāpēc divi lietotāji to nevar ieņemt vienlaikus. Otrs lietotājs redz „Šo skriptu pašlaik labo <vārds>” un var to tikai skatīt; lietotne atzīmi mēģina ieņemt vēlreiz, kad otrs lietotājs beidzis. Banku saraksta un Excel lapu atzīmi ieņem, kad formā ir nesaglabātas izmaiņas. Atzīme tiek noņemta pēc apstiprināšanas, saglabāšanas, atcelšanas vai lietotnes aizvēršanas un automātiski beidzas pēc 60 min neaktivitātes. VM saglabāšana (`likmes-cmd save`) atsaka, ja objektu tur cits lietotājs.
- Pirms nosūtīšanas uz VM lietotne pārbauda, vai VM esošais fails nav mainījies kopš tā nolasīšanas (salīdzina kontrolsummu). Ja ir mainījies, nosūtīšana tiek atteikta, un lietotājs redz abas versijas.

## Darba plūsma
1. VM pēc grafika skrāpē visas bankas no `config/banks.csv`, kuru likmes nonāk Excel lapās (produktus bez lapas izlaiž; tos palaiž tikai ar roku). Tāpat darbojas poga „Palaist visas bankas” (cilnē „Skriptu iedarbināšana virtuālajā mašīnā (VM)”): skrāpēšanas gaita (grābekļa animācija un žurnāla pēdējās rindas) atveras atsevišķā logā; to var aizvērt (skrāpēšana turpinās, poga „Rādīt skrāpēšanas gaitu” to atver atkal), un beigās tajā vietā atveras rezultāts (vai izveidots Excel fails). Tāpat darbojas tabulas rindas poga „Palaist VM” šajā cilnē: gaita atsevišķā logā, beigās — katra palaistā produkta statuss un kļūdas teksts.
2. VM saglabā rezultātus vēsturē un katras bankas statusu (izdevās / kļūda + kļūdas teksts). Ja izdevies visiem produktiem, kuru likmes nonāk Excel lapās, izveido Excel failu.
3. VM nosūta lietotājam e-pastu: kuras bankas izdevās, kuras neizdevās.
4. Shiny lietotne nolasa rezultātus, vēsturi un kļūdas no VM.
5. Ja kāda banka neizdevās, lietotājs saskarnē nospiež „Labot ar MI”. Čats jau zina banku, kļūdas tekstu un skriptu. MI bankas lapu atver tiešsaistē (HTML netiek saglabāts) vai izmanto lietotāja iedotu HTML: ja lapu atvērt nevar (piem., robotu aizsardzība), MI lūdz nokopēt likmju tabulas HTML un izstāsta soļus (labā poga uz likmes → „Pārbaudīt” → tabulas elements → „Copy outerHTML” → Ctrl+V čatā; MI noteikumos). Ja arī skripts lapu atvērt nevar, MI iesaka likmes ievadīt manuāli.
6. MI sagatavo labotu skriptu un to notestē; lietotājs redz VM un jauno versiju blakus un MI testa rezultātu. Lietotājs nospiež „Testēt lietotnē” — lietotne skriptu **notestē Posit vidē** un parāda noskrāpētās likmes.
7. Tikai pēc veiksmīga testa lietotnē (ziņojums „Izmaiņas vēl nav nogādātas VM…”) un lietotāja pogas „Apstiprināt un nosūtīt uz VM” skripts tiek nosūtīts uz VM (ar rezerves kopiju un commit).
8. Lietotājs var no lietotnes palaist atkārtotu skrāpēšanu VM (vienai bankai vai visām), negaidot nākamo nedēļu.

Skriptu var labot arī ar roku (bez MI) cilnē „Veikt izmaiņas” → „Banku produkti”. Šādam labojumam ir tās pašas prasības: tests, apstiprinājums un nosūtīšana uz VM.

## MI lietojums
- Čats ir Shiny lietotnē (`shiny` `ui.Chat` + `chatlas`). Pakalpojumu izvēlas `.env`:
  - izstrādē: `LLM_PROVIDER=anthropic`, Claude modelis, `LLM_API_KEY` = Anthropic API atslēga (lokālajā `.env` failā, kas netiek pievienots Git);
  - ieviešanā: `LLM_PROVIDER=openwebui`, `LLM_URL` = Open WebUI adrese, `LLM_API_KEY` = Open WebUI API atslēga, `LLM_MODEL` = Open WebUI pieejams modelis, kas atbalsta rīku izsaukšanu.
- Ieviestajā versijā programma nedrīkst būt atkarīga no Anthropic API.
- **MI pastāvīgie noteikumi** (system prompt: skripta uzbūve, datu noteikumi, sinonīmi, darba gaita) glabājas VM failā `config/mi_noteikumi.md` (Git vēsture un rezerves kopija; ja faila nav — noklusējuma noteikumi no `app/mi_rules.py`). Lietotājs tos apskata un labo cilnē „Mainīt iestatījumus” → „MI asistenta noteikumi” (pogas „Saglabāt VM” — viens commit ar kontrolsummas pārbaudi, „Atcelt izmaiņas”, „Atjaunot noklusējumu”). Skripta paraugs `_veidne.py` noteikumiem tiek pievienots automātiski; MI rīkus noteikumi nemaina. Noteikumi tiek nolasīti sarunas sākumā (system prompt sarunas laikā nemaina — Claude domāšanas bloki tam piesaistīti), tāpēc izmaiņas darbojas pēc lapas pārlādēšanas. Informācija par atvērto skriptu tiek pievienota katrai lietotāja ziņai. **Viena saruna = viens skripts (produkts):** ja lietotājs raksta čatā vai sāk „Izveidot ar MI”, „Labot ar MI”, „Ievadīt ar MI” par citu skriptu nekā iepriekšējā sarunā, iepriekšējā saruna tiek notīrīta (čatā un MI atmiņā), un čatā redzams „Jauna saruna par <skripts>.py…”; skripts, ko MI pats izveido vai atver sarunas laikā, sarunu nenotīra. Čata galvenē poga „Jauna saruna” notīra sarunu jebkurā brīdī.
- **Analītika ar MI** (cilne „Analītika”) — atsevišķs čats ar saviem noteikumiem VM failā `config/analitikas_noteikumi.md` (noklusējums `app/analytics_rules.py`; labo „Mainīt iestatījumus” → „MI analītikas noteikumi”, tāpat kā MI asistenta noteikumus). Noteikumi nosaka, kādus grafikus un tabulas veidot. Poga „Izveidot analītiku ar MI” notīra iepriekšējās kartītes un lūdz MI izveidot analītiku pēc noteikumiem; čatā var jautāt papildus. MI izvēlas gatavus rīkus ar parametriem, un grafikus zīmē lietotnes Plotly kods (`app/analytics.py`), nevis MI rakstīts kods. **Anomālijas:** pirmoreiz sesijā atverot cilni „Analītika”, MI uzreiz pasaka, vai pēdējā Excel failā pret iepriekšējo ir anomālijas (ja nav — vienā teikumā; ja ir — kartīte ar tabulu un skaidrojums). Anomālijas atrod lietotnes kods (`app/anomalies.py`, rīks `find_anomalies`), MI tās tikai skaidro: likmes izmaiņa ≥ 0,5 p.p., pazudusi likme, jauna kolonna, likme vai tabula, likme ārpus 0–10 %, noguldījumiem garākam termiņam likme par > 1 p.p. zemāka nekā īsākam. Jauni produkti (arī jaunas bankas) un produkti, kuru vairs nav, nav anomālijas: tie ir atsevišķā sarakstā „Produktu izmaiņas” tajā pašā kartītē. Ja MI nav iestatīts, čatā redzams lietotnes pārbaudes rezultāts. Dati ir tikai no izveidotajiem Excel failiem (`app/excel_data.py`): vienas bankas palaišanas un vēstures CSV analītikā neizmanto. Lietotnes analītikai MCP serveris nav vajadzīgs. Atsevišķi VM var ieslēgt MCP serveri (25. funkcija), lai likmju izmaiņas varētu analizēt arī Claude pārlūkā; VM joprojām nav MI.
- **Rezultātu tabulas cilnē „Analītika”** (bez MI): izvēle „Excel fails” un „Salīdzināt ar” (pēc noklusējuma iepriekšējais fails; var izvēlēties citu vai „nesalīdzināt”), cilnes pa lapām (bez `Info`), rindas tādā secībā kā Excel failā; mainījusies vai jauna likme ir gaiši sarkana (virs šūnas — iepriekšējā vērtība), zem tabulas — izmaiņu saraksts.
- **Rīkiem jābūt vienkāršiem** (īsi apraksti, maz parametru, skaidri rezultāti), lai ar tiem tiktu galā arī mazāks modelis Open WebUI vidē. Piemēram, „aizvietot visu skripta saturu”, nevis daļēji labojumi.
- Bankas lapas HTML pirms nodošanas MI tiek saīsināts: tiek atstātas tabulas un teksts ap likmēm, izņemti skripti, stili un navigācija.
- Visi rīki ir vienā modulī `app/tools.py` kā parastas Python funkcijas. Analītikas datu lasīšana (`app/excel_data.py`, `app/anomalies.py`) nav atkarīga no SSH, tāpēc to pašu kodu izmanto arī MCP serveris VM (7. posms).
- Izstrādes laikā laiku pa laikam jāpārbauda arī ar mazāku modeli (Open WebUI vai lokāli), lai atšķirības no Claude atklātu agri.

## Testēšana Posit vidē
- Tests notiek **atsevišķā apakšprocesā** ar laika limitu (piem., 120 s) un pagaidu mapi.
- Apakšprocesam netiek nodoti nekādi slepenie mainīgie (SSH atslēga, MI atslēga). Tas saņem tikai skripta tekstu un vienu `banks.csv` rindu.
- Tests neraksta vēsturē un nemaina failus VM.
- Chromium tiek automātiski lejupielādēts (`playwright install chromium`), ja tā nav. Posit failu sistēma ir pagaidu, tāpēc pēc pārstartēšanas tas notiek atkārtoti.
- Testa rezultāts: veiksmīgs, ja skripts atgriež vismaz vienu likmi, kas atbilst `DATU_FORMATS.md`.
- Pārbaudīts (2026-11-20): Posit Connect Cloud vidē Playwright un Chromium darbojas, swedbank.lv atvērās ~9 s.

## Banku saraksts
Banku saraksts ir VM SQLite datubāzes `data/likmes.db` tabulā `bankas`. Tajā pašā tabulā katram produktam ir arī pēdējā palaidiena statuss (kolonnas `banka`, `statuss`, `likmju_skaits`, `kluda`, `laiks`). Skrāpētājs pēc katra palaidiena (arī vienas bankas) atjauno palaisto produktu statusu, un lietotne statusu nolasa tikai no šīs tabulas. Statuss pieder produktam pēc `regcode`, `url`, `segments`, `produkts`, `skripts`; ja kāda no tām mainīta, produkta statuss ir „nav palaists”.
`config/banks.csv` ir datubāzes saraksta kolonnu kopija Git vēsturei un rezerves kopijai: to pēc katras saraksta izmaiņas pārraksta VM (`runner/db.py`), lietotne to tieši nemaina. Lietotne sarakstu nolasa ar `likmes-cmd banks`, Excel lapas — ar `likmes-cmd sheets`, un abus nosūta ar `likmes-cmd save` (`runner/store.py`): VM zem commit slēdzenes vienā transakcijā pārbauda kontrolsummas un bloķēšanas atzīmes, saglabā lapas un/vai sarakstu, pārbauda, ka katra produkta lapa eksistē un ir tā paša produkta veida, pārraksta abus CSV un izveido vienu commit. Ja datubāzes vēl nav, to pirmajā reizē izveido no `config/banks.csv` un pēdējā statusa `statuss_*.csv` failos.
Galvenā kopija ir VM; to labo Shiny lietotnes cilnē „Veikt izmaiņas” → „Banku produkti” → „Apskatīt/labot produktu” (pa vienam produktam, sk. „Sadaļa „Veikt izmaiņas” saskarnē”). Kolonnas:
- `regcode` — Latvijas bankām reģistrācijas numurs, pēc kura juridisko nosaukumu programma iegūst no Uzņēmumu reģistra (data.gov.lv API); ārzemju bankām reģistrācijas numura vietā raksta valsts kodu (piemēram, `LT`), un bankas nosaukumu nosaka no saites domēna (piemēram, `swedbank.lt`);
- `url` — saite uz lapu ar likmju tabulu;
- `segments` — `Mājsaimniecība` vai `Uzņēmums`;
- `valsts` — valsts divu burtu kods, piemēram, `LV`, `LT`, `EE`; lietotne to formā neprasa, bet nosaka no `regcode` (cipari → `LV`, citādi pats `regcode`);
- `produkts` — `noguldījums` vai `krājkonts`;
- `skripts` — skrāpēšanas skripta nosaukums bez `.py` mapē `scrapers/` (piemēram, `citadele_krajkonts`);
- `lapas` — rezultātu tabulas (Excel lapas), kurās iekļaut produkta likmes, atdalītas ar semikolu (piem., `Latvija majsaimn. term:2;Baltija majsaimn`; `:N` — produkta vieta šajā lapā, ko iestata pogas ▲/▼; bez tā produkts ir aiz sakārtotajiem, pēc bankas nosaukuma); tukšs — produkts Excel failā netiek iekļauts (likmes paliek vēsturē). Lapām jābūt `excel_lapas.csv` sarakstā un tā paša veida kā produkta veids. Lietotājs tās izvēlas logā „Produkts un rezultātu tabulas”. Vecā formāta kolonnu `baltija` (un vecos noteikumus) `runner/db.py` automātiski pārveido par `lapas`;
- `nosaukums` — produkta nosaukums rezultātu tabulā (krājkontu lapās kolonna `Nosaukums`, vēsturē lauks `nosaukums`); neobligāts, ≤ 100 zīmes; tukšs — skripta `PAVEIDS`. Tas ļauj mainīt redzamo nosaukumu, nemainot skriptu (skripts pēc `PAVEIDS` var meklēt sadaļu bankas lapā). Statusa atslēgā tas neietilpst. Iepriekšējā formāta `banks.csv` bez šīs kolonnas tiek pieņemts (kolonna tukša), un `runner/db.py` to pievieno datubāzes tabulai.

### Manuāli ievadītās likmes
`config/manualas_likmes.csv` (Git vēsture un rezerves kopija; to raksta Posit lietotne, `runner/manual.py`): kolonnas `regcode,url,segments,produkts,skripts` (produkta atslēga, tāpat kā statusam), `paveids`, `termins_men` (krājkontam tukšs), `likme`, `min_summa`, `ievadits` (`GGGG-MM-DD HH:MM`), `ievadija`; viena rinda katrai likmei. Produkts ir „manuāls”, ja šajā failā ir tā likmes: VM tā skriptu nepalaiž, bet ņem likmes no faila, statuss **„Traucē robots”**. Mainot produktu („Apskatīt/labot produktu”), tā likmes seko produktam; dzēšot — tiek dzēstas.
Kopsavilkumā un e-pastā ir atsevišķa daļa „Manuāli ievadītās likmes veiksmīgi saglabātas VM” ar produktiem un likmju skaitu; temats — „manuāli ievadītās likmes veiksmīgi saglabātas VM” (ja skrāpēšanas notikumā bija tikai manuālie produkti) vai „visas N izdevās (manuāli ievadītas: M)”. Pie produkta redzams, kad un kas likmes ievadīja („ievadītas manuāli 2026-12-16 17:05 (Anna) — traucē robots”), un brīdinājumos — „<banka> — <produkts>, <segments>: likmes ievadītas manuāli <laiks> (<vārds>), jo bankas vietnei uzstādīta aizsardzība pret robotiem”. Manuāli ievadītie termiņi, kuriem produkta rezultātu tabulās nav kolonnas, Excel failā netiek iekļauti (paliek vēsturē), un par tiem ieteikuma pievienot kolonnas nav.
**Visu banku skrāpēšanā (cron, „Palaist visas bankas”) likmēm jābūt ievadītām pēc iepriekšējās visu banku skrāpēšanas vai šīs skrāpēšanas dienā** (tad visas bankas tajā pašā dienā var palaist vairākas reizes; iepriekšējās laiks — VM failā `data/pedeja_visu_banku_skrapesana.txt`); citādi produktam ir kļūda („ievadi likmes no jauna”), Excel netiek veidots, un e-pastā ir atgādinājums ievadīt likmes un palaist visas bankas vēlreiz. Viena produkta skrāpēšanā šī pārbaude nenotiek.

Viens produkts (banku saraksta rinda) = viena saite + viens produkta veids + viens skripts. Viena banka var būt vairākos produktos (dažādi produktu veidi vai segmenti); viens skripts var tikt izmantots vairākos produktos (piemēram, tas pats noguldījumu skripts mājsaimniecību un uzņēmumu lapai).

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

**Katram produktam skrāpē tikai vienu paveidu.** To, kuru paveidu skrāpēt (piemēram, noguldījums ar procentu izmaksu termiņa beigās vai konkrētais krājkonts), izvēlas lietotājs, rakstot vai labojot bankas skrāpēšanas skriptu. Paveida nosaukums ir skripta sākumā kā konstante (`PAVEIDS = "..."`), tiek saglabāts vēsturē (lauks `paveids`, sk. `DATU_FORMATS.md`), un Excel failā tiek rādīts krājkontu lapās (kolonna `Nosaukums`), ja produktam nav norādīts cits `nosaukums`. Ja lapā ir vairāki paveidi un skripts nevar viennozīmīgi atrast izvēlēto, tā ir kļūda, nevis iemesls paņemt citu paveidu.

Neskrāpē produktus, kuriem vairs netiek slēgti jauni līgumi (piemēram, „jauni līgumi netiek slēgti no 02.12.2019”).

Ja bankas lapā ir likmes vairākiem segmentiem (piemēram, privātpersonām un juridiskām personām), skrāpē tikai to segmentu, kas norādīts `banks.csv`.

## Rezultāts — Excel fails
Excel failu izveido **tikai tad, ja skrāpēšana izdevusies visām bankām, kuru likmes nonāk Excel lapās** (produkti, kas nav nevienā lapā — cilne „Skripti neietekmē rezultātu tabulas” —, visu banku palaidienā netiek skrāpēti un Excel neietekmē). Ja kaut vienai Excel lapas bankai neizdodas, Excel netiek veidots, lietotājs saņem e-pastu par kļūdu, un saskarnē pieejams pēdējais veiksmīgais Excel fails. Veiksmīgo banku dati vēsturē tiek saglabāti arī tad.

Faila nosaukums: `likmes_GGGG-MM-DD.xlsx` (skrāpēšanas datums).

Lapas, to secību, veidu un termiņu kolonnas nosaka lietotājs failā `config/excel_lapas.csv` (sk. „Excel lapas”); kurās lapās ir katrs produkts, nosaka produkta kolonna `lapas`. Produkts var būt vairākās lapās. **Pēdējā lapa vienmēr ir `Info`**, kas aizpildās automātiski un sarakstā netiek norādīta. Lapu nosaukumi ≤ 31 zīme (Excel ierobežojums).

**Programmā nav iepriekš noteikta lapu skaita vai satura.** Lietotājs pats nosaka rezultātu tabulu (Excel lapu) skaitu, nosaukumus, veidu, termiņu kolonnas un secību (cilne „Rezultātu tabulas”) un katram produktam — kurās tabulās tas nonāk (logs „Produkts un rezultātu tabulas”). `Info` vienmēr ir faila pēdējā lapa, un to aizpilda programma.

Kolonnu nosaukumi jāraksta **precīzi kā šeit** (bez garumzīmēm, ar angļu termiņu nosaukumiem) — tā ir lietotāja prasība un izņēmums no garumzīmju noteikuma. Ir tikai divi lapu veidi:
- **krājkonts** — kolonnas `KREDITIESTADE | Nosaukums | Procentu likme`: bankas nosaukums, produkta nosaukums (produkta `nosaukums`; ja tas tukšs — skripta `PAVEIDS`, piem., `Krājrīks`), likme;
- **noguldījums** — kolonnas `KREDITIESTADE | <termiņi>`: termiņu kolonnas nosaka lapas termiņi `excel_lapas.csv` (kolonnu nosaukums: `1 month`, pārējiem `<N> months`, augošā secībā), nevis kods; kolonnas vienmēr ir visas norādītās (arī ja nevienai bankai šāda termiņa nav); ja bankai ir termiņš, kura lapā nav, tas Excel failā netiek iekļauts (vēsturē paliek), un žurnālā un e-pastā ir brīdinājums ar ieteikumu to pievienot.

**`Info`** (pēdējā lapa) — kolonnas `VEIDS | KREDITIESTADE | MIN_SUMMA | SAIKNE`; viena rinda katrai visu pārējo lapu bankai, kurai lapā ir vismaz viena likme (produktus bez lapas un bankas ar tukšu rindu lapā `Info` neiekļauj), lapu secībā:
- `VEIDS` — lapas nosaukums;
- `KREDITIESTADE` — bankas nosaukums (kā attiecīgajā lapā);
- `MIN_SUMMA` — noguldījumu lapām minimālā noguldījuma summa (skaitlis; ja termiņiem tā atšķiras — mazākā; ja lapā nav norādīta — tukšs); krājkontu lapām teksts `Krājkonti`;
- `SAIKNE` — skrāpētā saite (`banks.csv` `url`).

Visās likmju lapās: šūnā ir likme procentos (skaitlis, piemēram, `2.75`); ja bankai šāda termiņa nav, šūna ir tukša; viena rinda = viena banka un skripts (katrs skripts atgriež tikai vienu paveidu; viena banka lapā var būt vairākās rindās, ja skripti atšķiras, piem., Citadele Krājkase un Krājkonts; viens un tas pats skripts lapā divreiz — kļūda, Excel netiek izveidots; vecā vēsturē bez kolonnas `skripts` rindu atšķir saite un paveids; analītikā atkārtotai bankai pievieno nosaukumu, piem., „Citadele — Krājkonts”); rindu secību katrā lapā nosaka lietotājs (pogas ▲/▼ cilnē „Veikt izmaiņas” → „Banku produkti”, saglabāta kolonnā `lapas` kā `lapa:N`), rindas bez iestatītas vietas — beigās pēc bankas nosaukuma; tāda pati secība ir lapā `Info`. Lapas bez datiem tiek izveidotas ar galveni, lai faila struktūra vienmēr būtu vienāda. Ja produktam norādīta lapa, kuras sarakstā nav, vai cita veida lapa, tā netiek iekļauta, un ir brīdinājums. Ja `excel_lapas.csv` ir kļūdains, Excel netiek izveidots (vēsture tiek saglabāta), un e-pastā ir kļūdas teksts.

## Excel lapas
Lapu saraksts ir VM datubāzes `data/likmes.db` tabulā `excel_lapas` (secība = Excel lapu secība). `config/excel_lapas.csv` ir tās kopija Git vēsturei un rezerves kopijai (to pārraksta VM, tāpat kā `banks.csv`); ja tabula ir tukša, to izveido no šī faila. Faila formāts (UTF-8, atdalītājs komats), Excel lapu secībā:
```
lapa,veids,termini
Latvijas majsaimn kraj,krājkonts,
Latvijas uznem,noguldījums,1;3;6;9;12;18;24;36;48;60
```
- `lapa` — nosaukums ≤ 31 zīme, bez `[ ] : * ? / \ ;`, neatkārtojas, nav `Info`;
- `veids` — `krājkonts` vai `noguldījums`; lapā nonāk tikai šī veida produkti;
- `termini` — tikai noguldījumu lapām: mēneši, atdalīti ar semikolu; veseli skaitļi 1–600, bez atkārtojumiem; secība nav svarīga;
- galvenā kopija ir VM (tāpat kā `banks.csv`); lietotājs to labo Shiny lietotnes cilnē „Veikt izmaiņas” → „Rezultātu tabulas” (saskarnē lapas sauc „rezultātu tabulas”): tabulu saraksts (secība, nosaukums, veids, termiņi, produktu skaits; `Info` — pēdējā, automātiska) un katras rindas sākumā (pirmajā kolonnā „Darbības”) pogas ▲, ▼ (secība), „Labot” un „Dzēst”; virs tabulas poga „+ Pievienot rezultātu tabulu”. Pievienošana un labošana notiek uznirstošā logā (nosaukums, veids, termiņi, kolonnu priekšskatījums, komentārs): jaunai — „Pievienot tabulu un saglabāt VM”, esošai — „Saglabāt VM” un „Dzēst tabulu”; „Aizvērt” atmet nesaglabātās izmaiņas. Katra izmaiņa ir viens commit ar automātisku aprakstu (kontrolsumma kā `banks.csv`). Pārdēvējot vai dzēšot lapu, tajā pašā commit tiek mainīta arī banku saraksta kolonna `lapas`; dzēšanas apstiprinājumā redzami ietekmētie produkti. Lapas veidu nevar mainīt, ja tai piesaistīti cita veida produkti;
- pāreja: ja VM ir vecais `excel_termini.csv` un `excel_lapas.csv` vēl nav, `runner/db.py` izveido `excel_lapas.csv` ar sākotnējām lapām un vecajiem termiņiem un dzēš `excel_termini.csv` (commit — ar nākamo saglabāšanu).

## Vēsture
Katrs palaidiens saglabā VM mapē `data/vesture/` divus CSV failus, kuru nosaukumā ir palaišanas datums un laiks:
- `likmes_GGGG-MM-DD_HH-MM-SS.csv` — visas noskrāpētās likmes (arī tad, ja kādai bankai neizdevās); kolonna `lapas` saglabā produkta Excel lapas un `skripts` — produkta skriptu, lai Excel var izveidot arī no vēstures;
- `statuss_GGGG-MM-DD_HH-MM-SS.csv` — katra produkta statuss (izdevās / kļūda + kļūdas teksts). Pēdējais statuss tiek ierakstīts arī datubāzes tabulā `bankas` (sk. „Banku saraksts”); lietotne to lasa no tabulas.

CSV: UTF-8 ar BOM, atdalītājs komats, decimālais punkts. **Vienīgā pastāvīgā vēsture ir VM.** Posit failu sistēma ir pagaidu, tāpēc Shiny lietotne vēsturi nolasa no VM caur SFTP un glabā tikai pagaidu kešā. Testa palaišanas vēsturē neieraksta.

## Bankas nosaukums
Latvijas bankām nosaukumu iegūst no Uzņēmumu reģistra atvērtajiem datiem (data.gov.lv CKAN API) pēc `regcode`; atbildes kešo VM failā `data/registry_cache.json` (7 dienas). Ārzemju bankām — saites domēns bez `www.` (piemēram, `swedbank.lt`).

## E-pasts (SMTP)
Automātiskos e-pastus (palaidiena kopsavilkumu) VM sūta ar **SMTP**, izmantojot Python standarta bibliotēku (`smtplib`, `email`). Tā nav piesaistīta konkrētam pakalpojumam: izstrādē un ieviešanā atšķiras tikai VM `.env` vērtības.
- Iestatījumi VM `.env`: `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM`, `EMAIL_TO` (vairāki saņēmēji, atdalīti ar komatu).
- Tikai šifrēts savienojums ar autentifikāciju: ports **587** (STARTTLS) vai **465** (SSL). Portu 25 neizmanto: Google Cloud un Azure izejošo savienojumu uz to bloķē.
- Izstrādē var lietot, piemēram, atsevišķu Gmail kontu ar lietotnes paroli (app password); ieviešanā — organizācijas SMTP serveri vai releju, kura adresi un piekļuvi iedod IT.
- E-pasta kļūda neaptur palaidienu: kopsavilkums vienmēr tiek saglabāts failā `data/pedejais_kopsavilkums.json` un žurnālā, un lietotne to parāda saskarnē (4. sadaļas 9. funkcija): cilnē „Skriptu iedarbināšana virtuālajā mašīnā (VM)” redzams temats, rinda par Excel failu un e-pasta statuss, bet detalizētais saturs (katrs produkts, brīdinājumi) ir sakļauts zem „Detalizēts kopsavilkums”. Zem kopsavilkuma poga „Lejupielādēt pēdējo veiksmīgo Excel failu” (tas pats fails, kas cilnē „Faili” saraksta pirmais).
- Ja organizācijas pasta serveris SMTP ar paroli neatļauj (piemēram, Microsoft 365, kur paroles autentifikācija SMTP tiek atslēgta), sūtīšanas veidu maina tikai modulī `runner/notify.py` (piem., Microsoft Graph API), nemainot pārējo kodu.

## Ārējā sistēma (žurnāls un Excel faili)
Nākotnē apziņošanu var veikt ārēja sistēma (vēl nav izvēlēta), kas pieslēdzas VM ar SSH atslēgu, paņem izveidoto Excel failu un sūta to tālāk vai, ja Excel nav izveidots, uzzina iemeslu. Tad VM `.env` `SMTP_HOST` atstāj tukšu (VM e-pastu nesūta).
- **Ieraksti:** pēc katras **visu banku** skrāpēšanas (cron, „Palaist visas bankas”), arī pēc avārijas, `runner/run_log.py` pievieno vienu JSON rindu failam `logs/visu_banku_skrapesana.jsonl` (paliek pēdējie 200 ierakstu; vienas bankas vai skripta palaišana netiek ierakstīta). Lauki: `sakts`, `beidzas`, `statuss` (`izdevās` — Excel izveidots / `kļūda` / `avārija`), `excel` (faila nosaukums vai `null`), `excel_iemesls`, `rindas` (`kopa`, `izdevas`), `kludas` (katram neizdevušajam produktam `banka`, `produkts`, `segments`, `skripts`, `kluda`), `bridinajumi`. Pilns kļūdas izklāsts — `logs/run_all.log`.
- **Piekļuve:** atsevišķs VM lietotājs, ko izveido `sudo bash vm/setup.sh --export-user <vārds> "<publiskā atslēga>"`; `authorized_keys` rindā `restrict,command="/usr/local/bin/likmes-export"`, tāpēc tas var izpildīt tikai `vm/likmes-export` (tikai lasīšana, bez sudo): `pedejais [N]` — pēdējie N ieraksti (noklusējums 2, 1–10), `excel likmes_GGGG-MM-DD.xlsx` — faila saturs (stdout). Citas komandas un faila nosaukumi tiek atteikti.
- Ja jauna ieraksta pēc grafika laika nav, skrāpēšana nav sākusies (piem., VM izslēgta vai Python nestartēja); iemeslu meklē `logs/cron.log` (cron rinda izvadi raksta tur).
- `logs/*.log` reizi mēnesī groza logrotate (`/etc/logrotate.d/likmes`, glabā 12); ierakstu failu negroza.

# 3. Tehnoloģijas

| Joma | Tehnoloģija |
|---|---|
| Valoda | Python 3.12 (vienāda versija Posit un VM; Ubuntu 24.04 — 3.12; fiksētās pakotņu versijas prasa 3.12+) |
| Skrāpēšana | `httpx`, `BeautifulSoup4` + `lxml`; `Playwright` (Chromium) lapām, kas likmes ielādē ar JavaScript |
| Datu apstrāde | `pandas` |
| Eksports | `openpyxl` (Excel), CSV |
| Vēstures glabāšana | CSV faili VM mapē `data/vesture/` |
| Saskarne | Shiny for Python, Plotly (analītikas grafiki) |
| Lietotnes izvietošana | izstrādē: lokāli (`shiny run app/app.py`); ieviešanā: Posit Connect (izvietošana no GitLab, piem., GitLab CI ar `rsconnect deploy`) |
| MI čats | `shiny` `ui.Chat` + `chatlas`; izstrādē Claude (Anthropic API), ieviešanā Open WebUI (OpenAI saderīgs API) |
| Skrāpēšanas serveris | Linux VM (Ubuntu 24.04 LTS; izstrādē Google Compute Engine, ieviešanā Azure), Python `venv`, Playwright ar Chromium |
| Plānošana | `cron` uz VM (laika josla `Europe/Riga`); grafiku lietotājs iestata ar roku caur SSH (PuTTY): `sudo crontab -u likmes -e`, rinda `0 6 * * 1 /usr/local/bin/likmes-cmd run >>/opt/likmes/logs/cron.log 2>&1` (pirmdienās 06:00; ceļš — `VM_APP_DIR`) |
| Saziņa Posit ↔ VM | SSH ar atslēgu (`paramiko`): skriptu nolasīšana un nosūtīšana (SFTP), rezultātu lejupielāde, atkārtotas palaišanas komanda |
| Skriptu vēsture | vietējs Git repozitorijs VM mapēs `scrapers/` un `config/`; rezerves kopiju ar `git push` uz rezerves repozitoriju (GitHub → GitLab) sūta Posit lietotne ar deploy key |
| Programmas koda glabāšana | izstrādē GitHub, ieviešanā GitLab (privāts repozitorijs) |
| E-pasts | SMTP (`smtplib` / `email`) no VM, ports 587 (STARTTLS) vai 465 (SSL); SMTP serveris, ports, lietotājs, parole un saņēmēji VM `.env` failā (sk. „E-pasts (SMTP)”) |
| Testi | `pytest` (katram bankas skrāpētājam tests ar saglabātu HTML paraugu) |
| Konfigurācija | VM: `.env` (`python-dotenv`); Posit: vides mainīgie (Vars / secrets). Paroles, atslēgas un adreses nekad netiek rakstītas kodā vai Git |

Galvenie Posit vides mainīgie: `APP_PASSWORD_HASH` (lietotnes paroles jaucējvērtība), `LLM_PROVIDER`, `LLM_URL`, `LLM_MODEL`, `LLM_API_KEY`, `VM_HOST`, `VM_USER`, `VM_SSH_KEY` (privātā atslēga), `VM_HOST_KEY` (VM servera publiskā atslēga, obligāta — citu serveri lietotne nepieņem), `VM_APP_DIR`, `BACKUP_REPO_URL`, `BACKUP_SSH_KEY` (rezerves repozitorija deploy key privātā atslēga).

Ieteicamā mapju struktūra (programmas repozitorijā):
```
scrapers/                # base.py, models.py, _veidne.py (skripta uzbūves paraugs MI); sākotnējie <banka>_<produkts>.py
scrapers/esosie/         # lietotāja sākotnējie skripti — tikai salīdzināšanai, netiek palaisti
config/banks.csv         # sākotnējais banku saraksts (pēc tam galvenā kopija VM)
config/excel_lapas.csv   # Excel lapas: secība, veids, termiņi (pēc tam galvenā kopija VM)
tests/                   # testi un HTML paraugi
runner/                  # run_all.py (izsauc VM), registry.py (UR), history.py, export.py, notify.py
vm/                      # setup.sh, setup_mcp.sh (MCP serveris), likmes-cmd, likmes-export (ārējai sistēmai), env.example
mcp_server/              # server.py — MCP serveris VM (tikai lasīšana, Excel faili)
app/                     # Shiny lietotne: app.py, tools.py (MI rīki), chat.py, script_test.py
sync/                    # vm.py (SSH/SFTP saziņa ar VM)
requirements.txt
README.md                # uzstādīšana soli pa solim, pāreja uz ieviešanas vidi
```
VM struktūra (`VM_APP_DIR`, piem., `/opt/likmes/`): `scrapers/`, `config/` (vietējais Git), `runner/`, `data/likmes.db` (banku saraksts + statuss, Excel lapas, bloķēšanas atzīmes), `data/vesture/`, `data/pedeja_visu_banku_skrapesana.txt`, `data/registry_cache.json`, `output/`, `logs/`, `.env`, `venv/`; ja MCP ieslēgts — `mcp_server/` (pieder root) un `/etc/likmes-mcp.env`.

# 4. Funkcijas

Numurēts, pārbaudāms funkciju saraksts (katru punktu var pārbaudīt ar „jā/nē”).

**Skrāpēšana un dati**
1. Skrāpētājs nolasa visas bankas no `config/banks.csv` un katram produktam, kas ir kādā Excel lapā, izsauc atbilstošo skrāpēšanas skriptu (produkti bez lapas — tikai, ja tos palaiž ar roku).
2. Latvijas bankām nosaukums tiek iegūts no Uzņēmumu reģistra pēc `regcode`; ārzemju bankām — no saites domēna.
3. Tiek skrāpēti tikai termiņnoguldījumi un krājkonti norādītajam segmentam; slēgtie produkti tiek izlaisti.
4. Rezultāti atbilst `DATU_FORMATS.md`, un likmju nosaukumi tiek saskaņoti ar `SINONIMI.md`.
5. Katra palaidiena rezultāti tiek saglabāti vēsturē ar datumu un laiku.
6. Ja skrāpēšana izdevusies visām bankām, kuru likmes nonāk Excel lapās, tiek izveidots Excel fails `likmes_GGGG-MM-DD.xlsx` atbilstoši sadaļai „Rezultāts — Excel fails”; ja kaut vienai no tām neizdodas, Excel netiek veidots (produkti bez Excel lapas Excel neietekmē).
7. Vienas bankas kļūda neaptur pārējo banku skrāpēšanu; katrai bankai tiek reģistrēts statuss (izdevās / kļūda + kļūdas teksts).

**Linux VM (Google → Azure)**
8. VM reizi nedēļā automātiski skrāpē visas bankas, kuru likmes nonāk Excel lapās, izmantojot VM esošos skriptus (bez `git pull`).
9. Pēc palaidiena VM nosūta lietotājam e-pastu ar kopsavilkumu (kuras bankas izdevās, kuras neizdevās un kāpēc). Ja SMTP nav iestatīts vai sūtīšana neizdodas, kopsavilkums tiek saglabāts žurnālā, un lietotne to parāda saskarnē.
10. VM var uzstādīt no jauna ar vienu skriptu (`vm/setup.sh`), kas bez izmaiņām darbojas gan Google, gan Azure VM: Python, atkarības, Playwright, mapes, vietējais Git, atsevišķs lietotājs Posit savienojumam. Grafiku (cron) pēc tam iestata lietotājs ar roku.
11. VM mapes `scrapers/` un `config/` ir vietējs Git repozitorijs; katra izmaiņa no Posit ir commit ar aprakstu un autoru, un pēc tā Posit lietotne nosūta VM `scrapers/` un `config/` kopiju uz rezerves repozitoriju (GitHub/GitLab); neizdevies push tiek parādīts saskarnē un atkārtots.

**Shiny lietotne**
12. Lietotne nolasa no VM jaunākos rezultātus, vēsturi un kļūdas.
13. Lietotājs redz katras bankas pēdējā VM palaidiena statusu un kļūdu tekstus.
14. Lietotājs redz pilnu banku un saišu sarakstu un var pievienot, labot un dzēst bankas (izmaiņas tiek nosūtītas uz VM ar commit).
30. Lietotājs var pievienot, labot (nosaukums, veids, termiņu kolonnas), pārkārtot un dzēst Excel lapas (`config/excel_lapas.csv`) un katram produktam izvēlēties vienu vai vairākas lapas; `Info` vienmēr ir pēdējā un aizpildās automātiski; pirms nosūtīšanas uz VM saraksts tiek pārbaudīts, izmaiņa tiek nosūtīta ar commit.
15. Lietotājs var lejupielādēt pēdējo veiksmīgo Excel failu (lietotāja lapas un pēdējā `Info`; termiņi mēnešos kā kolonnas) vai CSV.
16. Analītikas sadaļa izmanto tikai izveidotos Excel failus: rezultātu tabulas kā Excel lapās, kur mainījusies vai jauna likme ir gaiši sarkana (salīdzina ar iepriekšējo Excel failu vai lietotāja izvēlētu), un MI veidotus Plotly grafikus un tabulas (sk. „Analītika”).
17. Lietotājs var notestēt vienas bankas skriptu Posit vidē un redzēt rezultātu (bez ierakstīšanas vēsturē).
18. Lietotājs var no saskarnes palaist atkārtotu skrāpēšanu VM (vienai bankai vai visām) un redzēt tās statusu.
19. Poga „Atjaunināt VM kodu” nosūta uz VM kopīgos moduļus (`base.py`, `models.py`, `runner/`), nepārrakstot VM esošos banku skriptus. Cilnē „Mainīt iestatījumus” redzams, vai VM ir jaunākā VM koda versija (salīdzina šos failus un `likmes-cmd` ar lietotnes versiju, neņemot vērā rindu beigas) un kuri faili atšķiras. Versiju pārbauda, atverot lietotni; ja VM nav jaunākā versija, pēc vārda ievadīšanas parādās paziņojums ar atšķirībām un pogu „Atjaunināt VM kodu” (pogas nav, ja atšķiras tikai `likmes-cmd`, ko atjaunina `vm/setup.sh`), un, kamēr atšķirības pastāv, izvēlnes poga „Mainīt iestatījumus” ir sarkana.

**MI čats un skriptu labošana**
20. Lietotnē ir MI čats; no kļūdu saraksta ar pogu „Labot ar MI” čats saņem banku, kļūdas tekstu un skriptu.
21. MI pieejami rīki vismaz: banku saraksta nolasīšana, VM kļūdu nolasīšana, bankas lapas HTML iegūšana (tiešsaistē, saīsināts), skripta nolasīšana, labota skripta sagatavošana, skripta testēšana, manuālo likmju lauku aizpildīšana no ekrānšāviņa (`set_manual_rates`). Analītikā (tikai lasīšana, tikai Excel faili): `results_overview`, `show_table`, `chart_history`, `chart_banks`, `chart_terms`, `find_anomalies`.
22. Labotais skripts tiek parādīts blakus VM versijai (izmaiņas izceltas, jauno versiju var labot ar roku) kopā ar MI testa rezultātu; uz VM to nosūta tikai pēc veiksmīga lietotāja „Testēt lietotnē” un apstiprinājuma („Apstiprināt un nosūtīt uz VM”).
23. Pirms nosūtīšanas VM tiek izveidota rezerves kopija; commit aprakstā ir banka un īss izmaiņu apraksts; jebkuru labojumu var atsaukt no saskarnes.
24. MI pakalpojumu (Claude / Open WebUI) maina tikai ar vides mainīgajiem, bez koda izmaiņām.
26. Divi lietotāji nevar vienlaikus labot vienu skriptu, `banks.csv` vai `excel_lapas.csv`: darbojas bloķēšanas atzīme (ar automātisku beigšanos) un kontrolsummas pārbaude pirms nosūtīšanas (sk. „Divi lietotāji”).

**Sadaļa „Veikt izmaiņas” (cilne „Banku produkti”)**
27. Lietotājs redz visu banku skriptu sarakstu ar statusu, var apskatīt skripta saturu koda redaktorā un redzēt tā izmaiņu vēsturi ar divu versiju salīdzinājumu un atjaunošanu, kā arī dzēst skriptu kopā ar tā produktiem (ar commit un rezerves kopiju).
28. Lietotājs var labot skriptu ar roku koda redaktorā; labojums tiek nosūtīts uz VM tikai pēc sintakses pārbaudes, veiksmīga testa Posit vidē un apstiprinājuma.
29. Lietotājs var izveidot jaunu skriptu no veidnes (ar roku vai ar MI) un kopā ar to pievienot produktu (`banks.csv` rindu).
31. Bankām, kuru lapā traucē robotu pārbaude, lietotājs var ievadīt likmes manuāli (ar roku vai MI nolasa no ekrānšāviņa), apskatīt un nosūtīt uz VM; produkts ir ar statusu „Traucē robots” (dzeltens), VM tā skriptu nepalaiž, Excel bez svaigi ievadītām likmēm netiek veidots; kad skripts atkal izdodas, produkts kļūst parasts (sk. „Likmes manuāli”).

**MCP serveris (neobligāti)**
25. MCP serveris VM (`mcp_server/server.py`) ar **tikai lasīšanas** rīkiem, kas izmanto tikai veiksmīgos Excel failus (`output/likmes_*.xlsx`): `list_results` (faili, rezultātu tabulas, kolonnas, bankas), `get_table`, `rate_history`, `compare_files`, `find_anomalies` (tie paši noteikumi kā lietotnē). To pieslēdz Claude pārlūkā (pielāgots savienotājs) vai Open WebUI. Rīkiem nav failu ceļu, komandu vai rakstīšanas. Ieslēdz ar `sudo bash vm/setup_mcp.sh <nosaukums>` (piem., `34-1-2-3.sslip.io`), izslēdz ar `--off`, žetonu maina ar `--new-token`. Adrese: `https://<nosaukums>/<žetons>/mcp`. VM ārējai IP adresei jābūt statiskai (nosaukums veidots no tās). **Stāvoklis:** uzstādīts izstrādes Google VM (2026-12-21) — ugunsmūra noteikums `likmes-mcp-https` (TCP 443) ar tīkla birku `likmes-mcp`, claude.ai savienotājs „Banku likmes”. Adrese ir slepena: to nerāda ekrānšāviņos un neraksta dokumentos vai Git.

# 5. Ierobežojumi

- **Saskarnes valoda:** visi lietotājam redzamie teksti (saskarne, e-pasti, Excel lapu nosaukumi) ir latviešu valodā ar pareizām garumzīmēm un mīkstinājuma zīmēm (UTF-8). Izņēmums: rezultātu tabulu (Excel lapu) nosaukumi, ko ievada lietotājs, un kolonnas, kas noteiktas sadaļā „Rezultāts — Excel fails”.
- **Terminoloģija saskarnē:** lietotnē nelieto vārdu „palaidiens” — tā vietā „skrāpēšanas notikums” (piem., „pēdējā skrāpēšanas notikuma statuss”). Banku saraksta (`banks.csv`) rindu saskarnē sauc „produkts” (piem., „produkta skripts”, „Dzēst produktu”), bet kolonnu `produkts` (noguldījums/krājkonts) — „produkta veids”; vārdu „rinda” lieto tikai burtiskai tabulas, faila vai žurnāla rindai. Cilne ar banku statusu un skrāpēšanas palaišanu VM saucas „Skriptu iedarbināšana virtuālajā mašīnā (VM)”. Excel faila lapas saskarnē sauc „rezultātu tabulas”; vārdu „Excel” lieto tikai tur, kur runa ir tieši par Excel failu (piem., cilnē „Faili”).
- **Komentāri:** īsi un skaidri, latviešu valodā; paskaidro *kāpēc*, nevis atkārto kodu.
- **Koda apjoms:** katrs modulis kompakts (orientējoši līdz ~200 rindām); neraksti funkcijas, kas netika prasītas.
- **Koda kvalitāte:** nosaukumi angliski `snake_case` (PEP 8), tipu anotācijas, kopējā loģika bāzes modulī, nevis dublēta katrā bankas skriptā.
- **Vienots kods:** skrāpētājs nedrīkst būt atkarīgs no Windows vai Linux specifikas (ceļiem izmanto `pathlib`), lai tas pats kods strādātu lokāli, Posit un VM.
- **Pārnesamība:** nekādu izstrādes vides (lokālais dators, Claude, GitHub) pieņēmumu kodā; viss, kas atšķiras starp vidēm, ir vides mainīgajos.
- **Posit failu sistēma ir pagaidu:** Posit vidē nedrīkst glabāt neko, kas jāsaglabā ilgstoši (skripti, vēsture, `banks.csv`) — tas viss ir VM.
- **Drošība:**
  - paroles, SMTP dati, SSH atslēgas un API atslēgas tikai `.env` failos vai Posit slepenajos mainīgajos, nekad kodā vai Git; atslēgu maiņa — tikai mainīgā vērtība (Posit to pārstartē), bez koda izmaiņām;
  - lietotne publiskā Posit vidē ir aizsargāta ar paroli (sk. „Divi lietotāji” — „Lietotnes parole”); MI API atslēgai ieteicams tēriņu limits pakalpojuma konsolē;
  - VM piekļuve tikai ar SSH atslēgu (bez paroles); mākoņa ugunsmūrī (Google VPC ugunsmūra noteikumi / Azure tīkla drošības grupa) no interneta atvērts tikai SSH ports. Izstrādē (lietotne darbojas izstrādātāja datorā ar mainīgu IP adresi) ports ir atvērts internetam; ieviešanā — tikai Posit Connect servera adresei;
  - **izņēmums — MCP serveris (25. funkcija):** ja tas ieslēgts, ugunsmūrī atvērts arī **TCP 443** (HTTPS). Tas ir nepieciešams MCP servera nodrošināšanai: Claude pārlūkā savienojas ar MCP serveri no Anthropic serveriem (mainīgas adreses), nevis no lietotāja datora, tāpēc serverim jābūt sasniedzamam no interneta. Risku mazina: serveris darbojas kā atsevišķs lietotājs `likmes-mcp` ar systemd ierobežojumiem un var lasīt tikai `output/` un programmas kodu (`.env`, `data/`, `.git`, `logs/` — nepieejami); klausās tikai `127.0.0.1`, internetam to nodod Caddy ar Let's Encrypt sertifikātu (ports 80 netiek lietots); adresē ir slepens žetons (≥ 32 zīmes, glabājas `/etc/likmes-mcp.env`, tikai root), bez tā — 404, un tas netiek rakstīts žurnālos; tiek pārbaudīta Host galvene; rīki tikai lasa. Kad MCP nav vajadzīgs — `vm/setup_mcp.sh --off` un ports 443 jāaizver;
  - Posit savienojumam VM ir atsevišķs lietotājs, kas drīkst rakstīt tikai `scrapers/`, `config/` un `runner/` mapēs (`runner/` — tikai pogai „Atjaunināt VM kodu”) un palaist `likmes-cmd` (skrāpēšana, commit);
  - rezerves repozitorija deploy key (Posit slepenais mainīgais `BACKUP_SSH_KEY`) ir rakstīšanas tiesības **tikai** rezerves repozitorijam, nevis programmas koda repozitorijam; VM šīs atslēgas nav;
  - uz VM nonāk tikai kods, kas izgājis testu Posit vidē un ko apstiprinājis lietotājs;
  - testējamais skripts darbojas atsevišķā procesā bez piekļuves slepenajiem mainīgajiem; tā kā process ir ar to pašu OS lietotāju (var lasīt `/proc/<pid>/environ` un failus), pirms testa `app/code_guard.py` pārbauda skripta tekstu: atļauti tikai likmju nolasīšanai vajadzīgie moduļi (`re`, `json`, `bs4`, `httpx`, `playwright.sync_api` u.c. un `.base`, `.models`, `<banka>_common`), aizliegtas `open`, `eval`, `exec`, `getattr`, `__dunder__` nosaukumi, atribūti `.os`, `.environ` u.tml. un teksts `/proc`, `.env`, `file://` u.tml.; ja pārbaude neiziet, tests netiek palaists;
  - Python pakotņu versijas `requirements.txt` ir fiksētas (`==`), lai Posit instalētu pārbaudīto; pirms katras izvietošanas — `pip-audit -r requirements.txt` (Windows: `$env:PYTHONUTF8=1`);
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
   6. pārcelšana uz ieviešanas vidi: Azure VM (sk. „VM pārcelšana no Google uz Azure”), Posit Connect, Open WebUI, GitLab (programmas kods un rezerves repozitorijs); pārbaude ar Open WebUI modeli (vēl nav izpildīts; instrukcija — `README.md` 4. nodaļa, jauna uzstādīšana — 5. nodaļa);
   7. (neobligāti) MCP serveris tikai lasīšanai VM — 25. funkcija (izpildīts 2026-12-21, uzstādīts Google VM).

---

**Svarīgi:** Ja prasības nav skaidras, **pirms koda rakstīšanas uzdod jautājumus.** Neuzmini būtiskas lietas — labāk pajautā 2–3 konkrētus jautājumus un tikai tad sāc darbu.
