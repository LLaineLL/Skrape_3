"""Excel lapu saraksta (config/excel_lapas.csv) izmaiņas un to ietekme uz banku saraksta kolonnu "lapas".

Tikai datu loģika (bez Shiny), lai to var testēt. Lapas pārdēvēšana vai dzēšana maina arī banku saraksta
rindas, tāpēc abi faili tiek nosūtīti uz VM vienā commit.
"""
import pandas as pd

from runner.export import split_sheets
from runner.sheets import (INFO_TITLE, SHEETS_FILE, SheetDef, check_title, format_lapas, parse_lapas, parse_sheets,
                           parse_terms, sheets_csv)
from scrapers.models import PRODUCT_DEPOSIT, PRODUCTS

TABLE_COLUMNS = ["Nr.", "Tabula (Excel lapa)", "Veids", "Termiņi (mēn.)", "Produkti"]


def sheets_table(sheets: list[SheetDef], banks: pd.DataFrame) -> pd.DataFrame:
    """Lapas Excel secībā un pēdējā — automātiskā „Info”."""
    rows = [[n, s.title, s.kind, "; ".join(map(str, s.terms)), len(sheet_rows(banks, s.title))]
            for n, s in enumerate(sheets, start=1)]
    rows.append([len(sheets) + 1, INFO_TITLE, "automātiski", "visu lapu bankas, min. summa, saite", ""])
    return pd.DataFrame(rows, columns=TABLE_COLUMNS)


def sheet_rows(banks: pd.DataFrame, title: str) -> pd.DataFrame:
    """Banku saraksta rindas, kurām norādīta šī lapa."""
    if banks.empty:
        return banks
    return banks[banks["lapas"].apply(lambda v: title in split_sheets(v))]


def form_sheet(title: str, kind: str, terms: str) -> SheetDef:
    """Lapa no formas laukiem; ValueError ar paskaidrojumu."""
    if kind not in PRODUCTS:
        raise ValueError(f"veids: atļauts {' vai '.join(PRODUCTS)}")
    parsed = parse_terms(terms.replace(",", ";")) if kind == PRODUCT_DEPOSIT else ()
    return SheetDef(check_title(title), kind, parsed)


def checked(sheets: list[SheetDef]) -> list[SheetDef]:
    """Viss saraksts pārbaudīts tāpat kā VM (piem., nosaukumi neatkārtojas)."""
    return parse_sheets(sheets_csv(sheets))


def kind_problem(banks: pd.DataFrame, title: str, kind: str) -> str:
    """Lapas veidu nevar mainīt, ja tai piesaistītas cita produkta rindas."""
    other = sheet_rows(banks, title)
    other = other[other["produkts"] != kind] if not other.empty else other
    if other.empty:
        return ""
    n = len(other)
    count = f"piesaistīts {n} produkts" if n % 10 == 1 and n % 100 != 11 else f"piesaistīti {n} produkti"
    whom = "šim produktam" if n == 1 else "šiem produktiem"
    return (f"rezultātu tabulai „{title}” {count} ar produkta veidu "
            f"{other['produkts'].iloc[0]} — vispirms noņem šo rezultātu tabulu {whom} sadaļā "
            "„Veikt izmaiņas” → „Banku produkti” → „Apskatīt/labot produktu”")


def _replace_in_banks(banks: pd.DataFrame, old: str, new: str | None) -> pd.DataFrame:
    def change(value: str) -> str:  # rindas vieta lapā („lapa:N”) paliek arī pārdēvētai lapai
        out: dict[str, int | None] = {}
        for title, pos in parse_lapas(value).items():
            title = new if title == old else title
            if title:
                out.setdefault(title, pos)
        return format_lapas(out)
    out = banks.copy()
    out["lapas"] = out["lapas"].apply(change)
    return out


def rename_in_banks(banks: pd.DataFrame, old: str, new: str) -> pd.DataFrame:
    return _replace_in_banks(banks, old, new)


def remove_from_banks(banks: pd.DataFrame, title: str) -> pd.DataFrame:
    return _replace_in_banks(banks, title, None)


def move(sheets: list[SheetDef], index: int, step: int) -> list[SheetDef]:
    """Pārvieto lapu par vienu vietu (step -1 — uz augšu, +1 — uz leju)."""
    target = index + step
    if not 0 <= index < len(sheets) or not 0 <= target < len(sheets):
        raise ValueError("lapu tālāk pārvietot nevar („Info” vienmēr ir pēdējā)")
    out = list(sheets)
    out[index], out[target] = out[target], out[index]
    return out


def change_message(old: SheetDef | None, new: SheetDef | None, note: str = "", rows: int = 0) -> str:
    """Commit apraksts: kura lapa un kas mainīts (lietotāja komentārs — beigās)."""
    if old is None:
        text = f"{SHEETS_FILE}: pievienota lapa „{new.title}” ({new.kind})"
    elif new is None:
        text = f"{SHEETS_FILE}: dzēsta lapa „{old.title}”"
    else:
        changed = []
        if old.title != new.title:
            changed.append(f"nosaukums „{old.title}” → „{new.title}”")
        if old.kind != new.kind:
            changed.append(f"veids {old.kind} → {new.kind}")
        if old.terms != new.terms:
            changed.append(f"termiņi {';'.join(map(str, new.terms)) or '—'}")
        text = f"{SHEETS_FILE}: lapa „{new.title}” — mainīts: {', '.join(changed)}"
    if rows:
        text += f"; mainīti {rows} banku produkti"
    return f"{text}; {note.strip()}" if note.strip() else text
