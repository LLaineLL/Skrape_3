"""Excel lapu saraksts config/excel_lapas.csv: kuras lapas ir Excel failā, to secība, veids un termiņi.

Lietotājs lapas pievieno, labo un dzēš lietotnes sadaļā „Veikt izmaiņas” → „Rezultātu tabulu saraksts”. Rindas (banku saraksta kolonna
"lapas") norāda, kurās lapās tās iekļaut. Lapa „Info” nav sarakstā — tā vienmēr ir pēdējā un aizpildās
automātiski. Veidi: krājkonts (KREDITIESTADE | Nosaukums | Procentu likme) un noguldījums
(KREDITIESTADE | termiņu kolonnas).

Pāreja no vecā formāta (9 lapas kodā, excel_termini.csv, banks.csv kolonna "baltija"): legacy_*.
"""
import csv
import io
from dataclasses import dataclass
from pathlib import Path

from scrapers.models import (HOME_COUNTRY, PRODUCT_DEPOSIT, PRODUCT_SAVINGS, PRODUCTS, SEGMENT_BUSINESS,
                             SEGMENT_HOUSEHOLDS)

SHEETS_FILE = "excel_lapas.csv"
LEGACY_TERMS_FILE = "excel_termini.csv"
COLUMNS = ["lapa", "veids", "termini"]
INFO_TITLE = "Info"
MAX_TITLE = 31                 # Excel ierobežojums
FORBIDDEN = set("[]:*?/\\;")   # Excel neatļauj; ";" — atdalītājs banku saraksta kolonnā "lapas"
MAX_TERM_MONTHS = 600
DEFAULT_TERMS = (1, 3, 6, 9, 12, 18, 24, 36, 48, 60)


@dataclass(frozen=True)
class SheetDef:
    title: str
    kind: str                       # PRODUCT_SAVINGS vai PRODUCT_DEPOSIT
    terms: tuple[int, ...] = ()     # noguldījumu lapām — termiņu kolonnas mēnešos


def check_title(title: str) -> str:
    title = title.strip()
    if not title:
        raise ValueError("lapas nosaukums ir tukšs")
    if len(title) > MAX_TITLE:
        raise ValueError(f"lapas nosaukums „{title}” garāks par {MAX_TITLE} zīmēm")
    bad = sorted(FORBIDDEN & set(title))
    if bad:
        raise ValueError(f"lapas nosaukumā „{title}” nedrīkst būt {' '.join(bad)}")
    if title.lower() == INFO_TITLE.lower():
        raise ValueError("„Info” ir automātiska pēdējā lapa — izvēlies citu nosaukumu")
    return title


def parse_lapas(value) -> dict[str, int | None]:
    """Banku saraksta kolonna "lapas": „A:2;B” → {"A": 2, "B": None}.

    Skaitlis aiz „:” ir rindas vieta šajā lapā (lietotājs to maina ar ▲/▼); bez skaitļa rinda ir aiz
    sakārtotajām, pēc bankas nosaukuma. „:” lapas nosaukumā nav atļauts (Excel), tāpēc tas ir drošs atdalītājs.
    """
    out: dict[str, int | None] = {}
    for part in value.split(";") if isinstance(value, str) else []:
        title, _, pos = part.partition(":")
        if title.strip():
            out.setdefault(title.strip(), int(pos) if pos.strip().isdigit() else None)
    return out


def format_lapas(positions: dict[str, int | None]) -> str:
    return ";".join(f"{t}:{p}" if p else t for t, p in positions.items())


def parse_terms(text: str) -> tuple[int, ...]:
    """„12; 3;1” → (1, 3, 12); ValueError, ja nav veseli mēneši vai atkārtojas."""
    parts = [p.strip() for p in (text or "").split(";") if p.strip()]
    if not parts or not all(p.isdigit() and 0 < int(p) <= MAX_TERM_MONTHS for p in parts):
        raise ValueError(f"termiņiem jābūt veseliem mēnešiem 1–{MAX_TERM_MONTHS}, atdalītiem ar semikolu: '{text}'")
    terms = [int(p) for p in parts]
    if len(terms) != len(set(terms)):
        raise ValueError(f"termiņi atkārtojas: '{text}'")
    return tuple(sorted(terms))


