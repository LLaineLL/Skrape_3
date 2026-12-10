"""Cilnes „Veikt izmaiņas skriptos” tabula: banku saraksta rindas pa rezultātu tabulām (Excel faila lapām), ar likmēm un skriptiem.

Tikai datu loģika (bez Shiny), lai to var testēt. Katrai Excel lapai (config/excel_lapas.csv) — sava cilne
ar tādām pašām kolonnām kā Excel failā (pēdējās zināmās likmes), un beigās skripts, statuss un laiks.
Rinda, kas ir vairākās lapās, redzama visās. Pēdējā cilne „Skripti neietekmē rezultātu tabulas”: rindas, kas nav
nevienā rezultātu tabulā, un skripti bez rindām (piem., <banka>_common.py).
"""
import re

import pandas as pd

from runner.export import BANK_HEADER, product_title, sheet_header, split_sheets
from runner.sheets import SheetDef, format_lapas, parse_lapas
from scrapers.base import BANKS_COLUMNS, MAX_PRODUCT_NAME
from scrapers.models import PRODUCT_SAVINGS, PRODUCTS, SEGMENTS

NOT_INCLUDED = "netiek iekļauta rezultātu tabulās"
NO_ROW = "bez rindas"
NO_EXCEL_TAB = "Skripti neietekmē rezultātu tabulas"
HELPER = "palīgfails"
ERROR = "kļūda"
TAIL = ["Skripts", "Statuss", "Laiks"]  # pēc Excel kolonnām — kas rindu aizpilda un kā tam veicās
STATUS_FILTER = {"": "Statuss: visi", ERROR: ERROR, "izdevās": "izdevās", "nav palaists": "nav palaists"}
RATE_KEY = ["regcode", "segments", "produkts", "saite"]  # likmes ↔ saraksta rinda
FIELD_LABELS = {"regcode": "regcode", "url": "saite", "segments": "segments", "valsts": "valsts (no regcode)",
                "produkts": "produkts", "skripts": "skripts", "lapas": "rezultātu tabulas",
                "nosaukums": "nosaukums rezultātu tabulā"}


def country_from_regcode(regcode: str) -> str:
    """Valsts no regcode: Latvijas bankām reģ. nr. (cipari) → LV, ārzemju bankām regcode jau ir valsts kods."""
    regcode = str(regcode or "").strip()
    return "LV" if regcode.isdigit() else regcode.upper()


def tabs(sheets: list[SheetDef]) -> list[str]:
    return [s.title for s in sheets] + [NO_EXCEL_TAB]


def row_sheets(row, sheets: list[SheetDef]) -> list[str]:
    """Rindas Excel lapas, kas ir lapu sarakstā un atbilst produktam (arī nesaglabātām formas vērtībām)."""
    chosen = split_sheets(row["lapas"])
    return [s.title for s in sheets if s.title in chosen and s.kind == row["produkts"]]


def sheets_text(row, sheets: list[SheetDef]) -> str:
    return " + ".join(row_sheets(row, sheets)) or NOT_INCLUDED


def sheet_choices(sheets: list[SheetDef], product: str | None = None) -> dict[str, str]:
    """Izvēle formā: lapas nosaukums → „nosaukums (veids)”; ja produkts zināms — tikai tā veida lapas."""
    return {s.title: f"{s.title} ({s.kind})" for s in sheets if product in (None, s.kind)}


def latest_rates(rates: pd.DataFrame) -> pd.DataFrame:
    """Katrai saraksta rindai — likmes no pēdējā skrāpēšanas notikuma, kurā tās iegūtas (arī ja pēc tam bija kļūda)."""
    if rates.empty:
        return rates
    last = rates.groupby(RATE_KEY)["laiks"].transform("max")
    return rates[rates["laiks"] == last]


def num(value) -> str:
    """Skaitlis kā Excel šūnā: 2.75, 1000; tukšs, ja nav."""
    return "" if value is None or pd.isna(value) else f"{float(value):.2f}".rstrip("0").rstrip(".")


def _row_rates(latest: pd.DataFrame, row) -> pd.DataFrame:
    if latest.empty:
        return latest
    return latest[(latest["regcode"] == row["regcode"]) & (latest["segments"] == row["segments"])
                  & (latest["produkts"] == row["produkts"]) & (latest["saite"] == row["url"])]


def last_variant(latest: pd.DataFrame, row) -> str:
    """Skripta PAVEIDS no rindas pēdējām likmēm (tukšs, ja rinda vēl nav skrāpēta)."""
    rr = _row_rates(latest, row)
    return str(rr["paveids"].iloc[0]) if len(rr) else ""


def _tail(row) -> dict:
    return {"Skripts": f"{row['skripts']}.py", "Statuss": row["statuss"], "Laiks": row["laiks"]}


