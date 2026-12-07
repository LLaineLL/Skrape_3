"""Excel fails likmes_GGGG-MM-DD.xlsx: 9 lapas (sk. AGENTS.md „Rezultāts — Excel fails”).

Ievade — vēstures likmju tabula (history.rates_frame), lai Excel var izveidot arī no vēstures CSV.
Lapu 1–5 nosaukumi un kolonnas ir lietotāja noteikti — tos nemainīt (arī bez garumzīmēm).
5. lapa „Info” apraksta lapu 1–4 rindas: min. summa un skrāpētā saite.
Lapu 2–4 termiņu kolonnas ir failā config/excel_termini.csv, ko lietotājs labo bez koda izmaiņām.
"""
import csv
from dataclasses import dataclass
from pathlib import Path

import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Font
from openpyxl.utils import get_column_letter

from scrapers.models import (HOME_COUNTRY, PRODUCT_DEPOSIT, PRODUCT_SAVINGS, SEGMENT_BUSINESS,
                             SEGMENT_HOUSEHOLDS)

BANK_HEADER = "KREDITIESTADE"
OLD_HEADER = ["Banka", "Min. summa", "Maks. summa"]
TERMS_FILE = "excel_termini.csv"
MAX_TERM_MONTHS = 600
INFO_TITLE = "Info"
INFO_HEADER = ["VEIDS", BANK_HEADER, "MIN_SUMMA", "SAIKNE"]
INFO_POSITION = 4        # Info ir 5. lapa (pēc lapām 1–4)
INFO_SAVINGS = "Krājkonti"


@dataclass(frozen=True)
class Sheet:
    title: str
    product: str
    segment: str
    home: bool | None     # True — LV, False — ārpus LV, None — pēc banks.csv kolonnas "baltija"
    layout: str           # "named_savings" | "fixed_terms" | "baltic" | "deposit" | "savings"


SHEETS = [
    Sheet("Latvijas majsaimn kraj", PRODUCT_SAVINGS, SEGMENT_HOUSEHOLDS, True, "named_savings"),
    Sheet("Latvijas uznem", PRODUCT_DEPOSIT, SEGMENT_BUSINESS, True, "fixed_terms"),
    Sheet("Latvija majsaimn. term", PRODUCT_DEPOSIT, SEGMENT_HOUSEHOLDS, True, "fixed_terms"),
    Sheet("Baltija majsaimn", PRODUCT_DEPOSIT, SEGMENT_HOUSEHOLDS, None, "baltic"),
    Sheet("Krājkonti Uzņēmumi LV", PRODUCT_SAVINGS, SEGMENT_BUSINESS, True, "savings"),
    Sheet("Noguldījumi Uzņēmumi ārpus LV", PRODUCT_DEPOSIT, SEGMENT_BUSINESS, False, "deposit"),
    Sheet("Krājkonti Mājsaimn. ārpus LV", PRODUCT_SAVINGS, SEGMENT_HOUSEHOLDS, False, "savings"),
    Sheet("Krājkonti Uzņēmumi ārpus LV", PRODUCT_SAVINGS, SEGMENT_BUSINESS, False, "savings"),
]
TERM_SHEETS = [s.title for s in SHEETS if s.layout in ("fixed_terms", "baltic")]


def load_excel_terms(path: Path) -> dict[str, tuple[int, ...]]:
    """Nolasa un pārbauda config/excel_termini.csv. Kļūdas gadījumā — ValueError ar skaidru tekstu."""
    with Path(path).open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        if reader.fieldnames != ["lapa", "termini"]:
            raise ValueError(f"{TERMS_FILE}: kolonnas {reader.fieldnames}, gaidītas ['lapa', 'termini']")
        result: dict[str, tuple[int, ...]] = {}
        for n, row in enumerate(reader, start=2):
            title = (row["lapa"] or "").strip()
            if title not in TERM_SHEETS:
                raise ValueError(f"{TERMS_FILE} {n}. rinda: nezināma lapa '{title}' (atļautas: {', '.join(TERM_SHEETS)})")
            if title in result:
                raise ValueError(f"{TERMS_FILE} {n}. rinda: lapa '{title}' atkārtojas")
            parts = [p.strip() for p in (row["termini"] or "").split(";") if p.strip()]
            if not parts or not all(p.isdigit() and 0 < int(p) <= MAX_TERM_MONTHS for p in parts):
                raise ValueError(f"{TERMS_FILE} {n}. rinda: termiņiem jābūt veseliem mēnešiem 1–{MAX_TERM_MONTHS}, "
                                 f"atdalītiem ar semikolu: '{row['termini']}'")
            terms = [int(p) for p in parts]
            if len(terms) != len(set(terms)):
                raise ValueError(f"{TERMS_FILE} {n}. rinda: termiņi atkārtojas: '{row['termini']}'")
            result[title] = tuple(sorted(terms))
    missing = [t for t in TERM_SHEETS if t not in result]
    if missing:
        raise ValueError(f"{TERMS_FILE}: trūkst lapu: {', '.join(missing)}")
    return result


def term_label(months: int) -> str:
    return "1 month" if months == 1 else f"{months} months"


def _by_term(bank: str, group: pd.DataFrame) -> dict[int, float]:
    if group["termiņš_mēn"].duplicated().any():
        raise ValueError(f"{bank}: vienā lapā termiņi atkārtojas — vai bankai ir divas rindas banks.csv?")
    return {int(t): float(r) for t, r in zip(group["termiņš_mēn"], group["likme"])}


def _single_rate(bank: str, group: pd.DataFrame) -> pd.Series:
    if len(group) != 1:
        raise ValueError(f"{bank}: krājkontu lapā gaidīta 1 likme, ir {len(group)}")
    return group.iloc[0]


