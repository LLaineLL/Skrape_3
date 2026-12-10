"""Rezultātu analītika (16.): tabulas ar iekrāsotām izmaiņām un Plotly grafiki — tikai no Excel failu datiem.

Katra funkcija atgriež {"title", "html", "summary"}: html — lietotnei, summary — īss teksts MI (skaitļi no
datiem, lai MI tos neizdomā). Nepareizs parametrs → ValueError ar derīgajām vērtībām (MI var izlabot).
"""
import html

import pandas as pd
import plotly.graph_objects as go

import excel_data as xd
from bank_rows import num
from runner.export import BANK_HEADER
from scrapers.models import PRODUCT_DEPOSIT

MAX_BANKS = 15  # vairāk līniju grafikā vairs nav salasāmas


def _esc(value) -> str:
    return html.escape("" if value is None or (isinstance(value, float) and pd.isna(value)) else str(value))


def table_html(table: pd.DataFrame, changed: pd.DataFrame) -> str:
    """Excel stila tabula; šūna gaiši sarkana, ja likme mainījusies pret salīdzināmo failu (virs peles — bija)."""
    marks = {(r.banka, r.kolonna): r.bija for r in changed.itertuples()}
    head = "".join(f"<th>{_esc(c)}</th>" for c in table.columns)
    rows = []
    for _, row in table.iterrows():
        cells = []
        for column in table.columns:
            value = row[column]
            if column in (BANK_HEADER, xd.NAME_COLUMN):
                cells.append(f"<td>{_esc(value)}</td>")
            elif (row[BANK_HEADER], column) in marks:
                old = marks[(row[BANK_HEADER], column)]
                tip = "jauna likme" if pd.isna(old) else f"bija {num(old)}"
                cells.append(f'<td class="num changed" title="{tip}">{num(value)}</td>')
            else:
                cells.append(f'<td class="num">{num(value)}</td>')
        rows.append(f"<tr>{''.join(cells)}</tr>")
    body = "".join(rows) or f'<tr><td colspan="{len(table.columns)}" class="status-muted">Lapā nav banku.</td></tr>'
    return (f'<div class="result-table-wrap"><table class="result-table"><thead><tr>{head}</tr></thead>'
            f"<tbody>{body}</tbody></table></div>")


def changes_text(changed: pd.DataFrame) -> str:
    return "; ".join(f"{r.banka}, {r.kolonna}: " + ("jauna " if pd.isna(r.bija) else f"{num(r.bija)} → ") + num(r.tagad)
                     for r in changed.itertuples())


# ---------- Parametru pārbaude (kļūdas teksts der arī MI) ----------

def resolve_file(data: pd.DataFrame, date: str = "") -> str:
    """„2026-12-07” vai faila nosaukums → faila nosaukums; tukšs — jaunākais."""
    names = xd.files(data)
    if not names:
        raise ValueError("VM vēl nav neviena Excel faila (tie rodas pēc veiksmīgas visu banku skrāpēšanas)")
    date = (date or "").strip()
    if not date:
        return names[0]
    for name in names:
        if date in (name, xd.file_date(name)):
            return name
    raise ValueError(f"Nav Excel faila ar datumu „{date}”. Ir: {', '.join(xd.file_date(n) for n in names)}")


def check_sheet(data: pd.DataFrame, sheet: str) -> str:
    known = list(dict.fromkeys(data["lapa"]))
    for title in known:
        if title.casefold() == sheet.strip().casefold():
            return title
    raise ValueError(f"Nav rezultātu tabulas „{sheet}”. Ir: {'; '.join(known)}")


def check_column(data: pd.DataFrame, sheet: str, column: str) -> str:
    known = list(dict.fromkeys(data.loc[data["lapa"] == sheet, "kolonna"]))
    wanted = column.strip().casefold()
    for c in known:  # „12” vai „12 months” — abi der
        if wanted in (c.casefold(), str(xd.term_of(c))):
            return c
    raise ValueError(f"Tabulā „{sheet}” nav kolonnas „{column}”. Ir: {'; '.join(known)}")


def pick_banks(part: pd.DataFrame, banks: str) -> pd.DataFrame:
    """banks — nosaukumu daļas, atdalītas ar „;” (piem., „SEB; Citadele”); tukšs — visas bankas."""
    wanted = [b.strip().casefold() for b in (banks or "").split(";") if b.strip()]
    if not wanted:
        return part
    mask = part["banka"].str.casefold().apply(lambda name: any(w in name for w in wanted))
    if not mask.any():
        raise ValueError(f"Bankas „{banks}” nav atrastas. Ir: {'; '.join(sorted(part['banka'].unique()))}")
    return part[mask]


# ---------- Tabula un grafiki ----------

