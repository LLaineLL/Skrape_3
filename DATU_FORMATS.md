# Likmju datu formāts

Noteikumi, kas jāievēro visos skrāpēšanas rezultātos un izveidotajos failos.

## Klienta segments
Noguldījumi vienmēr jānodala:
- mājsaimniecības
- uzņēmumi

Segmentu katrai saitei norāda lietotājs config/banks.csv (Mājsaimniecība / Uzņēmums).
Bankas segmentus sauc dažādi — sk. SINONIMI.md.

## Valsts
- Katrai likmei ir valsts divu burtu kods (LV, LT, EE, ...) no config/banks.csv.
- Latvija (LV) un pārējās valstis Excel failā ir atsevišķās lapās.

## Produkts
- noguldījums — termiņnoguldījums; termiņš obligāts;
- krājkonts — bez termiņa.

Bankas konkrētā produkta nosaukumu (piemēram, Krājkase, Zaļais Krājkonts) vai paveidu
(piemēram, procentu izmaksa termiņa beigās) raksta laukā "paveids".

## Termiņš
- Noguldījumiem vienmēr mēnešos (vesels skaitlis).
- Ja bankas lapā termiņš norādīts gados, pārvērš mēnešos: 1 gads = 12, 2 gadi = 24, 5 gadi = 60.
- Krājkontiem termiņa nav — lauks paliek tukšs.

## Summas
- Min. summa — minimālā summa, ja bankas lapā norādīta.
- Maks. summa — summa, līdz kurai likme ir spēkā, ja bankas lapā norādīta
  (piemēram, "likme tiek aprēķināta par atlikumu, kas nepārsniedz 10 000 EUR").
