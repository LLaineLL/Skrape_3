"""Analītikas dati: tikai izveidotie Excel faili VM (output/likmes_GGGG-MM-DD.xlsx) — oficiālie rezultāti.

Excel lapas tiek pārvērstas „garajā” tabulā: viena rinda = viena šūna (fails, lapa, banka, kolonna, likme).
Vienas bankas palaišanas (bez Excel) un vēstures CSV šeit netiek izmantoti.
"""
import io
import re

import pandas as pd
from openpyxl import load_workbook

from runner.export import BANK_HEADER, SAVINGS_HEADER
from runner.sheets import INFO_TITLE
from scrapers.models import PRODUCT_DEPOSIT, PRODUCT_SAVINGS

COLUMNS = ["datums", "fails", "lapa", "veids", "banka", "nosaukums", "kolonna", "termiņš", "likme"]
RATE_COLUMN = SAVINGS_HEADER[2]   # krājkontu lapās „Procentu likme”
NAME_COLUMN = SAVINGS_HEADER[1]   # krājkontu lapās „Nosaukums”
FILE_RE = re.compile(r"likmes_(\d{4}-\d{2}-\d{2})\.xlsx")
_cache: dict[str, pd.DataFrame] = {}  # Excel faili nemainās (izņemot jaunāko — to lasa vienmēr no jauna)


def file_date(name: str) -> str:
    m = FILE_RE.fullmatch(name)
    return m.group(1) if m else name


def term_of(label: str) -> int | None:
    """„1 month” → 1, „12 months” → 12; citām kolonnām None."""
    m = re.fullmatch(r"(\d+) months?", str(label).strip())
    return int(m.group(1)) if m else None


def read_workbook(data: bytes, name: str) -> pd.DataFrame:
    """Viena Excel faila likmju lapas (bez „Info”) garajā tabulā; tukšas šūnas — likme NaN (kolonna eksistē)."""
    wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    rows = []
    for ws in wb.worksheets:
        if ws.title == INFO_TITLE:
            continue
        values = list(ws.iter_rows(values_only=True))
        header = [str(h) if h is not None else "" for h in values[0]] if values else []
        if not header or header[0] != BANK_HEADER:
            continue  # ne likmju lapa
        savings = header[1:3] == SAVINGS_HEADER[1:]
        base = {"datums": file_date(name), "fails": name, "lapa": ws.title,
                "veids": PRODUCT_SAVINGS if savings else PRODUCT_DEPOSIT}
        if len(values) == 1:  # lapa bez bankām — tikai kolonnas (lai lapa redzama analītikā)
            rows += [base | {"banka": "", "nosaukums": "", "kolonna": c, "termiņš": term_of(c), "likme": None}
                     for c in (header[2:3] if savings else header[1:])]
        seen: dict[str, int] = {}
        for r in values[1:]:
            if not r or not r[0]:
                continue
            # bankai lapā var būt vairākas rindas (dažādi skripti) — nosaukumu padara unikālu
            bank = str(r[0])
            seen[bank] = seen.get(bank, 0) + 1
            if seen[bank] > 1:
                bank = f"{bank} — {r[1]}" if savings and r[1] else f"{bank} ({seen[bank]}.)"
            if savings:
                rows.append(base | {"banka": bank, "nosaukums": str(r[1] or ""), "kolonna": RATE_COLUMN,
                                    "termiņš": None, "likme": r[2]})
            else:
                rows += [base | {"banka": bank, "nosaukums": "", "kolonna": c, "termiņš": term_of(c),
                                 "likme": v} for c, v in zip(header[1:], r[1:])]
    wb.close()
    df = pd.DataFrame(rows, columns=COLUMNS)
    df["likme"] = pd.to_numeric(df["likme"], errors="coerce")
    df["termiņš"] = df["termiņš"].astype("Int64")
    return df


def load_results(vm) -> pd.DataFrame:
    """Visi Excel faili (vecākais pirmais). Jaunāko lasa vienmēr no jauna: tās pašas dienas palaidiens to pārraksta.
    vm — jebkas ar listdir() un read_many(): SSH klients lietotnē vai lokālā mape MCP serverī VM."""
    names = sorted(n for n in vm.listdir("output") if FILE_RE.fullmatch(n))
    wanted = [f"output/{n}" for i, n in enumerate(names) if n not in _cache or i == len(names) - 1]
    for rel, data in vm.read_many(wanted).items():  # vienā komandā, nevis katrs fails atsevišķi
        name = rel.rsplit("/", 1)[1]
        _cache[name] = read_workbook(data, name)
    frames = [_cache[n] for n in names if n in _cache]
    return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame(columns=COLUMNS)


