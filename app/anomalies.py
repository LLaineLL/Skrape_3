"""Anomālijas pēdējā Excel failā pret iepriekšējo (cilne „Analītika”): atrod lietotnes kods, MI tās tikai skaidro.

Noteikumi ir vienkārši un vienmēr vienādi (der arī mazākam modelim):
- likme mainījusies vismaz par CHANGE_LIMIT procentpunktiem;
- likme pazudusi (iepriekš bija) vai banka vairs nav tabulā; jauna banka, kolonna vai likme;
- neticama likme (< RATE_MIN vai > RATE_MAX %);
- noguldījumu tabulā garākam termiņam likme par vairāk nekā CURVE_DROP p.p. zemāka nekā īsākam.
"""
import html
from dataclasses import dataclass

import pandas as pd

import excel_data as xd
from bank_rows import num
from scrapers.models import PRODUCT_DEPOSIT

CHANGE_LIMIT = 0.5   # p.p.
CURVE_DROP = 1.0     # p.p.
RATE_MIN, RATE_MAX = 0.0, 10.0
MAX_LINES = 60       # MI kopsavilkumā


@dataclass
class Anomaly:
    sheet: str
    bank: str
    column: str
    kind: str
    text: str


def _cells(data: pd.DataFrame, name: str, sheet: str) -> dict[tuple[str, str], float]:
    part = data[(data["fails"] == name) & (data["lapa"] == sheet) & (data["banka"] != "")]
    return {(r.banka, r.kolonna): r.likme for r in part.itertuples()}


def _sheet(data: pd.DataFrame, name: str, previous: str, sheet: str) -> list[Anomaly]:
    found = []
    cur, prev = _cells(data, name, sheet), _cells(data, previous, sheet)
    cur_banks, prev_banks = {b for b, _ in cur}, {b for b, _ in prev}
    prev_columns = set(xd.sheet_columns(data, previous, sheet))
    for column in xd.sheet_columns(data, name, sheet):
        if column not in prev_columns:
            found.append(Anomaly(sheet, "", column, "jauna kolonna", "jauna kolonna tabulā"))
    for bank in sorted(prev_banks - cur_banks):
        found.append(Anomaly(sheet, bank, "", "pazudusi banka", "bankas vairs nav tabulā"))
    for (bank, column), now in cur.items():
        if bank not in prev_banks:
            if column == next(c for b, c in cur if b == bank):  # vienu reizi katrai bankai
                found.append(Anomaly(sheet, bank, "", "jauna banka", "jauna banka tabulā"))
            continue
        was = prev.get((bank, column))
        if pd.notna(now) and not RATE_MIN <= now <= RATE_MAX:
            found.append(Anomaly(sheet, bank, column, "neticama likme",
                                 f"{num(now)} % (ārpus {num(RATE_MIN)}–{num(RATE_MAX)} %)"))
        if pd.notna(was) and pd.notna(now) and abs(now - was) >= CHANGE_LIMIT - 1e-9:
            found.append(Anomaly(sheet, bank, column, "liela izmaiņa",
                                 f"{num(was)} → {num(now)} ({'+' if now > was else ''}{num(now - was)} p.p.)"))
        elif pd.notna(was) and pd.isna(now):
            found.append(Anomaly(sheet, bank, column, "pazudusi likme", f"likme pazudusi (bija {num(was)})"))
        elif pd.isna(was) and pd.notna(now) and column in prev_columns:
            found.append(Anomaly(sheet, bank, column, "jauna likme", f"jauna likme {num(now)}"))
    return found


