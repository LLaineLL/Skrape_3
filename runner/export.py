"""Excel fails likmes_GGGG-MM-DD.xlsx: lapas no config/excel_lapas.csv un pēdējā lapa „Info”.

Ievade — vēstures likmju tabula (history.rates_frame), lai Excel var izveidot arī no vēstures CSV.
Kurās lapās ir katras rindas likmes, nosaka banku saraksta kolonna "lapas" (vēsturē — kolonna "lapas";
vecā vēsturē bez tās — vecie noteikumi ar kolonnu "baltija", sk. sheets.legacy_sheets).
Lapu un kolonnu nosaukumi (KREDITIESTADE, „1 month”…) ir lietotāja prasība — tos nemainīt.
"""
from pathlib import Path

import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Font
from openpyxl.utils import get_column_letter

from scrapers.models import PRODUCT_SAVINGS

from .sheets import INFO_TITLE, SHEETS_FILE, SheetDef, legacy_sheets, parse_lapas

BANK_HEADER = "KREDITIESTADE"
SAVINGS_HEADER = [BANK_HEADER, "Nosaukums", "Procentu likme"]
INFO_HEADER = ["VEIDS", BANK_HEADER, "MIN_SUMMA", "SAIKNE"]
INFO_SAVINGS = "Krājkonti"


def term_label(months: int) -> str:
    return "1 month" if months == 1 else f"{months} months"


def sheet_header(sheet: SheetDef) -> list[str]:
    if sheet.kind == PRODUCT_SAVINGS:
        return SAVINGS_HEADER
    return [BANK_HEADER, *(term_label(t) for t in sheet.terms)]


def split_sheets(value) -> list[str]:
    """Banku saraksta / vēstures kolonna "lapas": „A:2;B” → ["A", "B"] (bez rindas vietas lapā)."""
    return list(parse_lapas(value))


def row_keys(df: pd.DataFrame) -> pd.Series:
    """Viena lapas rinda = banka + skripts: vienai bankai lapā var būt vairākas rindas ar dažādiem skriptiem
    (piem., Krājkase un Krājkonts). Vecā vēsturē bez kolonnas "skripts" — banka + saite + paveids."""
    if "skripts" in df and df["skripts"].notna().all():
        sub = df["skripts"].astype(str)
    else:
        sub = df["saite"].fillna("").astype(str) + "|" + df["paveids"].fillna("").astype(str)
    return pd.Series(list(zip(df["banka"].astype(str), sub)), index=df.index, dtype=object)


def bank_order(title: str, keys, lapas) -> list[tuple]:
    """Rindu secība lapā: lietotāja iestatītā vieta („lapa:N” kolonnā "lapas"), pārējās — beigās pēc bankas nosaukuma."""
    pos: dict[tuple, int] = {}
    for key, value in zip(keys, lapas):
        p = parse_lapas(value).get(title)
        if p is not None:
            pos[key] = min(p, pos.get(key, p))
    return sorted(dict.fromkeys(keys), key=lambda k: (k not in pos, pos.get(k, 0), k))


def _ordered_groups(sheet: SheetDef, df: pd.DataFrame):
    """(rindas atslēga, tās likmes) lapas secībā."""
    lapas = df["lapas"] if "lapas" in df else [""] * len(df)
    keys = row_keys(df)
    for key in bank_order(sheet.title, keys, lapas):
        yield key, df[keys.apply(lambda k: k == key)]


def rate_sheets(rates: pd.DataFrame) -> pd.Series:
    """Katrai likmei — lapu saraksts (vecā vēsturē bez kolonnas "lapas" — pēc vecajiem noteikumiem)."""
    if "lapas" in rates:
        return rates["lapas"].apply(split_sheets)
    flags = rates["baltija"] if "baltija" in rates else pd.Series(None, index=rates.index)
    return pd.Series([legacy_sheets(p, s, c, b) for p, s, c, b in
                      zip(rates["produkts"], rates["segments"], rates["valsts"], flags)], index=rates.index)


def product_title(rate) -> str:
    """Krājkonta nosaukums lapā: kolonna "nosaukums" (no banku saraksta); vecā vēsturē bez tās — paveids."""
    name = rate.get("nosaukums")
    return name.strip() if isinstance(name, str) and name.strip() else rate["paveids"]


def _by_term(bank: str, group: pd.DataFrame) -> dict[int, float]:
    if group["termiņš_mēn"].duplicated().any():
        raise ValueError(f"{bank}: vienā lapā termiņi atkārtojas — vai vienam skriptam lapā ir divas rindas?")
    return {int(t): float(r) for t, r in zip(group["termiņš_mēn"], group["likme"])}


