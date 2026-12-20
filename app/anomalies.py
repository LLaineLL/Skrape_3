"""Anomālijas pēdējā Excel failā pret iepriekšējo (cilne „Analītika”): atrod lietotnes kods, MI tās tikai skaidro.

Noteikumi ir vienkārši un vienmēr vienādi (der arī mazākam modelim):
- likme mainījusies vismaz par CHANGE_LIMIT procentpunktiem;
- likme pazudusi (iepriekš bija); jauna kolonna vai likme;
- neticama likme (< RATE_MIN vai > RATE_MAX %);
- noguldījumu tabulā garākam termiņam likme par vairāk nekā CURVE_DROP p.p. zemāka nekā īsākam.
Jauni produkti (tabulas rindas) un produkti, kuru vairs nav, nav anomālijas — tie ir atsevišķā sarakstā.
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
NEW_PRODUCT, GONE_PRODUCT = "jauns produkts", "produkta vairs nav"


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


def _products(data: pd.DataFrame, name: str, previous: str, sheet: str) -> list[Anomaly]:
    """Produkti (tabulas rindas), kas parādījušies vai kuru vairs nav, — nav anomālijas, tikai saraksts."""
    cur = dict.fromkeys(b for b, _ in _cells(data, name, sheet))
    prev = dict.fromkeys(b for b, _ in _cells(data, previous, sheet))
    return ([Anomaly(sheet, b, "", NEW_PRODUCT, "") for b in cur if b not in prev]
            + [Anomaly(sheet, b, "", GONE_PRODUCT, "") for b in prev if b not in cur])


def _sheet(data: pd.DataFrame, name: str, previous: str, sheet: str) -> list[Anomaly]:
    found = []
    cur, prev = _cells(data, name, sheet), _cells(data, previous, sheet)
    prev_banks = {b for b, _ in prev}
    prev_columns = set(xd.sheet_columns(data, previous, sheet))
    for column in xd.sheet_columns(data, name, sheet):
        if column not in prev_columns:
            found.append(Anomaly(sheet, "", column, "jauna kolonna", "jauna kolonna tabulā"))
    for (bank, column), now in cur.items():
        if bank not in prev_banks:  # jauns produkts — sarakstā „Produktu izmaiņas”, ne anomālija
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


def find(data: pd.DataFrame) -> tuple[str, str, list[Anomaly], list[Anomaly]]:
    """(jaunākais fails, iepriekšējais fails vai "", anomālijas, produktu izmaiņas)."""
    names = xd.files(data)
    if not names:
        raise ValueError("VM vēl nav neviena Excel faila (tie rodas pēc veiksmīgas visu banku skrāpēšanas)")
    name, previous = names[0], (names[1] if len(names) > 1 else "")
    found, products = [], []
    old_sheets = xd.sheets(data, previous) if previous else []
    for sheet in xd.sheets(data, name):
        if previous and sheet in old_sheets:
            found += _sheet(data, name, previous, sheet)
            products += _products(data, name, previous, sheet)
        elif previous:
            found.append(Anomaly(sheet, "", "", "jauna tabula", "jauna rezultātu tabula (nav ar ko salīdzināt)"))
        if data.loc[(data["fails"] == name) & (data["lapa"] == sheet), "veids"].eq(PRODUCT_DEPOSIT).any():
            found += _curve(data, name, sheet)
    for sheet in old_sheets:
        if sheet not in xd.sheets(data, name):
            found.append(Anomaly(sheet, "", "", "pazudusi tabula", "rezultātu tabulas vairs nav"))
    return name, previous, found, products


def _line(a: Anomaly) -> str:
    where = ", ".join(x for x in (a.bank, a.column) if x)
    return f"{a.sheet}{' — ' + where if where else ''}: {a.kind}" + (f" — {a.text}" if a.text else "")


def _lines(items: list[Anomaly]) -> str:
    lines = [_line(a) for a in items]
    return "\n".join(lines[:MAX_LINES]) + (f"\n… un vēl {len(lines) - MAX_LINES}" if len(lines) > MAX_LINES else "")


def _table(headers: list[str], rows: list[list[str]]) -> str:
    head = "".join(f"<th>{h}</th>" for h in headers)
    body = "".join("<tr>" + "".join(f"<td>{html.escape(c)}</td>" for c in row) + "</tr>" for row in rows)
    return (f'<div class="result-table-wrap"><table class="result-table"><thead><tr>{head}</tr></thead>'
            f"<tbody>{body}</tbody></table></div>")


def report(data: pd.DataFrame) -> dict | str:
    """MI rīkam: ja nav ne anomāliju, ne produktu izmaiņu — teksts; citādi kartīte ar tabulām un kopsavilkumu."""
    name, previous, found, products = find(data)
    against = f"{xd.file_date(name)} pret {xd.file_date(previous)}" if previous else xd.file_date(name)
    rules = (f"Pārbaudīts: izmaiņa ≥ {num(CHANGE_LIMIT)} p.p., pazudušas/jaunas likmes, "
             f"likme ārpus {num(RATE_MIN)}–{num(RATE_MAX)} %, garākam termiņam likme > {num(CURVE_DROP)} p.p. zemāka. "
             "Jauni produkti un produkti, kuru vairs nav, nav anomālijas — tie ir sarakstā „Produktu izmaiņas”.")
    if not previous:
        note = "Ir tikai viens Excel fails — izmaiņas nav ar ko salīdzināt; pārbaudītas tikai likmes šajā failā."
        if not found:
            return f"Anomāliju nav ({against}). {note} {rules}"
    elif not found and not products:
        return f"Anomāliju nav, produkti nav mainījušies ({against}). {rules}"
    summary = (f"Anomālijas ({against}): {len(found)}.\n" + _lines(found) if found
               else f"Anomāliju nav ({against}).")
    if products:
        summary += f"\nProduktu izmaiņas (nav anomālijas): {len(products)}.\n" + _lines(products)
    parts = []
    if found:
        parts.append(_table(["Rezultātu tabula", "Banka", "Kolonna", "Anomālija", "Apraksts"],
                            [[a.sheet, a.bank, a.column, a.kind, a.text] for a in found]))
    else:
        parts.append("<p>Anomāliju nav.</p>")
    if products:
        parts.append("<h6 class=\"mt-3\">Produktu izmaiņas pret iepriekšējo failu (nav anomālijas)</h6>"
                     + _table(["Rezultātu tabula", "Produkts (banka)", "Izmaiņa"],
                              [[a.sheet, a.bank, a.kind] for a in products]))
    title = f"Anomālijas — {against}" if found else f"Produktu izmaiņas — {against}"
    return {"title": title, "html": "".join(parts), "summary": f"{summary}\n{rules}"}
