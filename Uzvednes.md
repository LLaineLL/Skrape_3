# Uzvedņu žurnāls — banku likmju skrāpētājs

**Sagatavots:** 2026-12-20; papildināts 2026-12-21 (prezentācija, MCP serveris, lietotāja ceļvedis lietotnē, `README.md`)

Žurnālā apkopots, kā projekts tapa sadarbībā ar MI asistentu (Claude Code): kuras uzvednes bija būtiskākās, kādas lielākās kļūdas pieļāva MI un ko no tā var mācīties. Uzvedņu citāti ir saīsināti un ar izlabotām pārrakstīšanās kļūdām. Privātā informācija (IP adreses, servera ID, ceļi datorā, vārdi) ir izņemta.

## Saturs

1. [Par žurnālu](#1-par-žurnālu)
2. [Projekta posmi](#2-projekta-posmi)
3. [Būtiskākās uzvednes](#3-būtiskākās-uzvednes)
4. [MI lielākās kļūdas](#4-mi-lielākās-kļūdas)
5. [Secinājumi un ieteikumi uzvednēm](#5-secinājumi-un-ieteikumi-uzvednēm)

---

## 1. Par žurnālu

**Avoti:**
- 19 Claude Code sarunu vēstures (2026-11-20 … 2026-12-20). No tām ņemtas tikai lietotājas uzvednes, bez sistēmas paziņojumiem un rīku rezultātiem. MI atbildes izmantotas, lai noteiktu kļūdu cēloņus.
- 97 git commit (2026-11-25 … 2026-12-20).
- Projekta dokumenti: `AGENTS.md`, `T1.md`, `TEHNISKAIS_APRAKSTS.md`, `LIETOTAJA_PAMACIBA.md`.

**Statistika:**

| Rādītājs | Vērtība |
|---|---|
| Sarunas | 19 |
| Lietotājas uzvednes | 408 |
| no tām tikai „commit” / „push” lūgumi | ~100 (aptuveni ceturtā daļa) |
| no tām sākas ar „Pilnveido…” | 35 |
| no tām jautājumi („Kā…?”, „Vai…?”, „Kāpēc…?”) | ~55 |
| Git commit | 97 |
| Intensīvākās dienas | 2026-12-16 (108 uzvednes, 17 commit) un 2026-12-20 (109 uzvednes, 43 commit) |
| Papildinājums 2026-12-21 (tā pati 19. saruna) | ~40 uzvednes, 14 commit (kopā ~111): prezentācija, MCP serveris, uzstādīšana VM |
| Papildinājums 2026-12-21 vakarā (nākamā saruna) | 10 uzvednes, 4 commit (`1b7f8ba` … šis papildinājums): ceļvedis lietotnē, `README.md`, prezentācijas slaids |

Uzvednes pa dienām (Rīgas laiks): 11-20 — 12, 11-23 — 20, 11-25 — 9, 11-27 — 3, 11-30 — 2, 12-02 — 2, 12-04 — 11, 12-05 — 16, 12-07 — 11, 12-08 — 20, 12-09 — 40, 12-10 — 14, 12-11 — 3, 12-14 — 2, 12-16 — 108, 12-17 — 5, 12-18 — 14, 12-19 — 7, 12-20 — 109.

**Kā atlasītas būtiskākās uzvednes.** Uzvedne ir būtiska, ja tā:
- noteica arhitektūru vai lielu funkciju;
- mainīja projekta virzienu;
- ir labs uzvednes veidošanas paraugs.

**Kā noteiktas MI kļūdas.** Atlasītas lietotājas uzvednes, kas ziņo par nepareizu darbību („nestrādā”, „nerāda”, „kāpēc…”). Pēc MI atbildes un labojuma commit noteikts, vai kļūdu bija pieļāvis MI vai tā bija vides problēma (piemēram, neaktivizēta `.venv`, aizņemts ports). Vides problēmas kļūdu sarakstā nav iekļautas.

---

## 2. Projekta posmi

Posmi atbilst `AGENTS.md` 6. sadaļai.

| Laiks | Posms | Galvenās uzvednes | Commit |
|---|---|---|---|
| 11-20 … 11-25 | **1. Skrāpētājs un dati** (lokāli): banku skripti, vēsture, Excel ar lietotājas lapām, Uzņēmumu reģistrs | „Izlasi Agents.md… Vispirms uzdod jautājumus un parādi plānu”; Excel lapu formāts | `a466196` (pirmais commit) |
| 11-23 … 12-04 | **2. Linux VM**: vispirms Azure, tad izstrādei Google Cloud, `setup.sh`, cron, SMTP e-pasts, vietējais Git | „izstrādes procesā izmantošu Google VM, … pēc tam Azure”; „grafiku uzstādīšu ar PuTTY” | `c892cc6`, `cd09c3d`, `b52d807`, `346bedb` |
| 12-04 … 12-05 | **3.–5. Shiny lietotne, skriptu tests, MI čats** | „sadaļā ar statusiem iespēja iedarbināt skriptu un kopā ar MI to salabot”; „čata logs lietotnē” | `cb28ce2`, `75dde88`, `80b5c94` |
| 12-07 … 12-10 | **Saskarnes pilnveide un datubāze**: SQLite, Excel lapu pārvaldība, rindu secība, MI noteikumi, analītika | „banks.csv … SQLite tabulā”; „izskatu tuvināt Excel”; „Analītika — tikai dati no Excel” | `6da60e3` … `7a6777f` (21 commit) |
| 12-16 | **Jaunas iespējas un drošība**: manuālās likmes („Traucē robots”), parole, drošības pārbaudes, ārējā sistēma, publicēšana Posit Connect Cloud | „bankas … ar aizsargu pret robotiem”; „lai svešinieki nevar … tērēt manus MI API tokenus” | `83d2a18` … `2ac3410` (17 commit) |
| 12-18 … 12-20 | **Lietojamība**: vienota sadaļa „Veikt izmaiņas”, divu soļu ceļš līdz VM, terminoloģija, „Sākums”, kompakta saskarne | „Svarīgi veidot šo lietotni intuitīvu lietotājam”; „rinda … pēc būtības ir produkts” | `75c94ff` … `3473c13` (37 commit) |
| 12-20 | **Dokumentācija** | „izstrādi beidzam un izveidojam visu nepieciešamo dokumentāciju” | `94ec24b` … `55ecd9e` |
| 12-21 | **Prezentācija** (10 slaidi, HTML) | „prezentāciju HTML failā, kurā ir 6 līdz 12 slaidi” | `93889a1` … `11663c7` |
| 12-21 | **7. MCP serveris** VM (tikai lasīšana) un uzstādīšana Google VM | „vai varam izveidot vienkāršu MCP serveri … lai Claude pārlūkā lietotājs var … iegūt analītiku par likmju izmaiņām?” | `fe9cfb5`, dokumentācija `4e277d9` … `466a326` |
| 12-21 | **Lietotāja ceļvedis lietotnē** (`LIETOTAJA_PAMACIBA.md` logā „Sākumā”, tikai pēc paroles) | „Lietotāja pamācību pievieno lietotnē lapā Sākums … zem pogas Atvērt lietotāja ceļvedi” | `1b7f8ba` |
| 12-21 | **`README.md`** — uzstādīšana soli pa solim un pāreja uz ieviešanas vidi; prezentācijā jauns slaids | „Izveido priekš repozitorija README.md ar palaišanas norādēm, kā pāriet no izstrādes vides uz reālo vidi” | `9a148ef`, `e8e9cee` |

6. posms (pārcelšana uz Azure, organizācijas Posit Connect, Open WebUI, GitLab) nav veikts, bet tā instrukcija soli pa solim ir `README.md` 4. nodaļā.

---

## 3. Būtiskākās uzvednes

### 3.1. Sākums un arhitektūra

**1. Projekta sākums ar instrukciju failu** — 2026-11-20
> „Izlasi Agents.md, SINONIMI.md un DATU_FORMATS.md. Projekta saknē ir banks.csv un mani esošie skrāpēšanas skripti. Atļauju tos pārvietot… Pārbaudi, vai banks.csv kolonnas atbilst Agents.md, un parādi atšķirības. … Manus esošos skriptus izmanto kā pamatu jaunajiem skriptiem. Vispirms uzdod jautājumus un parādi plānu, pirms raksti kodu.”

**Kāpēc būtiska:** Uzvedne nosauca avotus, deva skaidras atļaujas (ko drīkst pārvietot), noteica pirmo pārbaudi un prasīja plānu pirms koda. `AGENTS.md` kļuva par pastāvīgu specifikāciju, ko MI turpmāk atjaunināja kopā ar kodu. **Rezultāts:** 1. posms, `a466196`.

**2. Precīzs rezultāta formāts** — 2026-11-23
> „…rezultātu Excel failā būtu šādas lapas ar šādām kolonnām: Lapa Latvijas majsaimn kraj, ailes KREDITIESTADE, Nosaukums, Procentu likme… Lapās „Latvijas uznem” un „Latvija majsaimn. term” ir ailes KREDITIESTADE, 1 month, 3 months…”

**Kāpēc būtiska:** Rezultāts tika aprakstīts burtiski (lapas, kolonnas, piemēri), tāpēc MI nebija jāmin. Uzreiz sekoja jautājums „Vai lietotājam būs iespēja pievienot jaunu aili, ja parādās jauns termiņš?”. No tā vēlāk izauga pilna rezultātu tabulu pārvaldība (`excel_lapas.csv`, commit `c35314b`).

**3. Divas vides: izstrāde un ieviešana** — 2026-11-25
> „Izstrādes procesā izmantošu Google virtuālo mašīnu, bet kad būs izstrādāta programma, tad izmantošu Azure… Bet, kad programma strādās, to daļu, kas attiecas uz Google VM, būs jāpārliek uz Azure VM. Vai to ņem vērā?”

**Kāpēc būtiska:** No šīs uzvednes radās princips „viens kods, atšķiras tikai vides mainīgie” un VM pārcelšanas plāns. **Rezultāts:** `c892cc6`.

**4. Sarunas kopsavilkums nākamajai sarunai** — 2026-11-25
> „Pirms turpinu, lūdzu uzraksti kopsavilkumu, kuru varu ielikt jaunā sarunā, kur turpināšu nākamos soļus…”

**Kāpēc būtiska:** Tas ir labs paņēmiens garos projektos. Nākamā saruna sākās ar strukturētu kontekstu („Atbildi latviski, vienkārši un pa soļiem (esmu iesācēja VM/SSH jomā)…”), un MI nebija jāpēta viss no jauna.

**5. Rezerves kopiju veido lietotne, nevis VM** — 2026-12-04
> „Es gribētu, ka rezerves skriptus saglabā nevis VM, bet Posit Connect Cloud, jo… Posit programma būs tā, ar kuras palīdzību lietotājs kopā ar MI veiks labojumus skrāpēšanas skriptos, kas pēc tam tiks nogādāti uz VM.”

**Kāpēc būtiska:** Uzvedne noteica galveno arhitektūras lēmumu: VM nav ne MI, ne rezerves repozitorija atslēgas, bet visas izmaiņas nonāk VM tikai caur lietotni. **Rezultāts:** `346bedb`, `sync/backup.py`.

**6. Lietotnes kodols: statuss + palaišana + labošana ar MI** — 2026-12-04
> „Gribu, lai sadaļā, kur ir redzami katra skrāpētā faila statuss, būtu iespēja iedarbināt skrāpēšanas skriptu un lietotājam kopā ar MI ir iespēja to salabot (saskarnē ir MI čata logs, kas pieslēgts modelim ar API atslēgu…).”

Un precizējums: „Gribu, lai lietotnē būtu čata logs, nevis šeit vēl API slēgt klāt.”

**Kāpēc būtiska:** Uzvedne noteica, ka MI ir lietotnes daļa (`chatlas`, rīku izsaukšana), nevis izstrādes rīks. **Rezultāts:** `cb28ce2`, `80b5c94`.

**7. Pāreja uz SQLite** — 2026-12-08
> „Vēlos veikt izmaiņas, lai banks.csv vairs nav csv failā, bet SQLite tabulā, un šajā tabulā pievieno kolonnu, kurā parāda skripta izpildes statusu. Tad varētu izmantot tikai šo tabulu nevis divas, kā tagad.”

Pēc tam: „Ja ir ieguvums no SQLite lietošanas, tad tagad arī pārejam uz SQLite lietošanu plašāk.”

**Kāpēc būtiska:** Uzvedne norādīja ne tikai vēlamo risinājumu, bet arī iemeslu („tikai vienu tabulu”). Tāpēc MI varēja piedāvāt plašāku risinājumu: transakcijas, bloķēšanas atzīmes, rezultātu tabulu sarakstu. **Rezultāts:** `6da60e3`, `cc05850`.

**8. Atteikšanās no MCP servera analītikai** — 2026-12-10
> „Pirms pilnveides atradīsim labāko risinājumu. Ko saki par ideju, ka izveidojam MCP serveri VM pusē, kuru izmanto MI un tas veido analītiskos grafikus? Analītikai jāizmanto tikai dati, kas iekļauti Excel failā.”

**Kāpēc būtiska:** Uzvedne sāka ar diskusiju, nevis uzdevumu. Tika nolemts, ka MI rīki darbojas lietotnē (`app/tools.py`) un VM paliek bez MI un ar atvērtu tikai SSH portu. **Rezultāts:** `75abffa` (analītika no Excel failiem, grafikus zīmē lietotnes kods).

### 3.2. Saskarne un lietojamība

**9. „Kā Excel lapa”** — 2026-12-07 un 12-08
> „Izveido tādu saskarni kā Excel lapa, kurā lietotājs var pievienot rindu, dzēst rindu, veikt izmaiņas rindā, nevis kā tagad ar to formu, jo tā nav saprotama intuitīvi. Attēlu pievienoju…”
> „Tabula ir jāpārkārto, ka skripti atrodas sadalīti pa cilnēm kā Excel lapām. Vai ir iespējams izskatu tuvināt Excel?”

**Kāpēc būtiska:** Uzvedne deva lietotājam pazīstamu paraugu (Excel) un pievienoja ekrānšāviņu ar pašreizējo stāvokli. No tās radās cilnes pa rezultātu tabulām, Excel filtri un krāsainas cilnes. **Rezultāts:** `7adaf1e`, `c35314b`, `83d2a18`.

**10. Darbības ar pogām katrā rindā** — 2026-12-08
> „Laikam problēma ir tāda, ka, ja izvēlos rindu, tā uzreiz apakšā tiek parādīts logs… Piedāvāju pilnveidot, lai pie katras rindas ir iespēja izvēlēties, dzēst, labot skriptu, tad atveras logs, kurā to dara. Jauna skripta pievienošana ir atsevišķa poga.”

**Kāpēc būtiska:** Uzvedne apvienoja kļūdas aprakstu, iespējamo cēloni un risinājumu. Tas joprojām ir lietotnes darbības princips. **Rezultāts:** `21a3bba`.

**11. Terminoloģija** — 2026-12-09, 12-09, 12-20
> „Lietotnē nelieto vārdu palaidiens, bet to aizstāj ar skrāpēšanas notikums.”
> „Visur, kur ir Excel lapas, maini uz Rezultātu tabulas. Excel paliek tikai tajās vietās, kur tiešā veidā ir runa par Excel failu…”
> „Lietotnē daudzās vietās parādās vārds rinda, bet pēc būtības tas ir produkts… lūdzu, šo sakārto.”

**Kāpēc būtiska:** Vienoti termini padarīja saskarni saprotamu lietotājam, kas nav programmētājs. Noteikumi tika ierakstīti `AGENTS.md` 5. sadaļā, tāpēc MI tos ievēroja arī turpmāk. **Rezultāts:** `08cd2f1`, `e7d732b`, `a69038f`.

**12. MI noteikumi, ko var labot lietotājs** — 2026-12-09
> „Ko MI izmanto kā palīgu, lai veidotu vai labotu skriptus?” → „Pilnveido, lai pastāvīgos noteikumus lietotājs var atvērt un paskatīties un veikt labojumus tajos… Iestatījumos parāda, vai VM ir jaunākā VM koda versija.”

**Kāpēc būtiska:** Pirms prasības tika uzdots jautājums, lai saprastu, kā sistēma darbojas. Tagad MI uzvedību var mainīt bez programmēšanas. **Rezultāts:** `fc7310c`.

**13. Vienota sadaļa „Veikt izmaiņas”** — 2026-12-19
> „Pilnveido, lai zem vienas pogas „Veikt izmaiņas” atrastos atsevišķās cilnēs… tagad esošais… Svarīgi veidot šo lietotni intuitīvu lietotājam. Veicot šo pilnveidi, veic arī atbilstošās izmaiņas paziņojumos, kur ir atsauces uz pogu nosaukumiem…”

**Kāpēc būtiska:** Uzvedne paredzēja blakusefektu (veci pogu nosaukumi paziņojumos) un uzreiz to iekļāva uzdevumā. **Rezultāts:** `97b350e`. Vēlāk cilnes pārdēvētas par „Skripti → Banku produkti → Rezultātu tabulas” bultas formā (`e42e299`).

**14. Divi soļi līdz VM** — 2026-12-19
> „…skripta labošanas gadījumā vispirms ir redzams tikai jaunās skripta versijas salīdzinājums ar iepriekšējo… MI veiktā testa rezultāts, poga Testēt lietotnē un poga Atcelt izmaiņas. Pēc testa lietotnē parādās nākamā iespēja ar ziņojumu „Izmaiņas vēl nav nogādātas…””

**Kāpēc būtiska:** Uzvedne aprakstīja plūsmu soli pa solim lietotāja skatījumā. Tas padarīja redzamu drošības principu „uz VM tikai notestēts un apstiprināts kods”. Pārbaudot šo plūsmu, atklājās viena no nopietnākajām MI kļūdām (4.1). **Rezultāts:** `ab11c87`, `09f99b8`.

**15. Mazāk, nevis vairāk** — 2026-12-18 un 12-20
> „Izņem iespēju Saglabāt kā jaunu rindu.”
> „Noņem pogu „Pievienot likmes manuāli”… Poga nav vajadzīga, jo parasti lietotājs pie secinājuma par likmju manuālu ievadi nonāks, kad būs veikti skriptu testi.”

**Kāpēc būtiska:** Lietotāja ceļš tika vienkāršots, un uzvednē bija pamatojums, kāpēc. Tāpēc MI pogu pārcēla tur, kur tā vajadzīga (skripta labošanas logā, `656b184`), nevis vienkārši izdzēsa. **Rezultāts:** `75c94ff`, `61e641c`.

### 3.3. Jaunas iespējas

**16. Robotu aizsardzība un manuālā likmju ievade** — 2026-12-16
> „Ir parādījies jauns scenārijs, ir bankas, kuru vietnēm ir uzlikts aizsargs pret robotiem… Pievienot likmes manuāli, kur sākumā parādās gandrīz tāda pati forma kā zem pogas Jauna banka ar jaunu skriptu… pogas Atcelt, Ievadīt manuāli, Ievadīt ar MI, Ar MI testēt vietni…”

Un turpinājumi: „likmju ievade izskatās kā tabula, … lai lietotājs var iekopēt kā Excel”; Excel tiek veidots tikai ar svaigi ievadītām likmēm.

**Kāpēc būtiska:** Uzvedne sākās ar problēmu, tad aprakstīja formu un pogas un izmantoja esošu formu kā paraugu. Tā ir lielākā funkcija, kas pievienota pēc sākotnējās specifikācijas. **Rezultāts:** `0da7f51`, `59f14b0`, `16c2a56`, `f39ffab`.

**17. Drošība publiskā vidē** — 2026-12-16
> „Posit Connect sākumā būs publiski pieejams, tāpēc vēl ir jādomā par ierobežojumiem…, lai svešinieki nevar brīvi darboties uz manas virtuālās mašīnas un tērēt manus MI API tokenus. … Vispirms diskutējam par šo tēmu un izmaiņas neveic.”

Lēmums: „Der viena parole, pēc kārtas drīkst trīs nepareizas paroles ievadīt. Pēc tam paroli var ievadīt pēc stundas.” Sekoja: „Pirms izplatu… gribētu veikt drošības pārbaudes, piemēram, pip-audit.”

**Kāpēc būtiska:** Atklāti nosauktais risks un skaidrs „vispirms diskutējam” ļāva pieņemt lēmumu, pirms kods tika mainīts. **Rezultāts:** `e1e962a` (parole), `861798d` (pip-audit, bandit, gitleaks), `ce85aac` (MI aizliegts lasīt `.env`).

**18. Ārējā sistēma un žurnāli** — 2026-12-16
> „Nākotnē plānoju atteikties no apziņošanas, ko veic VM, bet apziņošana nāktu no citas vietnes, kas pieslēdzas VM un regulāri paņem izveidotos rezultātu failus un neveiksmes gadījumā no log iegūst kļūdas iemeslu.”

**Kāpēc būtiska:** Uzvedne aprakstīja nākotnes vajadzību un precizēja, kas ārējai sistēmai interesē (tikai visu banku skrāpēšana, pēdējie divi notikumi). **Rezultāts:** `2ac3410` (`likmes-export`, JSONL žurnāls, ierobežots SSH lietotājs).

**19. Viena saruna — viens produkts** — 2026-12-20
> „Pilnveido, lai MI asistents pie jauna produkta ievades neatceras iepriekšējo sarunu… Iepriekš veidoju skriptu ar MI par vienu banku…, pēc tam gribēju izveidot skriptu par citu banku, bet mulsina, ka turpinās iepriekšējā saruna.”

**Kāpēc būtiska:** Uzvedne aprakstīja konkrētu situāciju no lietošanas. **Rezultāts:** `8b5cfe2` (poga „Jauna saruna”, automātiska notīrīšana, HTML kopēšanas norādes).

**20. „Sākums” un rezultāta faila shēma** — 2026-12-20
> „Uzraksti četros teikumos intro par to, ko šī lietotne dara, un mazu plūsmas shēmu…” → „Precizē, ka iknedēļas skrāpēšanu veic VM, nevis šī lietotne…” → „…shēmu, kas lietotājam ļauj saprast, kā nonāk līdz veiksmīgam rezultāta failam un kādos gadījumos tas nenotiek.”

**Kāpēc būtiska:** Uzvedne noteica apjomu („četros teikumos”), un precizējumi laboja MI nepareizo priekšstatu par lietotnes lomu. **Rezultāts:** `49947c2`, `25aba0c`, `39b8dbd`, `b172b0f`.

### 3.4. Noslēgums

**21. Dokumentācija** — 2026-12-20
> „Šobrīd lietotnes izstrādi beidzam un izveidojam visu nepieciešamo dokumentāciju. Sāksim ar … TEHNISKAIS_APRAKSTS.md…: uzbūves shēma, SQLite datubāzes tabulas, … kā palaist lietotni, kā izvietot…”

**Rezultāts:** `94ec24b`, `55ecd9e` un šis žurnāls.

**22. MCP serveris Claude pārlūkā** — 2026-12-21
> „Tagad pastāsti, vai varam izveidot vienkāršu MCP serveri, kurā ir visu veiksmīgo rezultātu failu saturs, lai Claude pārlūkā lietotājs var piesaistīt rīku un iegūt analītiku par likmju izmaiņām?”
> „Noskaidro, vai Posit Connect Cloud atbalsta MCP serveri.”
> „MCP veidojam uz VM, veicam izmaiņas drošības uzstādījumos ar paskaidrojumu, ka tas ir nepieciešams MCP servera nodrošināšanai.”

**Kāpēc būtiska:** Uzvedņu virkne vispirms noskaidroja iespējas („vai varam”, „noskaidro”) un tikai tad deva uzdevumu. Posit Connect Cloud MCP serverus neatbalsta, tāpēc lietotāja apzināti izvēlējās VM un pieprasīja drošības izņēmumu (ports 443) dokumentēt ar pamatojumu. Atšķirībā no 8. uzvednes (2026-12-10) MCP te nav lietotnes analītikai, bet ārējam MI klientam, tāpēc tā laika lēmums paliek spēkā. **Rezultāts:** `fe9cfb5` (`mcp_server/server.py`, `vm/setup_mcp.sh`, 5 tikai lasīšanas rīki, Caddy + slepens žetons), pēc tam uzstādīšana Google VM soli pa solim ar ekrānšāviņiem un savienotājs „Banku likmes” claude.ai.

**23. Lietotāja ceļvedis lietotnē — tikai pēc paroles** — 2026-12-21
> „Lietotāja pamācību pievieno lietotnē lapā Sākums, tā atrodas zem pogas Atvērt lietotāja ceļvedi.”
> „Ceļvedi rādi tikai pēc paroles ievadīšanas.”

**Kāpēc būtiska:** Pirmajā versijā ceļvedis bija lapas HTML jau pirms paroles. MI pats norādīja, ka Posit Connect Cloud lapa ir publiska un tekstu var redzēt bez paroles, un piedāvāja to mainīt; lēmumu pieņēma lietotāja. Otrā uzvedne ir īsa, bet precīza: tā nosaka noteikumu, nevis risinājumu. **Rezultāts:** `1b7f8ba` — saturu serveris sūta tikai pēc pareizas paroles; pārbaudīts pārlūkā ar Playwright (bez paroles teksta lapā nav).

**24. Uzstādīšanas instrukcija ieviešanas videi** — 2026-12-21
> „Lietotnes izstrādi beidzam un tagad izmaiņas veicam tikai dokumentācijām. Izveido priekš repozitorija README.md ar palaišanas norādēm, kā pāriet no izstrādes vides uz reālo vidi. Aprakstam jābūt skaidram, lai lasot aprakstu soli pa solim var veikt lietotnes uzstādīšanu.”

**Kāpēc būtiska:** Uzvedne nosauc lasītāju („soli pa solim var veikt uzstādīšanu”) un robežu („izmaiņas tikai dokumentācijām”). Darbs notika plāna režīmā: MI vispirms izpētīja esošo dokumentāciju un uzdeva trīs jautājumus ar ieteicamo variantu — kurus ceļus aprakstīt (pāreja un uzstādīšana no nulles), cik sīki (soli pa solim konsolēs) un ko darīt ar dublēšanos (`README.md` — galvenais avots, `TEHNISKAIS_APRAKSTS.md` — kopsavilkums ar saitēm). **Rezultāts:** `9a148ef` (`README.md` ar 10 nodaļām: ceļš A — 9 soļi no Google VM uz Azure, ceļš B, MCP, vides mainīgie, problēmas); pēc tam ar uzvedni „atjauno arī prezentāciju ar README informāciju” — slaids „Uzstādīšana un pāreja” (`e8e9cee`).

---

## 4. MI lielākās kļūdas

Kļūdas sakārtotas pēc ietekmes.

### 4.1. Vēstures versija nonāca VM bez testa un apstiprinājuma
- **Kas notika:** poga „Atjaunot šo versiju” nosūtīja veco skripta versiju uz VM uzreiz. Tas bija pretrunā galvenajam drošības noteikumam: uz VM nonāk tikai notestēts un apstiprināts kods.
- **Kā pamanīja (2026-12-20 naktī):** „versiju vēsturē izvēlējos vecāku versiju atgriezt… pēc tam redaktora logam blakus nebija iespēja testēt skriptu un veikt visas nepieciešamās darbības, lai atjaunotā versija no vēstures nonāktu VM.”
- **Sekas:** netestēts kods varēja nonākt iknedēļas skrāpēšanā.
- **Labojums:** `09f99b8`. Atjaunošana tagad iet caur „Testēt lietotnē” un „Apstiprināt un nosūtīt uz VM”.
- **Mācība:** katru jaunu ceļu uz VM jāpārbauda pret `AGENTS.md` drošības noteikumiem. Lietotājas uzvedne par vienādu plūsmu (3.2, 14. uzvedne) palīdzēja kļūdu atklāt.

### 4.2. MI čats salūza, jo system prompt tika mainīts sarunas vidū
- **Kas notika:** lai MI zinātu, kurš skripts atvērts, MI ierakstīja skripta nosaukumu pamatnorādījumos un tos mainīja sarunas laikā. Claude „domāšanas” bloki ir piesaistīti norādījumiem, tāpēc API nākamo pieprasījumu atteica („Invalid signature in thinking block”).
- **Kā pamanīja (2026-12-09):** „Paskaidro, kāpēc lietotne izmet šādu kļūdu, kad tā ir veikusi skripta labošanu ar MI.”
- **MI atzina:** „Kļūdu izraisīja mana iepriekšējā izmaiņa (commit `ed93f57`)”.
- **Labojums:** `49e6d1d`. Norādījumi nemainās, un informācija par skriptu tiek pievienota katrai ziņai. Šis noteikums ierakstīts `AGENTS.md`.
- **Mācība:** pirms lietot API iespēju, jāpārbauda tās ierobežojumi. Izmaiņa netika pārbaudīta ar īsto Claude.

### 4.3. MI rīki avarēja Shiny fona uzdevumā
- **Kas notika:** rīki `write_script` un `test_script` mēģināja nolasīt lietotāja vārdu no ievades lauka Shiny „Extended Task” iekšā, kur tas nav atļauts (`RuntimeError`). Labojums redaktorā nenonāca, un MI rakstīja, ka „nav atvērts neviens skripts”.
- **Kā pamanīja (2026-12-09):** „Paskaidro, kāpēc MI raksta šādi, bet skripta logs ir atvērts…”
- **MI atzina:** „Tā bija mana kļūda: parastajiem rīkiem šī aizsardzība bija, bet rīkiem, kas gaida rezultātu, tās nebija.”
- **Labojums:** `620402a`.
- **Mācība:** vienai rīku grupai pievienota aizsardzība jāpārbauda visām pārējām.

### 4.4. Smilšu pulksteņa labojums sabojāja pogu „Skripts”
- **Kas notika:** pievienojot smilšu pulksteni, JavaScript failā `editor.js` radās kļūda, un neielādējās faila tālākā daļa. Tāpēc poga „Skripts” vairs neatvēra skriptu un MI.
- **Kā pamanīja (2026-12-10):** „Konstatēju, ka, spiežot pogu Skripts, neatveras skripta logs un MI, skaties attēlā.”
- **MI atzina:** „Šo kļūdu izraisīja mans iepriekšējais labojums ar smilšu pulksteni.”
- **Labojums:** tajā pašā dienā, pirms commit `75abffa`.
- **Mācība:** ja maina kopīgu JavaScript failu, jāpārbauda pārlūka konsole un galvenās pogas, ne tikai Python testi.

### 4.5. Pēc pārkārtošanas klusi pārstāja strādāt dzēšana
- **Kas notika:** pēc sadaļas „Veikt izmaiņas” pārkārtošanas (`97b350e`) poga „Dzēst” tabulas rindā izmantoja lauku no loga, kas nebija atvērts. Shiny darbību klusi pārtrauca: nebija ne dzēšanas, ne kļūdas paziņojuma.
- **Kā pamanīja (2026-12-19):** „Nospiežot pogu Dzēst, nenotiek rindas dzēšana, un nerāda smilšu pulksteni.”
- **Labojums:** `672b199`.
- **Mācība:** pēc lielas pārkārtošanas jāpārbauda katra rindas poga. Testi šo kļūdu neatklāja.

### 4.6. Dzēstā rinda atgriezās, bet lietotne ziņoja par veiksmi
- **Kas notika:** pēc dzēšanas `bigbank` rinda tika nosūtīta uz VM atpakaļ, un commit saturēja tikai jaunu tukšu kolonnu. Lietotne ziņoja „izdevās”.
- **Kā pamanīja (2026-12-07):** „Kad izdzēšu rindu, tā nepazūd, ja arī izmaiņas nosūtu uz VM.”
- **MI atzina, ka cēloni neatrada:** „…I could not find exactly what step brought `bigbank` back… The app still reported success… That was misleading.” Atbilde bija angliski, lai gan projekta valoda ir latviešu.
- **Labojums:** `7adaf1e` (redzama izvēlētā rinda, skaidrāki paziņojumi). Pilnībā problēma izzuda, kad tika ieviesta SQLite (`6da60e3`) un rindu pogas (`21a3bba`).
- **Mācība:** paziņojums par veiksmi jārāda tikai tad, ja mainījies tieši tas, ko lietotājs gribēja mainīt.

### 4.7. Jaunajai rindai pazuda izvēlētā rezultātu tabula
- **Kas notika:** jaunu skriptu izveidoja MI rīks `new_script`, kuram nebija lauka rezultātu tabulām. Lietotājas izvēlētā lapa nonāca tukšumā, un rinda parādījās cilnē „Netiek iekļautas”.
- **Kā pamanīja (2026-12-08):** „…paskaidro, kāpēc šis pievienotais skripts nenonāk Excel lapā, kuru izvēlējos, bet nonāk pie Netiek iekļautas?”
- **Labojums:** `05faafd` un turpmākie (cilne „Skripti neietekmē rezultātu tabulas”, lapas no loga).
- **Mācība:** MI rīka un saskarnes formas laukiem jāsakrīt.

### 4.8. Skrāpēšanas kļūda produktam, kas nav Excel failā, apturēja Excel izveidi
- **Kas notika:** VM neveidoja Excel failu, jo kļūda bija produktam, kas nebija nevienā rezultātu tabulā.
- **Kā pamanīja (2026-12-09):** „Palaidu visu VM skriptu palaišanu un neizveido Excel failu, jo Luminor skripts, kas ir lapā „Skripti neietekmē Excel”, ir ar statusu kļūda.”
- **Labojums:** `8d72160`. Excel izveidi aptur tikai rezultātu tabulu produkti, un „Palaist visas bankas” palaiž tikai tos.
- **Mācība:** ieviešot jaunu jēdzienu („nav nevienā tabulā”), jāpārbauda, kā tas ietekmē esošos noteikumus.

### 4.9. Labojumi bez pārbaudes reālos apstākļos
Vairākas kļūdas atklāja lietotāja, nevis testi:
- **Vārda lauks:** pirmajā reizē MI noņēma tikai paraugtekstu „piem., [vārds]” un rakstīja „to atsevišķi nepārbaudīju”. Pārlūka saglabātais vārds joprojām tika ievietots laukā, tāpēc nākamajā dienā bija vajadzīga tā pati uzvedne (`0fbf521` → `75abffa`).
- **Secības maiņa:** `KeyError: 'banka'` un pelēks ekrāns. MI: „Testi izgāja, taču tie šo kļūdu neatklāja” (`7a6777f`).
- **Posit Connect:** rezerves kopija neizdevās Linux vidē („File name too long” base64 atslēgai), bet Windows vidē kļūdas nebija (`4004402`).
- **Žurnāls:** skrāpēšanas logā Signet bankai rādīja citu banku rindas (`0815044`).
- **Paveids:** pēc maiņas tabulā divreiz pēc kārtas rādīja nepareizu vērtību, jo MI nepareizi saprata, kuru lauku lietotāja mainīja (`f43ed34` → `33a149a`).

**Mācība:** MI bieži atzīmēja „ar īstu VM neizmēģināju”. Tas bija godīgi, bet gala pārbaude palika lietotājai. Svarīgām izmaiņām vajag testu ar reāliem datiem vai testu, kas atdarina tieši lietotāja ceļu.

### 4.10. VM mapes pārdēvēšana bez pārbaudes
- **Kas notika:** pēc lūguma glabāt failus mapē „[vārds]” MI nomainīja ceļu kodā uz `/opt/[vārds]` (`cd09c3d`). VM jau bija uzstādīts ar `/opt/likmes`, tāpēc izmaiņa nedarbojās un bija jāatceļ (`b52d807`).
- **Kā pamanīja (2026-12-04):** „Ja tomēr nav nomainījies mapes nosaukums… atcel iepriekšējās izmaiņas.”
- **Mācība:** pirms mainīt ceļus, jāpārbauda faktiskais VM stāvoklis un jāizskaidro sekas.

### 4.11. Kļūdas dokumentācijas veidošanā (šī saruna)
- **Nepareizs apgalvojums:** MI ieteica skatīt Mermaid diagrammas VS Code iebūvētajā priekšskatījumā, kas tās nezīmē. Pēc tam diagramma bija tik plata un juceklīga, ka skatītājā izskatījās tukša („Shēma attēlojas tukša”). Izlabots, atveidojot to pašu diagrammu ar Mermaid bibliotēku un pārzīmējot shēmu (`27e530c`).
- **Neprecīzs apraksts pamācībā:** pirmajā versijā bija rakstīts, ka produktu var „saglabāt kā jaunu” ar „Apskatīt/labot produktu”, bet šī iespēja bija izņemta 2026-12-18. MI to atklāja pats, pārbaudot kodu, pirms nodeva darbu.
- **Mācība:** apgalvojumi par rīkiem un saskarni jāpārbauda pirms nodošanas, nevis pēc.

### 4.12. MCP servera uzstādīšanas instrukcijās (2026-12-21)
- **Piemēra adrese komandās:** MI komandās lika izdomātu IP adresi (piem., `34-1-2-3.sslip.io`), kas lietotājai bija jāaizstāj ar savu. Rezultātā `setup_mcp.sh` vienreiz tika palaists ar nepareizu nosaukumu („Veicu nepareizu … jo komandā nenorādīju korektu IP”), un vēlāk bija jājautā „man ir jāievada cita IP?”. Labojums: komanda, kas nosaukumu nolasa no `/etc/likmes-mcp.env` pati, un skripta atkārtota palaišana (žetons paliek).
- **Slepenā adrese ekrānšāviņā:** MI brīdināja nerādīt adresi termināļa izvadē, bet nepabrīdināja, ka claude.ai logā „Add custom connector” tā redzama pilnībā. Ekrānšāviņš nonāca sarunā, tāpēc žetons tika nomainīts (`setup_mcp.sh --new-token`) pirms savienotāja pievienošanas.
- **Mācība:** instrukcijās dot komandas, kurās nekas nav jāaizstāj ar roku; brīdināt par slepeniem datiem katrā solī, kurā tie parādās uz ekrāna, nevis tikai pirmajā.

### 4.13. Ceļvedis, README un prezentācija (2026-12-21 vakarā)
- **Ceļvedis publiskajā lapā:** pirmajā versijā pamācības teksts bija lapas HTML pirms paroles. MI to pateica pats, nododot darbu; labots pēc lietotājas lēmuma (sk. 23. uzvedni).
- **Neskaidra uzvedne „t”:** MI neminēja (piem., „turpini” vai „taisi commit”), bet pajautāja, ko tā nozīmē, kā prasa `AGENTS.md`. Atbilde — „jā, izveido commit”.
- **Slaids neietilpa:** jaunā slaida kartīte sākumā iesniedzās kājenē. To atklāja MI pats, pārbaudot slaidus ekrānšāviņos pirms nodošanas; teksts saīsināts.
- **Nepārbaudāmas instrukcijas:** `README.md` daļas (GitLab CI ar `rsconnect`, Azure portāla lauku nosaukumi) nevarēja izmēģināt, jo ieviešanas vides vēl nav. MI to pateica atklāti un README iekļāva rezerves variantu (`--entrypoint app.app:app`).
- **Mācība:** pārbaude pirms nodošanas (pārlūks, ekrānšāviņi, saišu pārbaude) noķer kļūdas, ko lietotāja citādi atrastu pati; ko nevar pārbaudīt — jāpasaka skaidri.

---

## 5. Secinājumi un ieteikumi uzvednēm

### Kas strādāja labi
1. **Pastāvīga specifikācija (`AGENTS.md`).** Katra prasība tika ierakstīta failā, ko MI lasa katras sarunas sākumā. Tāpēc terminoloģija un drošības noteikumi nepazuda starp sarunām.
2. **„Vispirms jautājumi un plāns”.** Pirmā uzvedne un `AGENTS.md` noteikums „Ja nesaproti vai šaubies, nemini, bet prasi man!” samazināja nepareizu minējumu skaitu.
3. **„Vispirms diskutējam, izmaiņas neveic”.** Drošības, MCP un saskarnes jautājumos lēmums tika pieņemts pirms koda.
4. **Ekrānšāviņi un precīzi teksti.** Uzvednes ar attēlu un precīzu pogas vai paziņojuma tekstu („maini uz Izmaiņas vēl nav nogādātas VM, lai…”) tika izpildītas ar mazāk atkārtojumiem.
5. **„Paskaidro, kāpēc…” pirms labojuma.** Tā tika atklāti īstie cēloņi (4.2, 4.3), nevis tikai simptomi.
6. **Lietotāja scenārijs.** Uzvednes, kas apraksta darbību secību („izveidoju…, nosūtīju…, palaidu…, laboju…, rezultātā…”), ļāva kļūdu atkārtot un atrast.
7. **Kopsavilkums jaunai sarunai.** Garā projektā tas aizvieto atkārtotu konteksta skaidrošanu.
8. **Plāna režīms lielam dokumentam.** `README.md` tapa pēc plāna un trim jautājumiem ar ieteicamo variantu, tāpēc tas bija jāapstiprina tikai vienreiz, bez pārrakstīšanas.

### Ko varēja darīt labāk
1. **~100 uzvednes bija tikai „commit” / „push”.** To var aizstāt ar pastāvīgu norādi `AGENTS.md`, piem., „pēc katras pārbaudītas izmaiņas izveido commit; push — tikai pēc lūguma”.
2. **Ļoti īsas uzvednes bez konteksta** („Man neizdodas”, „Too many arguments”) prasīja papildu jautājumus. Labāk pievienot kļūdas tekstu vai ekrānšāviņu un pateikt, kas tika darīts.
3. **Vairāki uzdevumi vienā uzvednē** (piem., 2026-12-19 vēlā vakarā: animācija jaunā logā + pogu pārvietošana + Excel noteikums + …) palielina iespēju, ka kaut kas tiek izlaists. Labāk dot vienu uzdevumu reizē.
4. **Prasīt pārbaudi reālos apstākļos.** Pēc izmaiņām, kas skar VM vai Posit, var uzreiz uzvednē prasīt: „pārbaudi ar īsto VM, ja vari; ja nē, pasaki, kas man jāpārbauda”.

### Ieteikumi nākamajiem projektiem
- Sāc ar instrukciju failu (loma, mērķis, ierobežojumi, termini, izvades formāts) un uzturi to kopā ar kodu.
- Ja vajag lēmumu, raksti: „Vispirms diskutējam, izmaiņas neveic”.
- Kļūdai pievieno: ko darīji → ko gaidīji → ko redzēji (teksts vai attēls).
- Saskarnes izmaiņām norādi precīzus nosaukumus un tekstus.
- Lūdz MI pateikt, kas nav pārbaudīts, un pārbaudi to pati.
- Servera uzstādīšanā dari pa vienam solim un pēc katra parādi rezultātu (ekrānšāviņu), bet aizsedz paroles, žetonus un slepenas adreses.