def _amounts(group: pd.DataFrame) -> list:
    # Ja summas dažādiem termiņiem atšķiras, rāda plašāko diapazonu
    lo, hi = group["min_summa"].min(), group["maks_summa"].max()
    return [None if pd.isna(lo) else float(lo), None if pd.isna(hi) else float(hi)]


def _sheet_rows(sheet: Sheet, df: pd.DataFrame, terms: tuple[int, ...],
                warnings: list[str]) -> tuple[list, list[list]]:
    """Atgriež lapas galveni un rindas; termiņus ārpus fiksētajām kolonnām pievieno brīdinājumiem."""
    rows = []
    if sheet.layout == "named_savings":
        for bank, group in df.groupby("banka", sort=True):
            r = _single_rate(bank, group)
            rows.append([bank, r["paveids"], float(r["likme"])])
        return [BANK_HEADER, "Nosaukums", "Procentu likme"], rows

    if sheet.layout in ("fixed_terms", "baltic"):
        baltic = sheet.layout == "baltic"
        keys = ["valsts", "banka"] if baltic else ["banka"]
        for index, (_, group) in enumerate(df.groupby(keys, sort=True), start=1):
            bank = group["banka"].iloc[0]
            by_term = _by_term(bank, group)
            extra = sorted(set(by_term) - set(terms))
            if extra:
                warnings.append(f"Lapa „{sheet.title}”, {bank}: termiņi {extra} mēn. nav Excel kolonnās — "
                                f"neiekļauti. Lai iekļautu, pievieno tos failā config/{TERMS_FILE}")
            values = [by_term.get(t) for t in terms]
            rows.append([bank, group["valsts"].iloc[0], *values, index] if baltic else [bank, *values])
        labels = [term_label(t) for t in terms]
        return ([BANK_HEADER, "Valsts", *labels, "Index"] if baltic else [BANK_HEADER, *labels]), rows

    if sheet.layout == "deposit":
        terms = sorted(int(t) for t in df["termiņš_mēn"].dropna().unique())
        for bank, group in df.groupby("banka", sort=True):
            by_term = _by_term(bank, group)
            rows.append([bank, *_amounts(group), *(by_term.get(t) for t in terms)])
        return OLD_HEADER + terms, rows

    for bank, group in df.groupby("banka", sort=True):  # "savings"
        rows.append([bank, *_amounts(group), float(_single_rate(bank, group)["likme"])])
    return OLD_HEADER + ["Likme"], rows


def _groups(sheet: Sheet, df: pd.DataFrame):
    """Lapas rindu grupas tādā pašā secībā kā _sheet_rows (lapai Info)."""
    keys = ["valsts", "banka"] if sheet.layout == "baltic" else ["banka"]
    return (group for _, group in df.groupby(keys, sort=True))


def _info_rows(sheet: Sheet, df: pd.DataFrame) -> list[list]:
    """Lapas Info rindas vienai no lapām 1–4: VEIDS, KREDITIESTADE, MIN_SUMMA, SAIKNE."""
    rows = []
    for group in _groups(sheet, df):
        if sheet.layout == "named_savings":
            amount = INFO_SAVINGS
        elif sheet.layout == "baltic":
            amount = group["valsts"].iloc[0]
        else:
            amount = _amounts(group)[0]
        links = ", ".join(dict.fromkeys(group["saite"].dropna()))
        rows.append([sheet.title, group["banka"].iloc[0], amount, links])
    return rows


def _select(sheet: Sheet, rates: pd.DataFrame) -> pd.DataFrame:
    """Lapas likmes; lapā „Baltija majsaimn” — rindas, kas banks.csv atzīmētas kolonnā "baltija"."""
    part = rates[(rates["produkts"] == sheet.product) & (rates["segments"] == sheet.segment)]
    abroad = part["valsts"] != HOME_COUNTRY
    if sheet.home is not None:
        return part[abroad != sheet.home]
    if "baltija" not in part:  # vecs vēstures fails — tāpat kā agrāk: ārpus LV
        return part[abroad]
    flag = part["baltija"]
    return part[flag.eq("jā") | (flag.isna() & abroad)]


def _write(wb: Workbook, title: str, header: list, rows: list[list]) -> None:
    ws = wb.create_sheet(title)
    ws.append(header)
    for row in rows:
        ws.append(row)
    _format(ws, header, rows)


def _format(ws, header: list, rows: list[list]) -> None:
    for cell in ws[1]:
        cell.font = Font(bold=True)
    ws.freeze_panes = "B2"
    for col, title in enumerate(header, start=1):
        longest = max([len(str(title))] + [len(str(r[col - 1])) for r in rows if r[col - 1] is not None])
        ws.column_dimensions[get_column_letter(col)].width = min(max(longest + 2, 9), 45)


def build_excel(rates: pd.DataFrame, path: Path, terms: dict[str, tuple[int, ...]]) -> list[str]:
    """Izveido Excel failu un atgriež brīdinājumus (piem., termiņi, kam nav kolonnas).

    terms — lapu 2–4 termiņu kolonnas no load_excel_terms().
    """
    warnings: list[str] = []
    wb = Workbook()
    wb.remove(wb.active)
    info: list[list] = []
    for n, sheet in enumerate(SHEETS):
        if n == INFO_POSITION:
            _write(wb, INFO_TITLE, INFO_HEADER, info)
        part = _select(sheet, rates)
        header, rows = _sheet_rows(sheet, part, terms.get(sheet.title, ()), warnings)
        _write(wb, sheet.title, header, rows)
        if n < INFO_POSITION:
            info += _info_rows(sheet, part)
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(path)
    return warnings