def files(data: pd.DataFrame) -> list[str]:
    """Excel failu nosaukumi, jaunākais pirmais."""
    return sorted(data["fails"].unique(), reverse=True)


def overview(data: pd.DataFrame) -> str:
    """Excel failu datumi un katras rezultātu tabulas veids, kolonnas un bankas (jaunākajā failā)."""
    names = files(data)
    if not names:
        return "VM vēl nav neviena Excel faila."
    lines = [f"Excel faili (jaunākais pirmais): {', '.join(file_date(n) for n in names)}"]
    for sheet in sheets(data, names[0]):
        part = data[(data["fails"] == names[0]) & (data["lapa"] == sheet)]
        banks = sorted(b for b in part["banka"].unique() if b)
        lines.append(f"- „{sheet}” ({part['veids'].iloc[0]}); kolonnas: "
                     f"{'; '.join(sheet_columns(data, names[0], sheet))}; bankas: {'; '.join(banks) or 'nav'}")
    return "\n".join(lines)


def sheets(data: pd.DataFrame, name: str) -> list[str]:
    """Faila lapas tādā secībā kā Excel failā."""
    return list(dict.fromkeys(data.loc[data["fails"] == name, "lapa"]))


def sheet_columns(data: pd.DataFrame, name: str, sheet: str) -> list[str]:
    part = data[(data["fails"] == name) & (data["lapa"] == sheet)]
    return list(dict.fromkeys(part["kolonna"]))


def wide(data: pd.DataFrame, name: str, sheet: str) -> pd.DataFrame:
    """Lapa kā Excel failā: KREDITIESTADE, (Nosaukums), likmju kolonnas; rindas tādā secībā kā failā
    (to nosaka lietotājs ar ▲/▼ sadaļā „Veikt izmaiņas” → „Banku produkti”)."""
    part = data[(data["fails"] == name) & (data["lapa"] == sheet) & (data["banka"] != "")]
    columns = sheet_columns(data, name, sheet)
    savings = not part.empty and part["veids"].iloc[0] == PRODUCT_SAVINGS
    head = [BANK_HEADER, NAME_COLUMN] if savings else [BANK_HEADER]
    if part.empty:
        return pd.DataFrame(columns=head + columns)
    order = list(dict.fromkeys(part["banka"]))  # rindu secība failā (pivot_table tās sakārto alfabētiski)
    table = part.pivot_table(index="banka", columns="kolonna", values="likme", aggfunc="first", dropna=False)
    table = table.reindex(index=order, columns=columns).rename_axis("banka").reset_index()
    table = table.rename(columns={"banka": BANK_HEADER})
    if savings:
        names = part.drop_duplicates("banka").set_index("banka")["nosaukums"]
        table.insert(1, NAME_COLUMN, table[BANK_HEADER].map(names).fillna(""))
    return table.reset_index(drop=True)


def compare(data: pd.DataFrame, name: str, previous: str | None, sheet: str) -> pd.DataFrame:
    """Lapas šūnas, kas atšķiras no iepriekšējā faila: banka, kolonna, bija, tagad (jauna likme — bija tukšs)."""
    out = pd.DataFrame(columns=["banka", "kolonna", "bija", "tagad"])
    if not previous:
        return out
    key = ["banka", "kolonna"]
    now = data[(data["fails"] == name) & (data["lapa"] == sheet) & data["likme"].notna()][key + ["likme"]]
    old = data[(data["fails"] == previous) & (data["lapa"] == sheet) & data["likme"].notna()][key + ["likme"]]
    merged = now.merge(old, on=key, how="left", suffixes=("", "_bija"))
    changed = merged[merged["likme_bija"].isna() | ((merged["likme"] - merged["likme_bija"]).abs() > 1e-9)]
    if changed.empty:
        return out
    return changed.rename(columns={"likme": "tagad", "likme_bija": "bija"})[out.columns].reset_index(drop=True)