def _curve(data: pd.DataFrame, name: str, sheet: str) -> list[Anomaly]:
    """Noguldījumiem: garākam termiņam likme daudz zemāka nekā iepriekšējam (īsākam) termiņam."""
    found = []
    part = data[(data["fails"] == name) & (data["lapa"] == sheet) & (data["banka"] != "") & data["likme"].notna()]
    for bank, group in part.groupby("banka", sort=False):
        group = group.dropna(subset=["termiņš"]).sort_values("termiņš")
        for (_, a), (_, b) in zip(group.iterrows(), group.iloc[1:].iterrows()):
            if a["likme"] - b["likme"] > CURVE_DROP:
                found.append(Anomaly(sheet, bank, b["kolonna"], "termiņu līkne",
                                     f"likme {num(b['likme'])} — par {num(a['likme'] - b['likme'])} p.p. zemāka nekā "
                                     f"{a['kolonna']} ({num(a['likme'])})"))
    return found


def find(data: pd.DataFrame) -> tuple[str, str, list[Anomaly]]:
    """(jaunākais fails, iepriekšējais fails vai "", anomālijas)."""
    names = xd.files(data)
    if not names:
        raise ValueError("VM vēl nav neviena Excel faila (tie rodas pēc veiksmīgas visu banku skrāpēšanas)")
    name, previous = names[0], (names[1] if len(names) > 1 else "")
    found = []
    old_sheets = xd.sheets(data, previous) if previous else []
    for sheet in xd.sheets(data, name):
        if previous and sheet in old_sheets:
            found += _sheet(data, name, previous, sheet)
        elif previous:
            found.append(Anomaly(sheet, "", "", "jauna tabula", "jauna rezultātu tabula (nav ar ko salīdzināt)"))
        if data.loc[(data["fails"] == name) & (data["lapa"] == sheet), "veids"].eq(PRODUCT_DEPOSIT).any():
            found += _curve(data, name, sheet)
    for sheet in old_sheets:
        if sheet not in xd.sheets(data, name):
            found.append(Anomaly(sheet, "", "", "pazudusi tabula", "rezultātu tabulas vairs nav"))
    return name, previous, found


def _line(a: Anomaly) -> str:
    where = ", ".join(x for x in (a.bank, a.column) if x)
    return f"{a.sheet}{' — ' + where if where else ''}: {a.kind} — {a.text}"


def report(data: pd.DataFrame) -> dict | str:
    """MI rīkam: ja anomāliju nav — teksts; ja ir — kartīte ar tabulu un kopsavilkumu."""
    name, previous, found = find(data)
    against = f"{xd.file_date(name)} pret {xd.file_date(previous)}" if previous else xd.file_date(name)
    rules = (f"Pārbaudīts: izmaiņa ≥ {num(CHANGE_LIMIT)} p.p., pazudušas/jaunas likmes un bankas, "
             f"likme ārpus {num(RATE_MIN)}–{num(RATE_MAX)} %, garākam termiņam likme > {num(CURVE_DROP)} p.p. zemāka.")
    if not previous:
        note = "Ir tikai viens Excel fails — izmaiņas nav ar ko salīdzināt; pārbaudītas tikai likmes šajā failā."
        if not found:
            return f"Anomāliju nav ({against}). {note} {rules}"
    elif not found:
        return f"Anomāliju nav ({against}). {rules}"
    lines = [_line(a) for a in found]
    summary = (f"Anomālijas ({against}): {len(found)}.\n" + "\n".join(lines[:MAX_LINES])
               + (f"\n… un vēl {len(lines) - MAX_LINES}" if len(lines) > MAX_LINES else "") + f"\n{rules}")
    rows = "".join(f"<tr><td>{html.escape(a.sheet)}</td><td>{html.escape(a.bank)}</td><td>{html.escape(a.column)}</td>"
                   f"<td>{html.escape(a.kind)}</td><td>{html.escape(a.text)}</td></tr>" for a in found)
    table = ('<div class="result-table-wrap"><table class="result-table"><thead><tr><th>Rezultātu tabula</th>'
             "<th>Banka</th><th>Kolonna</th><th>Anomālija</th><th>Apraksts</th></tr></thead>"
             f"<tbody>{rows}</tbody></table></div>")
    return {"title": f"Anomālijas — {against}", "html": table, "summary": summary}
