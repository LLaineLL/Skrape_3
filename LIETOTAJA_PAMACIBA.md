# Lietotāja pamācība — banku likmju skrāpētājs

**Versija:** 2026-12-21

Šī pamācība ir domāta lietotnes lietotājiem. Programmēt nav jāprot. Katrā nodaļā ir viens uzdevums, kas aprakstīts soli pa solim. Nodaļā [10. Ko darīt, ja…](#10-ko-darīt-ja) ir apkopots, kā rīkoties, ja kaut kas neizdodas. Šo pamācību var atvērt arī pašā lietotnē: sadaļā **„Sākums”** spied **„Atvērt lietotāja ceļvedi”**. Lietotnes uzstādīšana un pāreja uz citu serveri ir aprakstīta failā `README.md`, pārējās tehniskās lietas (uzbūve, serveri, iestatījumi) — failā `TEHNISKAIS_APRAKSTS.md`.

Pogu, cilņu un ziņojumu nosaukumi šeit ir rakstīti tieši tāpat kā lietotnē, piemēram, **„Palaist visas bankas”**.

## Saturs

1. [Kā sistēma darbojas](#1-kā-sistēma-darbojas)
2. [Darba sākšana un beigšana](#2-darba-sākšana-un-beigšana)
3. [Skrāpēšanas rezultāti](#3-skrāpēšanas-rezultāti)
4. [Analītika](#4-analītika)
5. [Skripta labošana](#5-skripta-labošana)
6. [Jauna banka vai produkts](#6-jauna-banka-vai-produkts)
7. [Likmes manuāli („Traucē robots”)](#7-likmes-manuāli-traucē-robots)
8. [Banku produkti un rezultātu tabulas](#8-banku-produkti-un-rezultātu-tabulas)
9. [Iestatījumi (retāk vajadzīgi)](#9-iestatījumi-retāk-vajadzīgi)
10. [Ko darīt, ja…](#10-ko-darīt-ja)

---

## 1. Kā sistēma darbojas

**Kas notiek automātiski.** Reizi nedēļā (pirmdienās 06:00) virtuālā mašīna (VM) palaiž katras bankas skriptu. Skripts nolasa likmes no bankas mājaslapas. Pēc tam VM saglabā likmes vēsturē, izveido Excel failu `likmes_GGGG-MM-DD.xlsx` un nosūta tev e-pastu: kas izdevās un kas neizdevās. Lai tas notiktu, lietotne nav jāatver.

**Kad vajag lietotni:**
- lai apskatītu rezultātus, lejupielādētu Excel failu vai analizētu likmju izmaiņas;
- kad kāds skripts vairs nedarbojas (banka mainījusi savu lapu), un tas jāizlabo, arī ar MI asistenta palīdzību;
- kad jāpievieno jauna banka vai produkts vai jāmaina rezultātu tabulas;
- kad bankas lapā traucē robotu pārbaude, un likmes jāievada manuāli.

**Svarīgi:** Excel fails tiek izveidots **tikai tad, ja izdevās visi produkti**, kuru likmes nonāk rezultātu tabulās. Ja kaut vienam ir kļūda, jaunā faila nebūs, bet lietotnē paliek pieejams pēdējais veiksmīgais fails.

### Pamatjēdzieni

| Vārds | Nozīme |
|---|---|
| **Produkts** | Viena banku saraksta rinda: banka + saite + segments + produkta veids + skripts. Piemēram, „Citadele, krājkonts, Mājsaimniecība”. |
| **Produkta veids** | `noguldījums` (termiņnoguldījums) vai `krājkonts`. |
| **Segments** | `Mājsaimniecība` vai `Uzņēmums`. |
| **Skripts** | Python fails, kas nolasa likmes no bankas lapas, piem., `citadele_krajkonts.py`. Vienu skriptu var izmantot vairāki produkti. |
| **Paveids** | Kuru tieši produktu skripts nolasa (piem., „Krājkonts”, „Termiņnoguldījums”). Katram produktam tiek nolasīts tikai viens paveids. |
| **Rezultātu tabula** | Excel faila lapa (piem., „Latvija majsaimn. term”). Pēdējā lapa „Info” aizpildās automātiski. |
| **VM** | Virtuālā mašīna — serveris, kas veic skrāpēšanu un glabā skriptus, vēsturi un Excel failus. |
| **Skrāpēšanas notikums** | Viena skrāpēšana (visas bankas vai viens skripts). |

### Statusi

| Statuss | Krāsa | Nozīme |
|---|---|---|
| **izdevās** | zaļa | Skripts nolasīja likmes. |
| **kļūda** | sarkana | Skripts likmes nenolasīja. Kļūdas teksts paskaidro, kāpēc. |
| **Traucē robots** | dzeltena | Likmes ievadītas manuāli, jo bankas lapā ir robotu pārbaude (sk. 7. nodaļu). |
| **nav palaists** | — | Produkts ir jauns vai mainīts, un skrāpēšana vēl nav notikusi. |

---

## 2. Darba sākšana un beigšana

### 2.1. Pieteikšanās

1. Atver lietotnes saiti pārlūkā.
2. Atveras logs **„Ievadi savu vārdu”**. Kamēr redzams „Savienojas ar lietotni…”, pagaidi, līdz lauki kļūst aktīvi.
3. Laukā **„Tavs vārds”** ieraksti savu vārdu. Pārlūks piedāvā iepriekš ievadīto vārdu izvēlnē zem lauka. Vārds tiks saglabāts pie katras tavas izmaiņas, tāpēc otrs lietotājs redzēs, kas to izdarīja.
4. Laukā **„Parole”** ievadi lietotnes paroli un spied **„Turpināt”**.
5. Kamēr ielādējas dati no VM, redzams smilšu pulkstenis. Pēc tam atveras sadaļa **„Sākums”** ar īsu aprakstu, pogu **„Atvērt lietotāja ceļvedi”** un shēmām.

> Pēc **3 nepareizām parolēm pēc kārtas** paroli **stundu** nevar ievadīt neviens. Logā redzams laiks: „Paroli varēs ievadīt pēc HH:MM”.

### 2.2. Izvēlne

Izvēlne atrodas lapas kreisajā pusē:

- **Sākums** — ko lietotne dara un kā rodas rezultāta fails. Ar pogu **„Atvērt lietotāja ceļvedi”** atveras šī pamācība (redzama tikai pēc paroles ievadīšanas). Ar satura rādītāja saitēm var pāriet uz vajadzīgo nodaļu; logu aizver ar **„Aizvērt”** vai **×**.
- **Darbības:**
  - **Veikt izmaiņas** — cilnes **„Skripti”**, **„Banku produkti”**, **„Rezultātu tabulas”**;
  - **Skriptu iedarbināšana virtuālajā mašīnā (VM)** — statuss, kopsavilkums, palaišana;
  - **Mainīt iestatījumus**.
- **Skrāpēšanas rezultātu analīze:** **„Analītika”**, **„Faili”**.
- **Beigt darbu**.

Augšējās joslas labajā pusē redzams „Lietotni tagad lieto: <vārds>”. Ar saiti **„Mainīt”** var nomainīt vārdu.

### 2.3. Darba beigšana

1. Spied **„Beigt darbu”** (izvēlnes apakšā).
2. Logā „Vai tiešām vēlies iziet no programmas?” spied **„Iziet”**. Ja tobrīd kaut ko labo, logā tiek brīdināts, ka nesaglabātās izmaiņas tiks atmestas.
3. Redzams „Darbs beigts”. Lai atsāktu, spied **„Atvērt programmu no jauna”**.

Vienmēr beidz darbu ar šo pogu. Tad tiek noņemtas tavas bloķēšanas atzīmes, un otrs lietotājs var uzreiz labot tos pašus skriptus (sk. 8.5). Ja aizver pārlūka cilni vai spied pārlūka pogu „Atpakaļ”, lietotne vispirms pajautā, vai tiešām iziet.

---

## 3. Skrāpēšanas rezultāti

### 3.1. Pārbaudīt pēdējās skrāpēšanas rezultātu

Parasti to dara pēc iknedēļas e-pasta saņemšanas.

1. Izvēlnē atver **„Skriptu iedarbināšana virtuālajā mašīnā (VM)”**.
2. Kartītē **„Pēdējā skrāpēšanas notikuma kopsavilkums”** apskati temats, rindu par Excel failu (zaļa — fails izveidots, sarkana — netika izveidots) un e-pasta statusu. Sīkāka informācija (katrs produkts, brīdinājumi) ir zem **„Detalizēts kopsavilkums”**.
3. Tabulā **„Skrāpēšanas skriptu pēdējais statuss”** ir katra produkta statuss, likmju skaits un laiks. Tabulu var filtrēt tāpat kā Excel: kolonnas virsrakstā spied **▾**, atzīmē vērtības un spied **„Labi”**.
4. Ja kādam produktam ir **kļūda**, izlabo skriptu (sk. 5. nodaļu) vai ievadi likmes manuāli (sk. 7. nodaļu). Pēc tam palaid visas bankas vēlreiz (sk. 3.3).

### 3.2. Lejupielādēt Excel vai CSV failu

**Pēdējais veiksmīgais Excel fails:** cilnē **„Skriptu iedarbināšana virtuālajā mašīnā (VM)”** spied **„Lejupielādēt pēdējo veiksmīgo Excel failu”**.

**Jebkurš Excel fails vai vēstures CSV:**
1. Izvēlnē atver **„Faili”**.
2. Kartītē **„Excel fails”** izvēlies failu (pirmais sarakstā ir jaunākais) un spied **„Lejupielādēt Excel”**.
3. Kartītē **„Vēstures CSV”** izvēlies skrāpēšanas notikumu un **„Likmes”** vai **„Statuss”**, tad spied **„Lejupielādēt CSV”**. Vēstures CSV ir arī tad, ja Excel tajā reizē netika izveidots.

### 3.3. Palaist visu banku skrāpēšanu no jauna

To dara, kad pēc kļūdas skripti ir izlaboti vai likmes ievadītas, un nevēlies gaidīt nākamo nedēļu.

1. Ja kādam produktam ir statuss **„Traucē robots”**, vispirms ievadi tā likmes no jauna (sk. 7.4).
2. Atver **„Skriptu iedarbināšana virtuālajā mašīnā (VM)”** un spied **„Palaist visas bankas”**.
3. Atveras logs ar skrāpēšanas gaitu (grābekļa animācija un pēdējās žurnāla rindas). Logu var aizvērt: skrāpēšana turpinās, un ar pogu **„Rādīt skrāpēšanas gaitu”** to var atvērt atkal.
4. Beigās logā redzams rezultāts: vai Excel fails ir izveidots. Kopsavilkums un statusu tabula tiek atjaunoti.

Tiek palaisti tikai tie produkti, kas ir kādā rezultātu tabulā. Produktus no cilnes „Skripti neietekmē rezultātu tabulas” var palaist tikai pa vienam (sk. 3.4).

### 3.4. Palaist viena produkta vai skripta skrāpēšanu

- **Vienu produktu:** atver **„Veikt izmaiņas”** → **„Banku produkti”**. Produkta rindā spied **„Apskatīt/labot produktu”** un logā spied **„Skrāpēt skriptu VM”**.
- **Visus produktus, kas izmanto vienu skriptu:** atver skriptu (**„Apskatīt/labot skriptu”**) un spied **„Palaist VM”**. Šī poga parādās arī pēc skripta nosūtīšanas uz VM.

Gaita redzama atsevišķā logā. Beigās logā ir katra produkta statuss un kļūdas teksts. Excel fails šādā skrāpēšanā netiek veidots.

---

## 4. Analītika

Analītikā izmanto **tikai izveidotos Excel failus**.

### 4.1. Rezultātu tabulas un izmaiņas

1. Izvēlnē atver **„Analītika”**.
2. Laukā **„Excel fails”** izvēlies failu, laukā **„Salīdzināt ar”** — ar kuru failu salīdzināt. Pēc noklusējuma tas ir iepriekšējais. Var izvēlēties arī citu failu vai „nesalīdzināt”.
3. Ar cilnēm izvēlies rezultātu tabulu. **Gaiši sarkana** šūna nozīmē, ka likme ir mainījusies vai jauna. Iepriekšējā vērtība redzama, ja virzi peli pāri šūnai. Zem tabulas ir izmaiņu saraksts.

### 4.2. Anomālijas un MI analītika

- **Anomālijas.** Kad sesijā pirmo reizi atver „Analītika”, MI čats pasaka, vai pēdējā Excel failā ir neparastas izmaiņas pret iepriekšējo. Anomālijas ir: likme mainījusies par ≥ 0,5 procentpunktiem, likme pazudusi, likme ārpus 0–10 %, vai garākam termiņam likme par > 1 p.p. zemāka nekā īsākam. Jaunas un pazudušas bankas vai produkti ir atsevišķā sarakstā „Produktu izmaiņas”.
- **„Izveidot analītiku ar MI”** — MI izveido grafikus un tabulas pēc analītikas noteikumiem. Iepriekšējās kartītes tiek notīrītas.
- **Čatā** var jautāt papildus, piemēram, „Parādi 12 mēnešu likmju vēsturi Latvijas mājsaimniecībām”.
- **„Notīrīt visu”** izdzēš visas MI kartītes. Vienu kartīti var aizvērt ar tās pogu.

### 4.3. Likmju analīze Claude pārlūkā (MCP savienotājs)

Likmju izmaiņas var analizēt arī **Claude pārlūkā** (claude.ai), neatverot lietotni. Claude pieslēdzas VM ar savienotāju **„Banku likmes”**, un tas var tikai lasīt **veiksmīgos Excel failus**: rezultātu tabulas, likmju vēsturi, divu failu salīdzinājumu un anomālijas (pēc tiem pašiem noteikumiem kā 4.2). Skriptus, banku produktus vai iestatījumus caur savienotāju mainīt nevar.

**Savienotāja pievienošana (vienreiz):**

1. Uzturētājs tev iedod **savienotāja adresi** (`https://…/mcp`). **Adrese ir slepena kā parole**: nesūti to citiem, neliec to ekrānšāviņos un neieraksti dokumentos.
2. Claude pārlūkā atver **Settings → Plugins → „Find and add more plugins” → „Add custom connector”**.
3. Laukā **Server URL** ielīmē adresi. Nosaukumu („Banku likmes”) un pieteikšanās veidu („No sign-in”) Claude aizpilda pats. Spied **„Add”**.

**Lietošana:**

1. Atver jaunu sarunu un pārliecinies, ka savienotājs ir ieslēgts (poga **„+”** zem ievades lauka → „Banku likmes”).
2. Jautā, piemēram:
   - „Kādi likmju faili ir pieejami?”
   - „Salīdzini pēdējo failu ar iepriekšējo un pasaki, vai ir anomālijas.”
   - „Kā mainījušās 12 mēnešu noguldījumu likmes pēdējos 2 mēnešos?”
   - „Kurai bankai ir augstākā krājkonta likme?”
3. Ja Claude prasa atļauju izmantot rīku, spied **„Allow”**.

Dati ir tikai no izveidotajiem Excel failiem. Ja skrāpēšana nav izdevusies visām bankām, jaunākais fails ir iepriekšējais veiksmīgais (tāpat kā lietotnē).

---

## 5. Skripta labošana

Skripts jālabo, kad produktam ir statuss **kļūda**. Parasti tas notiek tāpēc, ka banka ir mainījusi lapas uzbūvi.

Ceļš uz VM vienmēr ir divos soļos, gan labojot ar MI, gan ar roku:
- **1. solis** — pārbaudi izmaiņas un spied **„Testēt lietotnē”**;
- **2. solis** — parādās tikai pēc veiksmīga testa: ievadi izmaiņu aprakstu un spied **„Apstiprināt un nosūtīt uz VM”**.

Kamēr nav nospiests „Apstiprināt un nosūtīt uz VM”, VM nekas nemainās.

### 5.1. Atrast skriptu, kas nedarbojas

1. Atver **„Veikt izmaiņas”** → cilne **„Skripti”**.
2. Virs tabulas sadaļā **„Rādīt:”** spied **„Kļūda (N)”**. Tabulā paliek tikai sarkanās rindas.
3. Kļūdas tekstu redzi arī cilnē **„Skriptu iedarbināšana virtuālajā mašīnā (VM)”** un skripta logā (5.2, 3. solis).
4. Lai pārbaudītu, vai skripts strādā tagad, skripta logā (pirms „Labot”) zem koda izvēlies **„Testa produkts”** un spied **„Testēt lietotnē”**. Tiek palaista VM esošā versija; nekas netiek saglabāts ne VM, ne vēsturē. Ja produkts ir „Traucē robots”, bet tests izdodas — spied „Labot”, „Testēt lietotnē” un „Apstiprināt un nosūtīt uz VM”: manuālās likmes tiks izņemtas.

### 5.2. Labot ar MI

1. Skripta rindā spied **„Apskatīt/labot skriptu”**. Atveras logs: pa kreisi ir skripts, pa labi MI asistents. Skripta daļā redzams, kurus produktus skripts ietekmē, un katra produkta pēdējā kļūda.
2. Spied **„Labot ar MI”**. Čats saņem banku, kļūdas tekstu un skriptu un sāk darbu: atver bankas lapu, izlabo skriptu un to notestē.
3. Pagaidi, līdz MI pabeidz. Kreisajā pusē tagad ir divi redaktori: **pa kreisi VM versija**, **pa labi jaunā versija**. Izņemtās rindas ir iekrāsotas sarkanas, pievienotās zaļas. Zem redaktoriem redzams MI testa rezultāts.
4. Ja vajag, jauno versiju var labot ar roku labajā redaktorā vai lūgt MI čatā kaut ko mainīt.
5. Laukā **„Testa produkts”** izvēlies, ar kuru produktu testēt, un spied **„Testēt lietotnē”**. Tests ilgst līdz 2 minūtēm. Rezultātā redzamas noskrāpētās likmes.
6. Pārbaudi likmes: vai tās sakrīt ar bankas lapā redzamajām, vai ir pareizi termiņi un paveids.
7. **2. solis:** redzams paziņojums „Izmaiņas vēl nav nogādātas VM, lai tās būtu spēkā nākamajā skrāpēšanas reizē.” Ieraksti **„Izmaiņu apraksts”** (piem., „Citadele mainīja tabulas uzbūvi”) un spied **„Apstiprināt un nosūtīt uz VM”**.
8. Atveras logs **„Skripts nosūtīts uz VM”**. Spied **„Palaist VM”**, lai uzreiz pārbaudītu skriptu VM, vai **„Vēlāk”**.
9. Ja tas bija vienīgais nestrādājošais produkts, palaid visas bankas (sk. 3.3), lai tiktu izveidots Excel fails.

**Ja MI nevar atvērt bankas lapu** (piem., to aizsargā pret robotiem), MI lūgs nokopēt likmju tabulas HTML:
1. bankas lapā ar peles labo pogu uzklikšķini uz likmes → **„Pārbaudīt”** (Inspect);
2. atvērtajā rīkā atrodi elementu `<table>` (vai bloku, kurā ir visa tabula);
3. ar labo pogu uz tā izvēlies **„Copy” → „Copy outerHTML”**;
4. čatā ielīmē ar **Ctrl+V** un nosūti.

Ja arī skripts lapu atvērt nevar, MI ieteiks ievadīt likmes manuāli (sk. 7. nodaļu).

**Čata poga „Jauna saruna”** notīra sarunu. Viena saruna ir par vienu skriptu: ja sāc darbu ar citu skriptu, iepriekšējā saruna tiek notīrīta automātiski.

### 5.3. Labot ar roku

1. Skripta rindā spied **„Apskatīt/labot skriptu”**, tad **„Labot”**.
2. Labajā redaktorā izdari izmaiņas. Kreisajā redaktorā ir VM versija salīdzināšanai.
3. Tālāk dari tāpat kā labojot ar MI, no 5.2 5. soļa: **„Testēt lietotnē”** → apraksts → **„Apstiprināt un nosūtīt uz VM”**.

Ja pēc testa maini kodu, 2. solis pazūd, un tests jāatkārto. Ja vēlies atmest izmaiņas, spied **„Atcelt izmaiņas”**. Ja labot nemaz nevajag, aizver skriptu ar **„Aizvērt skriptu”** vai **„×”**.

### 5.4. Skripta vēsture un iepriekšējās versijas atjaunošana

1. Atver skriptu (**„Apskatīt/labot skriptu”**) un cilni **„Skripta vēsture”**.
2. Sarakstā ir visas izmaiņas: kas, kad un kāpēc tās izdarīja.
3. Izvēlies vienu vai divas versijas un spied **„Salīdzināt”**.
4. Lai atgrieztos pie vecākas versijas, izvēlies tieši vienu versiju, spied **„Atjaunot šo versiju”** un apstiprini ar **„Atjaunot”**. Versija atveras labošanai: pa kreisi ir pašreizējā, pa labi atjaunojamā versija.
5. Tālāk dari kā labojumam: **„Testēt lietotnē”** → **„Apstiprināt un nosūtīt uz VM”**.

### 5.5. Dzēst skriptu

1. Atver skriptu un spied **„Dzēst skriptu”**.
2. Apstiprinājuma logā redzami visi produkti, kas izmanto šo skriptu. **Tie tiks dzēsti kopā ar skriptu.** Ieraksti iemeslu un spied **„Dzēst”**.

Skripts paliek vēsturē, tāpēc vajadzības gadījumā to var atjaunot no rezerves kopijas. Nevar dzēst skriptu, ko izmanto cits skripts (piem., `swedbank_common.py`), un kopīgos moduļus.

---

## 6. Jauna banka vai produkts

### 6.1. Pievienot jaunu skriptu un produktu

1. Atver **„Veikt izmaiņas”** → **„Skripti”** un virs tabulas spied **„+ Pievienot skriptu”**.
2. Aizpildi logu **„Pievienot skriptu”**:
   - **Bankas īsais nosaukums** — piem., `luminor`. No tā veido skripta faila nosaukumu `<banka>_<produkts>.py`;
   - **Produkta veids** — noguldījums vai krājkonts;
   - **Segments** — Mājsaimniecība vai Uzņēmums;
   - **regcode** — Latvijas bankai tās reģistrācijas numurs (pēc tā tiek iegūts bankas nosaukums no Uzņēmumu reģistra), ārzemju bankai — valsts kods, piem., `LT`;
   - **Saite uz likmju lapu**;
   - **Paveids (PAVEIDS)** — kuru produktu nolasīt, piem., „Termiņnoguldījums”;
   - **Rezultātu tabulas** — kurās Excel lapās likmes nonāks (var izvēlēties vairākas; „Info” aizpildās automātiski). Ja neizvēlas nevienu, likmes paliek tikai vēsturē.
3. Ja segments neatbilst izvēlētajai rezultātu tabulai (piem., Uzņēmums tabulā „…majsaimn…”), redzams dzeltens brīdinājums. Pārbaudi izvēli. Saglabāt var arī ar brīdinājumu.
4. Izvēlies vienu no pogām:
   - **„Izveidot ar MI”** (ieteicams) — MI uzraksta un notestē skriptu. Tālāk dari kā 5.2, sākot no 3. soļa;
   - **„Izveidot”** — skriptu raksti pats (sk. 5.3);
   - **„Ievadīt likmes manuāli”** — ja bankas lapā ir robotu pārbaude (sk. 7. nodaļu).
5. Ja pamani kļūdu formā (piem., nepareizs segments), 1. solī spied **„Atpakaļ uz formu”**. Logs atveras ar ievadītajām vērtībām. Skripts tad netiek saglabāts.
6. Pēc **„Apstiprināt un nosūtīt uz VM”** skripts un jaunais produkts nonāk VM vienlaikus. Spied **„Palaist VM”**, lai pārbaudītu.

### 6.2. Pievienot produktu skriptam, kuram produkta nav

Skripts bez produkta VM netiek palaists. Šādi skripti ir redzami cilnē **„Skripti neietekmē rezultātu tabulas”**.

1. Atver **„Veikt izmaiņas”** → **„Banku produkti”** → cilne **„Skripti neietekmē rezultātu tabulas”**.
2. Skripta rindā spied **„Pievienot produktu”**.
3. Aizpildi laukus (saite, segments, rezultātu tabulas…) un spied **„Saglabāt produktu VM”**.

Ja produkts ar tādiem pašiem datiem jau ir, redzēsi „Tāds produkts jau ir — nomaini, piem., saiti vai segmentu”.

> „Apskatīt/labot produktu” maina esošo produktu, nevis izveido jaunu. Tāpēc, ja to izmanto, lai mainītu segmentu, iepriekšējais produkts vairs nebūs sarakstā.

---

## 7. Likmes manuāli („Traucē robots”)

Dažu banku lapās ir robotu pārbaude („Vai esi robots?”), un skripts likmes nolasīt nevar. Tad likmes ievadi pats vai iedod MI ekrānšāviņu. Šādiem produktiem ir statuss **„Traucē robots”** (dzeltens), un VM to skriptu nepalaiž, bet izmanto tavas ievadītās likmes.

### 7.1. Kā atvērt manuālo ievadi

- skripta labošanas logā 1. solī spied **„Ievadīt likmes manuāli”** (ja, testējot vai rakstot skriptu, kļūst skaidrs, ka lapu nolasīt nevar);
- tabulas rindā cilnē **„Skripti”**, **„Info”** vai **„Skripti neietekmē rezultātu tabulas”** spied **„Ievadīt likmes”**;
- logā „Produkts un rezultātu tabulas” spied **„Ievadīt likmes manuāli”**;
- jaunai bankai logā „Pievienot skriptu” spied **„Ievadīt likmes manuāli”**.

Cilnē **„Skripti”** ar **„Rādīt:”** → **„Traucē robots — likmes jāievada manuāli (N)”** var atlasīt visus šādus produktus.

### 7.2. Ievadīt likmes ar roku

1. Logā **„Likmes manuāli”** ir saite uz bankas lapu. Atver to un atrodi likmes.
2. Pārbaudi **„Rezultātu tabulas, kurās būs likmes”** un **paveidu** (nosaukumu rezultātu tabulā).
3. Ievadi likmes tabulā. Noguldījumam katram termiņam ir sava kolonna, kā arī „Min. summa (EUR)”. Krājkontam ir viena kolonna „Procentu likme”. Pa šūnām var pārvietoties ar Enter un bultiņām.
4. **Iekopēšana no Excel (Ctrl+V):**
   - vairākas šūnas tiek ielīmētas pēc kārtas, sākot no izvēlētās šūnas;
   - divas kolonnas „termiņš | likme” (piem., „3 mēn.”, „1 gads”) tiek ielīmētas pēc termiņa;
   - rinda ar termiņu virsrakstiem un zem tās likmes tiek ielīmēta pēc virsrakstiem.
5. Zem laukiem ir apskate: tās pašas pārbaudes kā skripta rezultātam. Ja apskatē ir kļūda, izlabo likmes.
6. Pēc vajadzības ieraksti komentāru un spied **„Apstiprināt un nosūtīt uz VM”**.

VM uzreiz ieraksta likmes vēsturē, un produkta statuss kļūst **„Traucē robots”**.

### 7.3. Ievadīt likmes ar MI (no ekrānšāviņa)

1. Logā „Pievienot likmes manuāli” spied **„Ievadīt ar MI”**. Čatā redzama saite un lūgums iedot ekrānšāviņu.
2. Uzņem likmju tabulas ekrānšāviņu (Windows: **Win+Shift+S**).
3. Čatā ielīmē to ar **Ctrl+V** vai pievieno ar pogu **„+”**. Der arī nokopēts teksts no lapas.
4. MI nolasa likmes un aizpilda laukus. **Pārbaudi katru likmi** pret bankas lapu.
5. Spied **„Apstiprināt un nosūtīt uz VM”**. MI pats uz VM neko nesūta.

**„Ar MI testēt vietni”** — MI pārbauda, vai bankas lapa atveras bez robotu pārbaudes. Ja atveras, tas piedāvā uzrakstīt skriptu. Ja neatveras, tas lūdz ekrānšāviņu.

### 7.4. Svarīgi: likmes jāievada pirms katras visu banku skrāpēšanas

Visu banku skrāpēšanā (arī iknedēļas) manuālajām likmēm jābūt ievadītām **pēc iepriekšējās visu banku skrāpēšanas vai tās pašas dienas laikā**. Citādi produktam ir kļūda „ievadi likmes no jauna”, Excel fails **netiek izveidots**, un e-pastā ir atgādinājums.

Ko darīt:
1. Pirms pirmdienas (vai pirms pogas „Palaist visas bankas”) katram produktam „Traucē robots” ievadi likmes no jauna (7.2 vai 7.3). Var ievadīt arī tās pašas likmes, ja tās nav mainījušās.
2. Ja e-pastā saņēmi atgādinājumu: ievadi likmes un spied **„Palaist visas bankas”** (sk. 3.3).

### 7.5. Kā produkts atgriežas pie skripta

Ja vēlāk bankas lapu atkal var nolasīt, izlabo vai uzraksti skriptu (5. nodaļa) un nosūti to ar „Apstiprināt un nosūtīt uz VM”. Manuālās likmes tiek izņemtas automātiski, un pēc nākamās skrāpēšanas produkts ir parasts.

Lai pamēģinātu, vai skriptu tomēr var uzrakstīt (piem., lapa atveras ar pārlūku Chromium), logā **„Likmes manuāli”** spied **„Izveidot skriptu ar MI”**:
1. Manuālā ievade aizveras (šeit ievadītās likmes netiek saglabātas), un tajā pašā logā labošanai atveras produkta skripts (jaunai bankai — jauns skripts kopā ar produktu).
2. MI atver bankas lapu, uzraksta skriptu un to notestē.
3. Ja tests izdodas — tālāk kā parasti: **„Testēt lietotnē”** un **„Apstiprināt un nosūtīt uz VM”** (5. nodaļa).
4. Ja lapu atvērt nevar — skripta logā 1. solī spied **„Ievadīt likmes manuāli”**, un manuālā ievade atveras atkal.

---

## 8. Banku produkti un rezultātu tabulas

### 8.1. Labot produktu

Produkts nosaka, **kuru** lapu skrāpē un **kurās** rezultātu tabulās likmes nonāk. Skripts nosaka, **kā** likmes tiek nolasītas.

1. Atver **„Veikt izmaiņas”** → **„Banku produkti”**. Cilnes virs tabulas atbilst Excel faila lapām.
2. Produkta rindā spied **„Apskatīt/labot produktu”**.
3. Logā **„Produkts un rezultātu tabulas”** maini vajadzīgos laukus: saiti, segmentu, produkta veidu, skriptu, **rezultātu tabulas**, **„Nosaukums rezultātu tabulā”** (ja tukšs, tiek izmantots skripta paveids). Lauku izmaiņas uzreiz parāda, kurās tabulās produkts būs.
4. Pēc vajadzības ieraksti komentāru un spied **„Saglabāt produktu VM”**.

Ja maini saiti, segmentu, produkta veidu vai skriptu, statuss kļūst „nav palaists”. Spied **„Skrāpēt skriptu VM”**, lai pārbaudītu.

- **„Atcelt izmaiņas”** atgriež saglabātās vērtības. Ja izmaiņu nav, parādās logs „Nav izmaiņu”.
- **„Aizvērt”** aizver logu un atmet nesaglabātās izmaiņas.

### 8.2. Dzēst produktu

Spied **„Dzēst”** tabulas rindā vai **„Dzēst produktu”** logā. Apstiprinājuma logā vari ierakstīt iemeslu, tad spied **„Dzēst”**. Tiek dzēsts tikai produkts, skripts paliek. Ja jādzēš arī skripts, sk. 5.5.

### 8.3. Mainīt produktu secību rezultātu tabulā

Rezultātu tabulas cilnē produkta rindā spied **▲** vai **▼**. Katra rezultātu tabula ir sakārtota atsevišķi. Tāda pati secība būs Excel failā un lapā „Info”. Katra pārvietošana uzreiz tiek saglabāta VM.

### 8.4. Rezultātu tabulas (Excel lapas)

1. Atver **„Veikt izmaiņas”** → **„Rezultātu tabulas”**. Sarakstā ir visas tabulas Excel secībā. „Info” vienmēr ir pēdējā.
2. **Pievienot:** spied **„+ Pievienot rezultātu tabulu”**. Ievadi nosaukumu (līdz 31 zīmei, bez `[ ] : * ? / \ ;`), veidu (noguldījums / krājkonts) un noguldījumiem termiņus mēnešos, atdalītus ar semikolu, piem., `1;3;6;12;24`. Pārbaudi kolonnu priekšskatījumu un spied **„Pievienot tabulu un saglabāt VM”**.
3. **Labot** (nosaukumu, termiņus): rindā spied **„Labot”**, maini un spied **„Saglabāt VM”**. Ja tabulu pārdēvē, produkti tajā paliek.
4. **Secība:** ▲ / ▼.
5. **Dzēst:** **„Dzēst”** vai **„Dzēst tabulu”**. Apstiprinājumā redzami ietekmētie produkti. Pēc dzēšanas šie produkti vairs nenonāk šajā tabulā.

Tabulas veidu nevar mainīt, ja tajā ir cita veida produkti.

> **Ja e-pastā vai kopsavilkumā ir brīdinājums par termiņu, kuram nav kolonnas** (bankai ir, piem., 18 mēnešu likme, bet tabulā nav kolonnas „18 months”), pievieno termiņu rezultātu tabulai šeit. Līdz tam šī likme Excel failā neparādās, bet paliek vēsturē.

### 8.5. Divi lietotāji vienlaikus

- Kad sāc labot skriptu, produktu vai rezultātu tabulas, tie tiek **bloķēti** tev. Otrs lietotājs redz „<objekts> pašlaik labo <vārds> — tu vari tikai skatīt”.
- Bloķēšana beidzas, kad saglabā, atcel vai beidz darbu. Ja nekas nenotiek, tā beidzas automātiski pēc **60 minūtēm**.
- Ja kāds cits ir mainījis failu kopš tu to atvēri, nosūtīšana tiek atteikta: „Fails … VM ir mainījies kopš tā nolasīšanas (to labojis cits lietotājs). Nosūtīšana atteikta — pārlādē failu un salīdzini versijas.” Tad spied **„Pārlādēt”**, salīdzini un atkārto izmaiņas.
- **„Pārlādēt”** (jebkurā „Veikt izmaiņas” cilnē) nolasa jaunākos datus no VM. Redzams paziņojums „Dati pārlādēti no VM”.

---

## 9. Iestatījumi (retāk vajadzīgi)

Izvēlnē atver **„Mainīt iestatījumus”**.

| Kartīte / poga | Kad lietot |
|---|---|
| **Savienojums** → **„Pārbaudīt savienojumu”** | Ja lietotne neatrod VM datus. |
| **VM kods** → **„Atjaunināt VM kodu”** | Ja izvēlnes poga „Mainīt iestatījumus” ir **sarkana** vai pēc pieteikšanās redzams paziņojums „VM nav jaunākā VM koda versija.”. Poga nosūta uz VM lietotnes kopīgo kodu. Banku skripti netiek pārrakstīti. **„Pārbaudīt versiju”** pārbauda versiju vēlreiz. |
| **Rezerves kopija** → **„Nosūtīt rezerves kopiju”** | Ja pēc saglabāšanas bija ziņojums, ka rezerves kopiju neizdevās nosūtīt. Rezerves kopija parasti tiek nosūtīta automātiski pēc katras izmaiņas. |
| **MI asistenta noteikumi** | Pastāvīgas norādes MI skriptu labošanai, piem., jauni termiņu sinonīmi. |
| **MI analītikas noteikumi** | Kādus grafikus un tabulas MI veido ar pogu „Izveidot analītiku ar MI”. |

**MI noteikumu labošana:**
1. Izmaini tekstu kartītē. Pēc vajadzības ieraksti komentāru.
2. Spied **„Saglabāt VM”**. Ar **„Atcelt izmaiņas”** var atgriezt saglabāto tekstu. **„Atjaunot noklusējumu”** ievieto sākotnējos noteikumus. Lai tie darbotos, pēc tam jāspiež „Saglabāt VM”.
3. **Pārlādē lapu pārlūkā** (F5), jo jaunie noteikumi darbojas tikai jaunā sarunā.

---

## 10. Ko darīt, ja…

### Skrāpēšana un rezultāti

| Ko redzi | Kāpēc | Ko darīt |
|---|---|---|
| E-pastā vai kopsavilkumā: **„Excel fails netika izveidots”** | Kaut vienam produktam rezultātu tabulās ir kļūda. | Apskati sarakstu „Neizdevās:”. Izlabo skriptu (5.) vai ievadi likmes (7.) → **„Palaist visas bankas”** (3.3). Līdz tam lieto pēdējo veiksmīgo failu. |
| Produktam statuss **kļūda** | Banka mainījusi lapu, lapa nav pieejama, robotu pārbaude vai neviena likme. | Atver skriptu → **„Labot ar MI”** (5.2). Ja lapa neatveras robotu dēļ → manuālā ievade (7.). |
| Kļūda **„… ievadi likmes no jauna”** | Manuālās likmes ievadītas pirms iepriekšējās visu banku skrāpēšanas. | Ievadi likmes no jauna (7.4) → **„Palaist visas bankas”**. |
| Brīdinājums par **termiņu, kuram nav kolonnas** | Bankai ir termiņš, kura rezultātu tabulā nav. | Ja tas vajadzīgs, pievieno termiņu rezultātu tabulai (8.4). Excel fails tomēr tiek izveidots. |
| **„Skrāpēšana VM jau notiek — pagaidi, līdz tā beidzas”** | Jau notiek cita skrāpēšana (cron, otrs lietotājs vai tava iepriekšējā). | Pagaidi. Spied **„Rādīt skrāpēšanas gaitu”** vai **„Pārlādēt”**. |
| **„VM vēl nav neviena veiksmīgi izveidota Excel faila”** | Neviena visu banku skrāpēšana vēl nav izdevusies. | Izlabo kļūdas un palaid visas bankas. |
| Pirmdienā **nepienāca e-pasts** | Skrāpēšana nesākās (VM izslēgta, nav grafika) vai e-pasta sūtīšana neizdevās. | Atver „Skriptu iedarbināšana virtuālajā mašīnā (VM)”. Ja kopsavilkums ir jauns, problēma ir tikai e-pastā (statuss redzams kopsavilkumā). Ja kopsavilkums ir vecs, ziņo uzturētājam. |
| Likmes Excel failā izskatās nepareizas | Skripts nolasa nepareizu paveidu, segmentu vai tabulu. | Atver skriptu → **„Labot ar MI”** un čatā apraksti, kas nav pareizi. |

### Skripta tests un nosūtīšana

| Ko redzi | Kāpēc | Ko darīt |
|---|---|---|
| Tests: **sintakses kļūda** ar rindas numuru | Kļūda Python kodā. | Izlabo norādīto rindu vai lūdz MI. |
| Tests: **„neatļauts imports …”**, **„neatļauta funkcija …”** vai **„neatļauts atribūts …”** | Drošības pārbaude: skriptā drīkst lietot tikai likmju nolasīšanai vajadzīgos rīkus. | Lūdz MI pārrakstīt skriptu bez aizliegtās daļas. |
| **„Tests pārsniedza 120 s laika limitu”** | Lapa lādējas ļoti lēni vai skripts gaida elementu, kura nav. | Testē vēlreiz. Ja atkārtojas, lūdz MI pārbaudīt skriptu. |
| **„Testa process beidzās bez rezultāta”** | Skripts avarēja. | Kļūdas teksts redzams zem testa rezultāta. Nodod to MI. |
| Tests izdevās, bet **0 likmes** vai kļūda par datu formātu | Skripts neatrada likmes. | Lūdz MI. Ja lapa neatveras robotu dēļ → manuālā ievade. |
| **„Vispirms skriptam jāiziet tests — spied „Testēt lietotnē””** | Nav veiksmīga testa. | Spied **„Testēt lietotnē”**. |
| **„Kods mainīts pēc testa — notestē lietotnē vēlreiz”** | Pēc testa kods tika mainīts. | Testē vēlreiz. |
| **„Ievadi izmaiņu aprakstu”** | Apraksta lauks ir tukšs. | Ieraksti, ko un kāpēc maini. |
| **„… pašlaik labo <vārds> — saglabāt nevar.”** | To pašu labo otrs lietotājs. | Sazinies ar viņu vai pagaidi (līdz 60 min). |
| **„Fails … VM ir mainījies kopš tā nolasīšanas …”** | Otrs lietotājs saglabāja izmaiņas pirms tevis. | **„Pārlādēt”**, salīdzini un atkārto savas izmaiņas. |
| **„Vispirms atjaunini VM kodu …”** | VM ir vecāka koda versija. | „Mainīt iestatījumus” → **„Atjaunināt VM kodu”** (9.). |
| **„Vispirms apstiprini vai atcel … labošanu”** | Cits skripts vēl ir atvērts labošanā. | Pabeidz vai spied **„Atcelt izmaiņas”** atvērtajā skriptā. |
| Pēc saglabāšanas: rezerves kopiju **neizdevās nosūtīt** | Nav savienojuma ar rezerves repozitoriju. | Izmaiņa VM ir saglabāta. Vēlāk spied **„Nosūtīt rezerves kopiju”** (9.) vai vienkārši saglabā nākamo izmaiņu. Ja kļūda atkārtojas, ziņo uzturētājam. |

### MI asistents

| Ko redzi | Kāpēc | Ko darīt |
|---|---|---|
| **„MI nav pieejams (…)”** | MI pakalpojums nav iestatīts vai nav pieejams. | Labo ar roku (5.3) vai ievadi likmes manuāli. Ziņo uzturētājam. |
| MI saka, ka **lapu atvērt nevar** | Robotu aizsardzība vai lapa ielādē likmes ar JavaScript. | Iedod HTML (5.2) vai ekrānšāviņu (7.3). |
| MI atbild par **citu skriptu** vai jaucas | Saruna ir gara vai par citu tēmu. | Spied **„Jauna saruna”** un sāc no jauna. |
| MI noteikumu izmaiņas **nedarbojas** | Noteikumi tiek nolasīti sarunas sākumā. | Pārlādē lapu (F5). |
| Claude pārlūkā savienotājs **„Banku likmes” nedarbojas** (kļūda vai nav rīku) | VM izslēgta, adrese mainīta (jauns žetons vai jauna VM) vai savienotājs sarunā izslēgts. | Pārbaudi, vai savienotājs ieslēgts (4.3). Ja joprojām neiet, ziņo uzturētājam, lai saņemtu jaunu adresi. |
| Savienotāja adrese **nonākusi svešās rokās** | Adresi kāds redzējis (ekrānšāviņš, e-pasts). | Uzreiz ziņo uzturētājam: adrese tiks nomainīta, un vecā vairs nedarbosies. Pēc tam savienotāju pievieno no jauna. |

### Pieteikšanās un savienojums

| Ko redzi | Kāpēc | Ko darīt |
|---|---|---|
| **„Nepareiza parole. Atlikuši mēģinājumi: N.”** | Nepareiza parole. | Ievadi rūpīgi (pārbaudi Caps Lock). |
| **„Paroli varēs ievadīt pēc HH:MM.”** | 3 nepareizas paroles pēc kārtas. | Pagaidi līdz norādītajam laikam (stunda). |
| **„Parole nav iestatīta — lietotni nevar lietot.”** | Serverī nav iestatīta parole. | Ziņo uzturētājam. |
| Ilgi redzams **„Savienojas ar lietotni…”** | Lietotne serverī startē (pēc ilgāka pārtraukuma tas var aizņemt brīdi). | Pagaidi 1–2 minūtes, tad pārlādē lapu. |
| Dati neielādējas, kļūda par **VM savienojumu** | VM ir izslēgta vai nav pieejama. | „Mainīt iestatījumus” → **„Pārbaudīt savienojumu”**. Ja neizdodas, ziņo uzturētājam. |
| Izvēlnē **„Mainīt iestatījumus” ir sarkana** | VM ir vecāka koda versija. | **„Atjaunināt VM kodu”** (9.). |
| Redzams **„Darbs beigts”** | Sesija beigta (poga „Beigt darbu”). | **„Atvērt programmu no jauna”**. |

### Kad vērsties pie uzturētāja

Ziņo uzturētājam, ja:
- nav savienojuma ar VM vai MI ilgāk par dažām minūtēm;
- vairākas nedēļas pēc kārtas nav e-pasta vai jauna kopsavilkuma;
- parole nav iestatīta vai jāmaina;
- rezerves kopijas kļūda atkārtojas;
- „Atjaunināt VM kodu” neizdodas vai poga nav redzama, bet paziņojums par vecu versiju paliek;
- vajag Claude savienotāja adresi, tā nedarbojas vai nonākusi svešās rokās;
- jāpievieno, jānomaina vai jāizņem **e-pasta saņēmējs** (adreses, uz kurām VM sūta kopsavilkumu): lietotnē tās mainīt nevar, tās iestata uzturētājs VM.

Ziņojumā norādi, ko darīji, kādu tekstu redzēji (vislabāk ar ekrānšāviņu) un kad tas notika. Tehniskā informācija uzturētājam ir failos `README.md` (uzstādīšana) un `TEHNISKAIS_APRAKSTS.md`.