def result_table(data: pd.DataFrame, sheet: str, date: str = "", compare_to: str = "") -> dict:
    """Rezultātu tabula; salīdzina ar compare_to (tukšs — iepriekšējo failu pirms date)."""
    sheet, name = check_sheet(data, sheet), resolve_file(data, date)
    names = xd.files(data)
    previous = resolve_file(data, compare_to) if compare_to else next(iter(names[names.index(name) + 1:]), None)
    table, changed = xd.wide(data, name, sheet), xd.compare(data, name, previous, sheet)
    against = f" pret {xd.file_date(previous)}" if previous else ""
    summary = (f"Tabula „{sheet}”, {xd.file_date(name)}{against}:\n{table.to_csv(index=False)}"
               f"Izmaiņas: {changes_text(changed) or 'nav'}")
    return {"title": f"{sheet} — {xd.file_date(name)}{against}", "html": table_html(table, changed),
            "summary": summary}


def _fig_html(fig: go.Figure, y_title: str = "Likme, %") -> str:
    fig.update_layout(height=380, margin=dict(l=40, r=20, t=30, b=40), yaxis_title=y_title,
                      template="plotly_white", legend=dict(orientation="h", y=-0.2))
    return fig.to_html(full_html=False, include_plotlyjs=False, config={"displaylogo": False})


def chart_history(data: pd.DataFrame, sheet: str, column: str, banks: str = "") -> dict:
    """Likmju vēsture pa Excel failiem: viena līnija katrai bankai."""
    sheet = check_sheet(data, sheet)
    column = check_column(data, sheet, column)
    part = pick_banks(data[(data["lapa"] == sheet) & (data["kolonna"] == column) & data["likme"].notna()], banks)
    fig, lines = go.Figure(), []
    for bank, line in list(part.sort_values("datums").groupby("banka"))[:MAX_BANKS]:
        fig.add_trace(go.Scatter(x=line["datums"], y=line["likme"], mode="lines+markers", name=bank))
        lines.append(f"{bank}: " + ", ".join(f"{d} {num(v)}" for d, v in zip(line["datums"], line["likme"])))
    fig.update_xaxes(type="category", title="Excel faila datums")
    return {"title": f"Likmju vēsture — {sheet}, {column}", "html": _fig_html(fig),
            "summary": "\n".join(lines) or "Nav datu"}


def chart_banks(data: pd.DataFrame, sheet: str, column: str, date: str = "") -> dict:
    """Banku salīdzinājums vienā Excel failā (stabiņi, lielākā likme pirmā)."""
    sheet, name = check_sheet(data, sheet), resolve_file(data, date)
    column = check_column(data, sheet, column)
    part = data[(data["fails"] == name) & (data["lapa"] == sheet) & (data["kolonna"] == column)
                & data["likme"].notna()].sort_values("likme", ascending=False)
    fig = go.Figure(go.Bar(x=part["banka"], y=part["likme"], text=[num(v) for v in part["likme"]],
                           textposition="outside", marker_color="#217346"))
    summary = "; ".join(f"{b} {num(v)}" for b, v in zip(part["banka"], part["likme"]))
    if not part.empty:
        summary += f". Vidēji {num(part['likme'].mean())}"
    return {"title": f"Banku salīdzinājums — {sheet}, {column}, {xd.file_date(name)}", "html": _fig_html(fig),
            "summary": summary or "Nav datu"}


def chart_terms(data: pd.DataFrame, sheet: str, banks: str = "", date: str = "") -> dict:
    """Termiņu līkne (likme pret termiņu) noguldījumu tabulai: viena līnija katrai bankai."""
    sheet, name = check_sheet(data, sheet), resolve_file(data, date)
    part = data[(data["fails"] == name) & (data["lapa"] == sheet) & data["likme"].notna()]
    if not part.empty and part["veids"].iloc[0] != PRODUCT_DEPOSIT:
        raise ValueError(f"„{sheet}” ir krājkontu tabula — termiņu līkne der tikai noguldījumu tabulām")
    part = pick_banks(part, banks)
    fig, lines = go.Figure(), []
    for bank, line in list(part.sort_values("termiņš").groupby("banka"))[:MAX_BANKS]:
        fig.add_trace(go.Scatter(x=line["termiņš"].astype(int), y=line["likme"], mode="lines+markers", name=bank))
        lines.append(f"{bank}: " + ", ".join(f"{t} mēn. {num(v)}" for t, v in zip(line["termiņš"], line["likme"])))
    fig.update_xaxes(title="Termiņš, mēneši")
    return {"title": f"Termiņu līkne — {sheet}, {xd.file_date(name)}", "html": _fig_html(fig),
            "summary": "\n".join(lines) or "Nav datu"}