def _sheet_part(sheet: SheetDef, table: pd.DataFrame, sheets: list[SheetDef]) -> list:
    return [(i, r) for i, r in table.iterrows() if sheet.title in row_sheets(r, sheets)]


def ordered_part(sheet: SheetDef, table: pd.DataFrame, sheets: list[SheetDef]) -> list:
    """Lapas rindas tādā secībā kā Excel failā: iestatītā vieta („lapa:N”), pārējās — beigās pēc bankas nosaukuma."""
    def key(item):
        r = item[1]
        pos = parse_lapas(r["lapas"]).get(sheet.title)
        return pos is None, pos or 0, str(r["banka"] or r["regcode"])
    return sorted(_sheet_part(sheet, table, sheets), key=key)


def move_in_sheet(table: pd.DataFrame, sheets: list[SheetDef], title: str, idx, step: int) -> pd.DataFrame:
    """Pārvieto rindu lapā par vienu vietu (step -1 — uz augšu); visām lapas rindām ieraksta vietas 1..n."""
    sheet = next((s for s in sheets if s.title == title), None)
    order = [i for i, _ in ordered_part(sheet, table, sheets)] if sheet else []
    if idx not in order or not 0 <= order.index(idx) + step < len(order):
        raise ValueError("rindu tālāk pārvietot nevar")
    n = order.index(idx)
    order[n], order[n + step] = order[n + step], order[n]
    out = table.copy()
    for pos, i in enumerate(order, start=1):
        positions = parse_lapas(out.at[i, "lapas"])
        positions[title] = pos
        out.at[i, "lapas"] = format_lapas(positions)
    return out


def sheet_view(sheet: SheetDef, table: pd.DataFrame, latest: pd.DataFrame, sheets: list[SheetDef]):
    """Viena Excel lapa: tās kolonnas ar pēdējām likmēm + skripts, statuss; un atsauces (rinda, skripts)."""
    columns = sheet_header(sheet)
    rows = []
    for i, r in ordered_part(sheet, table, sheets):
        rr, bank = _row_rates(latest, r), r["banka"] or r["regcode"]
        if sheet.kind == PRODUCT_SAVINGS:
            # Rindas nosaukums redzams uzreiz pēc saglabāšanas; Excel failā — pēc nākamās skrāpēšanas
            name = str(r.get("nosaukums", "") or "").strip() or (product_title(rr.iloc[0]) if len(rr) else "")
            values = [bank, name, num(rr["likme"].iloc[0] if len(rr) else None)]
        else:
            by_term = {int(t): x for t, x in zip(rr["termiņš_mēn"], rr["likme"]) if not pd.isna(t)} if len(rr) else {}
            values = [bank, *(num(by_term.get(t)) for t in sheet.terms)]
        rows.append((dict(zip(columns, values)) | _tail(r), (i, r["skripts"])))
    df = pd.DataFrame([x[0] for x in rows], columns=columns + TAIL)
    return df, [x[1] for x in rows]


def _not_included(table: pd.DataFrame, sheets: list[SheetDef]) -> list:
    return [(i, r) for i, r in table.iterrows() if not row_sheets(r, sheets)]


def no_excel_view(table: pd.DataFrame, scripts: list[str], sheets: list[SheetDef]):
    """Cilne „Skripti neietekmē rezultātu tabulas”: rindas, kas nav nevienā lapā (visu banku skrāpēšanas notikumā VM tās izlaiž;
    palaiž tikai ar roku), un skripti bez rindām (VM tos nepalaiž)."""
    part = _not_included(table, sheets)
    rows = [({"Banka": r["banka"] or r["regcode"], "Produkts": r["produkts"], "Segments": r["segments"],
              "Valsts": r["valsts"]} | _tail(r), (i, r["skripts"])) for i, r in part]
    used = set(table["skripts"])
    rows += [({"Skripts": f"{n}.py", "Statuss": HELPER if n.endswith("_common") else NO_ROW}, (None, n))
             for n in scripts if n not in used]
    df = pd.DataFrame([x[0] for x in rows], columns=["Banka", "Produkts", "Segments", "Valsts", *TAIL]).fillna("")
    return df, [x[1] for x in rows]


def tab_view(tab: str, table: pd.DataFrame, scripts: list[str], latest: pd.DataFrame, sheets: list[SheetDef]):
    for sheet in sheets:
        if sheet.title == tab:
            return sheet_view(sheet, table, latest, sheets)
    return no_excel_view(table, scripts, sheets)


def error_tabs(table: pd.DataFrame, sheets: list[SheetDef]) -> set[str]:
    """Cilnes, kurās ir vismaz viena rinda ar statusu „kļūda” (cilnes nosaukums tiek iekrāsots sarkans)."""
    failed = table[table["statuss"] == ERROR]
    found = {t for _, r in failed.iterrows() for t in row_sheets(r, sheets)}
    if _not_included(failed, sheets):
        found.add(NO_EXCEL_TAB)
    return found