def _single_rate(bank: str, group: pd.DataFrame) -> pd.Series:
    if len(group) != 1:
        raise ValueError(f"{bank}: krājkontu lapā gaidīta 1 likme, ir {len(group)}")
    return group.iloc[0]


def _sheet_rows(sheet: SheetDef, df: pd.DataFrame, warnings: list[str]) -> tuple[list[list], list[tuple]]:
    """Lapas rindas (viena rinda = banka + skripts) un to atslēgas; termiņus ārpus kolonnām pievieno brīdinājumiem."""
    rows, keys = [], []
    for key, group in _ordered_groups(sheet, df):
        bank = key[0]
        keys.append(key)
        if sheet.kind == PRODUCT_SAVINGS:
            r = _single_rate(bank, group)
            rows.append([bank, product_title(r), float(r["likme"])])
            continue
        by_term = _by_term(bank, group)
        extra = sorted(set(by_term) - set(sheet.terms))
        if extra:
            warnings.append(f"Lapa „{sheet.title}”, {bank}: termiņi {extra} mēn. nav Excel kolonnās — "
                            f"neiekļauti. Lai iekļautu, pievieno tos tabulai lietotnes sadaļā „Veikt izmaiņas” → „Rezultātu tabulu saraksts”")
        rows.append([bank, *(by_term.get(t) for t in sheet.terms)])
    return rows, keys


def _info_rows(sheet: SheetDef, df: pd.DataFrame) -> list[list]:
    """Lapas Info rindas: VEIDS, KREDITIESTADE, MIN_SUMMA (krājkontiem — „Krājkonti”), SAIKNE."""
    rows = []
    for (bank, _), group in _ordered_groups(sheet, df):
        if sheet.kind == PRODUCT_SAVINGS:
            amount = INFO_SAVINGS
        else:  # ja termiņiem summas atšķiras — mazākā
            low = group["min_summa"].min()
            amount = None if pd.isna(low) else float(low)
        links = ", ".join(dict.fromkeys(group["saite"].dropna()))
        rows.append([sheet.title, bank, amount, links])
    return rows


def _write(wb: Workbook, title: str, header: list, rows: list[list]) -> None:
    ws = wb.create_sheet(title)
    ws.append(header)
    for row in rows:
        ws.append(row)
    for cell in ws[1]:
        cell.font = Font(bold=True)
    ws.freeze_panes = "B2"
    for col, name in enumerate(header, start=1):
        longest = max([len(str(name))] + [len(str(r[col - 1])) for r in rows if r[col - 1] is not None])
        ws.column_dimensions[get_column_letter(col)].width = min(max(longest + 2, 9), 45)


def build_excel(rates: pd.DataFrame, path: Path, sheets: list[SheetDef]) -> list[str]:
    """Izveido Excel failu un atgriež brīdinājumus (termiņi bez kolonnas, nezināmas lapas, cits veids)."""
    warnings: list[str] = []
    assigned = rate_sheets(rates)
    known = {s.title: s for s in sheets}
    for (bank, product), titles in zip(zip(rates["banka"], rates["produkts"]), assigned):
        for title in titles:
            if title not in known:
                warnings.append(f"{bank}: lapa „{title}” nav Excel lapu sarakstā ({SHEETS_FILE}) — neiekļauta")
            elif known[title].kind != product:
                warnings.append(f"{bank}: {product} nevar būt lapā „{title}” (tā ir {known[title].kind} lapa)")
    wb = Workbook()
    wb.remove(wb.active)
    info: list[list] = []
    for sheet in sheets:
        part = rates[assigned.apply(lambda titles: sheet.title in titles) & (rates["produkts"] == sheet.kind)]
        rows, keys = _sheet_rows(sheet, part, warnings)
        _write(wb, sheet.title, sheet_header(sheet), rows)
        # Info — tikai rindas, kurām lapā ir vismaz viena likme (ne tukša rinda)
        first = 2 if sheet.kind == PRODUCT_SAVINGS else 1
        with_rates = {k for k, r in zip(keys, rows) if any(v is not None for v in r[first:])}
        info += _info_rows(sheet, part[row_keys(part).apply(lambda k: k in with_rates)] if len(part) else part)
    _write(wb, INFO_TITLE, INFO_HEADER, info)  # vienmēr pēdējā
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(path)
    return list(dict.fromkeys(warnings))  # katrs brīdinājums vienreiz (vienai bankai vairākas likmes)
