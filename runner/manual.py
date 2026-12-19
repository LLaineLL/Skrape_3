"""Manuāli ievadītās likmes rindām, kuru bankas lapā traucē robotu pārbaude (config/manualas_likmes.csv).

Rinda ir „manuāla”, ja šajā failā ir tās likmes: VM tās skriptu nepalaiž, bet ņem likmes no faila
(statuss „Traucē robots”). Visu banku skrāpēšanas notikumā likmēm jābūt ievadītām pēc iepriekšējā
visu banku skrāpēšanas notikuma vai tajā pašā dienā — citādi tā ir kļūda un Excel netiek veidots.
Kad rindai atkal izdodas skripts (tests + apstiprinājums lietotnē), tās likmes no faila tiek izņemtas.
"""
import csv
import io
from datetime import date, datetime
from pathlib import Path

from scrapers.base import ScrapeError, validate_rates
from scrapers.models import CURRENCY, BankEntry, Rate

MANUAL_FILE = "config/manualas_likmes.csv"
LAST_FULL_FILE = "data/pedeja_visu_banku_skrapesana.txt"
KEY = ["regcode", "url", "segments", "produkts", "skripts"]  # tā pati atslēga kā rindas statusam
COLUMNS = KEY + ["paveids", "termins_men", "likme", "min_summa", "ievadits", "ievadija"]
TIME_FORMAT = "%Y-%m-%d %H:%M"
ENTER_HINT = "sadaļā „Veikt izmaiņas” → „Skripti un banku saraksts” rindas poga „Ievadīt likmes”"

Groups = dict[tuple, list[dict]]  # rindas atslēga → tās likmju rindas failā


def entry_key(e: BankEntry) -> tuple:
    return (e.regcode, e.url, e.segment, e.product, e.script)


def parse_manual(text: str) -> Groups:
    text = text.lstrip("﻿")
    if not text.strip():
        return {}
    reader = csv.DictReader(io.StringIO(text))
    if reader.fieldnames != COLUMNS:
        raise ValueError(f"{MANUAL_FILE}: kolonnas {reader.fieldnames}, gaidītas {COLUMNS}")
    groups: Groups = {}
    for row in reader:
        row = {c: (row.get(c) or "").strip() for c in COLUMNS}
        groups.setdefault(tuple(row[c] for c in KEY), []).append(row)
    return groups


def manual_csv(groups: Groups) -> str:
    out = io.StringIO()
    writer = csv.DictWriter(out, fieldnames=COLUMNS, lineterminator="\n")
    writer.writeheader()
    for lines in groups.values():
        writer.writerows({c: line.get(c, "") for c in COLUMNS} for line in lines)
    return out.getvalue()


def read_manual(base: Path) -> Groups:
    path = Path(base) / MANUAL_FILE
    return parse_manual(path.read_text(encoding="utf-8-sig")) if path.exists() else {}


def entered_at(lines: list[dict]) -> datetime:
    return min(datetime.strptime(line["ievadits"], TIME_FORMAT) for line in lines)


def to_rates(entry: BankEntry, lines: list[dict]) -> list[Rate]:
    """Faila rindas → likmes tādā pašā formātā kā no skripta."""
    return [Rate(entry.regcode, entry.country, entry.segment, entry.product, line["paveids"], CURRENCY,
                 int(line["termins_men"]) if line["termins_men"] else None, float(line["likme"]), entry.url,
                 float(line["min_summa"]) if line["min_summa"] else None)
            for line in lines]


def entered_note(lines: list[dict]) -> str:
    """„ievadītas manuāli 2026-12-16 17:05 (Anna)” — kopsavilkumam un e-pastam."""
    who = ", ".join(dict.fromkeys(line["ievadija"] for line in lines if line.get("ievadija")))
    return f"ievadītas manuāli {entered_at(lines):%Y-%m-%d %H:%M}" + (f" ({who})" if who else "")


def manual_result(entry: BankEntry, lines: list[dict], since: datetime | None,
                  today: date | None = None) -> tuple[list[Rate], str | None]:
    """(likmes, kļūda). Visu banku skrāpēšanai: since — iepriekšējā visu banku skrāpēšana, today — šīs datums.

    Likmes der, ja ievadītas pēc iepriekšējās visu banku skrāpēšanas vai šīs skrāpēšanas dienā
    (tad visas bankas tajā pašā dienā var palaist vairākas reizes).
    """
    try:
        when = entered_at(lines)
        if since and when <= since and when.date() != today:
            return [], (f"Traucē robots: manuāli ievadītās likmes ({when:%Y-%m-%d %H:%M}) ir vecākas par iepriekšējo "
                        f"visu banku skrāpēšanu ({since:%Y-%m-%d %H:%M}) — ievadi likmes no jauna ({ENTER_HINT})")
        rates = to_rates(entry, lines)
        validate_rates(rates, entry, lines[0]["paveids"])
    except (ValueError, ScrapeError) as e:
        return [], f"Manuāli ievadītās likmes nav derīgas: {e}"
    return rates, None


def last_full_run(base: Path) -> datetime | None:
    path = Path(base) / LAST_FULL_FILE
    try:
        return datetime.strptime(path.read_text(encoding="utf-8").strip(), TIME_FORMAT)
    except (FileNotFoundError, ValueError):
        return None


def save_full_run(base: Path, started: datetime) -> None:
    path = Path(base) / LAST_FULL_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"{started:{TIME_FORMAT}}\n", encoding="utf-8")