def filter_rows(df: pd.DataFrame, refs: list, search: str, status: str):
    """Meklēšana (pirmajā kolonnā un skriptā) un statusa filtrs; atsauces tādā pašā secībā."""
    keep = pd.Series(True, index=df.index)
    if search.strip():
        text = df.iloc[:, 0].astype(str) + " " + df["Skripts"]
        keep &= text.str.contains(re.escape(search.strip()), case=False)
    if status:
        keep &= df["Statuss"] == status
    return df[keep].reset_index(drop=True), [ref for ref, k in zip(refs, keep) if k]


def number_columns(df: pd.DataFrame) -> list[int]:
    """Kolonnas ar likmēm — Excel tās līdzina pa labi."""
    text = {BANK_HEADER, "Banka", "Nosaukums", "Valsts", "Produkts", "Segments", *TAIL}
    return [n for n, c in enumerate(df.columns) if c not in text]


def join_sheets(chosen: list[str], sheets: list[SheetDef], old: str = "") -> str:
    """Kolonnas "lapas" vērtība lapu saraksta secībā (nezināmās — beigās), lai izmaiņu nerada secība;
    rindas vietas lapās („lapa:N”) paliek no iepriekšējās vērtības old."""
    known = [s.title for s in sheets if s.title in chosen]
    positions = parse_lapas(old)
    return format_lapas({t: positions.get(t) for t in known + [t for t in dict.fromkeys(chosen) if t not in known]})


def check_sheets(value: str, product: str, sheets: list[SheetDef]) -> str:
    """Rindas Excel lapas: zināmas, atbilst produktam; rezultāts — lapu saraksta secībā, atdalītas ar „;”."""
    chosen = split_sheets(value)
    known = {s.title: s for s in sheets}
    for title in chosen:
        if title not in known:
            raise ValueError(f"lapas „{title}” nav rezultātu tabulu sarakstā")
        if product in PRODUCTS and known[title].kind != product:
            raise ValueError(f"lapa „{title}” ir {known[title].kind} lapa, bet rindas produkts ir {product}")
    return join_sheets(chosen, sheets, value)


def check_cell(column: str, value: str, scripts: list[str]) -> str:
    """Viena lauka pārbaude (izņemot lapas); atgriež normalizētu vērtību vai izraisa ValueError."""
    value = value.strip()
    if column == "segments" and value not in SEGMENTS:
        raise ValueError(f"atļauts: {' vai '.join(SEGMENTS)}")
    if column == "produkts" and value not in PRODUCTS:
        raise ValueError(f"atļauts: {' vai '.join(PRODUCTS)}")
    if column == "valsts":
        value = value.upper()
        if not re.fullmatch(r"[A-Z]{2}", value):
            raise ValueError("divi burti, piem., LV, LT, EE")
    if column == "url" and not value.startswith(("http://", "https://")):
        raise ValueError("saitei jāsākas ar https://")
    if column == "skripts" and value not in scripts:
        raise ValueError(f"VM nav skripta „{value}”; ir: {', '.join(scripts)}")
    if column == "regcode" and not value:
        raise ValueError("LV bankām reģ. nr., ārzemju — valsts kods")
    if column == "nosaukums" and len(value) > MAX_PRODUCT_NAME:
        raise ValueError(f"ne garāks par {MAX_PRODUCT_NAME} zīmēm")
    return value


def clean_values(values: dict, scripts: list[str], sheets: list[SheetDef]) -> dict:
    """Visi formas lauki pārbaudīti; ValueError ar lauka nosaukumu."""
    clean = {}
    for column in BANKS_COLUMNS:
        try:
            if column == "lapas":
                clean[column] = check_sheets(values.get(column, ""), clean.get("produkts", ""), sheets)
            else:
                clean[column] = check_cell(column, values.get(column, ""), scripts)
        except ValueError as e:
            raise ValueError(f"{FIELD_LABELS[column]}: {e}") from e
    return clean


def change_message(bank: str, old: dict | None, new: dict | None, note: str) -> str:
    """Commit apraksts: kura rinda un kas mainīts (lietotāja komentārs — beigās)."""
    row = new or old
    who = f"banks.csv: {bank} ({row['produkts']}, {row['segments']})"
    if old is None:
        text = f"{who} — pievienota rinda"
    elif new is None:
        text = f"{who} — dzēsta rinda"
    else:
        changed = [FIELD_LABELS[c] for c in BANKS_COLUMNS if old.get(c, "") != new.get(c, "")]
        text = f"{who} — mainīts: {', '.join(changed)}"
    return f"{text}; {note.strip()}" if note.strip() else text
