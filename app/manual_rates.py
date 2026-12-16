"""Manuāli ievadītās likmes (bankas lapā traucē robotu pārbaude): datu loģika bez Shiny, lai to var testēt.

Fails config/manualas_likmes.csv (formāts — runner/manual.py). Rinda ir „manuāla”, ja failā ir tās likmes.
"""
import re
from datetime import datetime

import pandas as pd

from runner.export import term_label
from runner.manual import KEY, TIME_FORMAT, Groups
from runner.sheets import SheetDef
from scrapers.base import ScrapeError, validate_rates
from scrapers.models import CURRENCY, PRODUCT_DEPOSIT, BankEntry, Rate

DEFAULT_TERMS = (1, 3, 6, 9, 12, 18, 24, 36, 48, 60)  # ja rinda nav nevienā noguldījumu lapā


def row_key(row) -> tuple:
    """Banku saraksta rinda (kolonna url) → atslēga failā."""
    return tuple(str(row[c]) for c in KEY)


def terms_for(row, sheets: list[SheetDef]) -> list[int]:
    """Termiņu lauki formā: rindas noguldījumu lapu termiņi (visu lapu kopā); citādi — parastie termiņi."""
    chosen = {t.partition(":")[0].strip() for t in str(row["lapas"]).split(";")}
    terms = {t for s in sheets if s.title in chosen and s.kind == PRODUCT_DEPOSIT for t in s.terms}
    return sorted(terms) or list(DEFAULT_TERMS)


def parse_number(text) -> float | None:
    """„2,75”, „2.75 %”, „1 000” → skaitlis; tukšs → None; citādi ValueError."""
    text = re.sub(r"[\s%€]|EUR", "", str(text or "")).replace(",", ".")
    if not text:
        return None
    try:
        return float(text)
    except ValueError:
        raise ValueError(f"„{text}” nav skaitlis") from None


def parse_rates_text(text: str, product: str) -> dict[int | None, float]:
    """MI rīkam: „1: 2.5; 3: 2,75” (noguldījums, termiņš mēnešos: likme) vai „2.5” (krājkonts)."""
    if product != PRODUCT_DEPOSIT:
        value = parse_number(text)
        if value is None:
            raise ValueError("krājkontam vajag vienu likmi, piem., 2.5")
        return {None: value}
    rates = {}
    for part in re.split(r"[;\n]", text):
        if not part.strip():
            continue
        term, sep, value = part.partition(":")
        if not sep or not term.strip().isdigit():
            raise ValueError(f"„{part.strip()}” — vajag „termiņš mēnešos: likme”, piem., 12: 2.75")
        rates[int(term)] = parse_number(value)
    return {t: v for t, v in rates.items() if v is not None}


def entry_of(row) -> BankEntry:
    return BankEntry(str(row["regcode"]), str(row["url"]), str(row["segments"]), str(row["valsts"]),
                     str(row["produkts"]), str(row["skripts"]))


def build_rates(row, variant: str, rates: dict[int | None, float], min_amount: float | None) -> list[Rate]:
    """Pārbaudītas likmes (tie paši noteikumi kā skriptam, DATU_FORMATS.md); kļūda — ValueError."""
    variant = variant.strip()
    if not variant:
        raise ValueError("ievadi paveidu (produkta nosaukumu)")
    entry = entry_of(row)
    found = [Rate(entry.regcode, entry.country, entry.segment, entry.product, variant, CURRENCY, term, rate,
                  entry.url, min_amount) for term, rate in sorted(rates.items(), key=lambda x: x[0] or 0)]
    try:
        validate_rates(found, entry, variant)
    except ScrapeError as e:
        raise ValueError(str(e)) from None
    return found


def to_lines(row, found: list[Rate], user: str, now: datetime) -> list[dict]:
    key = dict(zip(KEY, row_key(row)))
    return [key | {"paveids": r.variant, "termins_men": "" if r.term_months is None else str(r.term_months),
                   "likme": f"{r.rate:g}", "min_summa": "" if r.min_amount is None else f"{r.min_amount:g}",
                   "ievadits": f"{now:{TIME_FORMAT}}", "ievadija": user} for r in found]


def replace(groups: Groups, old_key: tuple, new_key: tuple | None = None, lines: list[dict] | None = None) -> Groups:
    """Jauns failu saturs: rindas likmes aizvietotas (lines), pārceltas uz new_key vai dzēstas (abi None)."""
    out = {k: v for k, v in groups.items() if k != old_key}
    if lines is not None:
        out[new_key or old_key] = lines
    elif new_key is not None and old_key in groups:
        out[new_key] = [line | dict(zip(KEY, new_key)) for line in groups[old_key]]
    return out


def preview(found: list[Rate]) -> pd.DataFrame:
    """Apskatei pirms nosūtīšanas: termiņš kā rezultātu tabulas kolonna, skaitļi bez liekām nullēm."""
    def num(x):
        return "" if x is None else f"{x:g}"
    return pd.DataFrame([{"Termiņš": "" if r.term_months is None else term_label(r.term_months),
                          "Likme, %": num(r.rate), "Min. summa, EUR": num(r.min_amount), "Paveids": r.variant}
                         for r in found], columns=["Termiņš", "Likme, %", "Min. summa, EUR", "Paveids"])


def start_values(lines: list[dict]) -> tuple[str, dict[int | None, float], float | None]:
    """Formas sākuma vērtības no iepriekš ievadītajām likmēm: (paveids, likmes, min. summa)."""
    if not lines:
        return "", {}, None
    rates = {int(x["termins_men"]) if x["termins_men"] else None: float(x["likme"]) for x in lines}
    amounts = [float(x["min_summa"]) for x in lines if x["min_summa"]]
    return lines[0]["paveids"], rates, min(amounts) if amounts else None


def latest_values(latest: pd.DataFrame, row) -> tuple[str, dict[int | None, float], float | None]:
    """Sākuma vērtības no rindas pēdējām noskrāpētajām likmēm (ja manuāli vēl nav ievadītas)."""
    if latest.empty:
        return "", {}, None
    rr = latest[(latest["regcode"] == row["regcode"]) & (latest["segments"] == row["segments"])
                & (latest["produkts"] == row["produkts"]) & (latest["saite"] == row["url"])]
    if rr.empty:
        return "", {}, None
    rates = {None if pd.isna(t) else int(t): float(x) for t, x in zip(rr["termiņš_mēn"], rr["likme"])}
    amounts = pd.to_numeric(rr["min_summa"], errors="coerce").dropna()
    return str(rr["paveids"].iloc[0]), rates, float(amounts.min()) if len(amounts) else None