def parse_sheets(text: str) -> list[SheetDef]:
    """Nolasa un pārbauda lapu sarakstu. Kļūdas gadījumā — ValueError ar skaidru tekstu."""
    with io.StringIO(text.lstrip("﻿"), newline="") as f:
        reader = csv.DictReader(f)
        if reader.fieldnames != COLUMNS:
            raise ValueError(f"{SHEETS_FILE}: kolonnas {reader.fieldnames}, gaidītas {COLUMNS}")
        sheets: list[SheetDef] = []
        for n, row in enumerate(reader, start=2):
            try:
                title = check_title(row["lapa"] or "")
                kind = (row["veids"] or "").strip()
                if kind not in PRODUCTS:
                    raise ValueError(f"veids '{kind}' (atļauts: {', '.join(PRODUCTS)})")
                terms = parse_terms(row["termini"]) if kind == PRODUCT_DEPOSIT else ()
                if any(s.title.lower() == title.lower() for s in sheets):
                    raise ValueError(f"lapa „{title}” atkārtojas")
            except ValueError as e:
                raise ValueError(f"{SHEETS_FILE} {n}. rinda: {e}") from e
            sheets.append(SheetDef(title, kind, terms))
    return sheets


def load_sheets(path: Path) -> list[SheetDef]:
    return parse_sheets(Path(path).read_text(encoding="utf-8-sig"))


def sheets_csv(sheets: list[SheetDef]) -> str:
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(COLUMNS)
    writer.writerows([s.title, s.kind, ";".join(map(str, s.terms))] for s in sheets)
    return out.getvalue()


# ---------- Pāreja no vecā formāta ----------

# (lapa, produkts, segments, True — LV / False — ārpus LV / None — pēc kolonnas "baltija")
LEGACY = [
    ("Latvijas majsaimn kraj", PRODUCT_SAVINGS, SEGMENT_HOUSEHOLDS, True),
    ("Latvijas uznem", PRODUCT_DEPOSIT, SEGMENT_BUSINESS, True),
    ("Latvija majsaimn. term", PRODUCT_DEPOSIT, SEGMENT_HOUSEHOLDS, True),
    ("Baltija majsaimn", PRODUCT_DEPOSIT, SEGMENT_HOUSEHOLDS, None),
    ("Krājkonti Uzņēmumi LV", PRODUCT_SAVINGS, SEGMENT_BUSINESS, True),
    ("Noguldījumi Uzņēmumi ārpus LV", PRODUCT_DEPOSIT, SEGMENT_BUSINESS, False),
    ("Krājkonti Mājsaimn. ārpus LV", PRODUCT_SAVINGS, SEGMENT_HOUSEHOLDS, False),
    ("Krājkonti Uzņēmumi ārpus LV", PRODUCT_SAVINGS, SEGMENT_BUSINESS, False),
]
LEGACY_BALTIC_TERMS = (1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 18, 24, 36, 60)


def legacy_sheets(product: str, segment: str, country: str, baltija: str | None) -> list[str]:
    """Lapas, kurās rinda bija pēc vecajiem noteikumiem (kolonna "baltija": jā / nē / tukšs)."""
    titles = []
    for title, sheet_product, sheet_segment, home in LEGACY:
        if (sheet_product, sheet_segment) != (product, segment):
            continue
        if home is None:
            flag = baltija if isinstance(baltija, str) else ""
            included = flag == "jā" or (flag == "" and country != HOME_COUNTRY)
        else:
            included = (country == HOME_COUNTRY) == home
        if included:
            titles.append(title)
    return titles


def legacy_sheet_defs(old_terms: dict[str, tuple[int, ...]]) -> list[SheetDef]:
    """Iepriekšējās 8 lapas; termiņi — no vecā excel_termini.csv (ja tur ir)."""
    defaults = {"Baltija majsaimn": LEGACY_BALTIC_TERMS}
    return [SheetDef(title, product, old_terms.get(title, defaults.get(title, DEFAULT_TERMS))
                     if product == PRODUCT_DEPOSIT else ())
            for title, product, _, _ in LEGACY]


def ensure_sheets_file(config: Path) -> bool:
    """Ja lapu saraksta vēl nav, izveido to no vecā formāta un dzēš excel_termini.csv. True — izveidots."""
    path, legacy = Path(config) / SHEETS_FILE, Path(config) / LEGACY_TERMS_FILE
    if path.exists():
        return False
    old_terms: dict[str, tuple[int, ...]] = {}
    if legacy.exists():
        with legacy.open(encoding="utf-8-sig", newline="") as f:
            for row in csv.DictReader(f):
                try:
                    old_terms[(row.get("lapa") or "").strip()] = parse_terms(row.get("termini") or "")
                except ValueError:
                    continue  # kļūdainai rindai — noklusējuma termiņi
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(sheets_csv(legacy_sheet_defs(old_terms)), encoding="utf-8", newline="\n")
    legacy.unlink(missing_ok=True)
    return True
