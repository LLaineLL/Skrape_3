"""Kopējā skrāpēšanas loģika: sesija, parsēšana, banku saraksts, rezultāta pārbaude.

Bankas skripti izmanto tikai šīs funkcijas, lai loģika nebūtu dublēta katrā skriptā.
"""
import csv
import importlib
import io
import re
import time
from pathlib import Path
from types import ModuleType

import httpx

from .models import (CURRENCY, PRODUCT_DEPOSIT, PRODUCT_SAVINGS, PRODUCTS, SEGMENT_BUSINESS,
                     SEGMENT_HOUSEHOLDS, SEGMENTS, BankEntry, Rate)

TIMEOUT = 30            # sekundes vienam pieprasījumam
REQUEST_INTERVAL = 1.0  # min. pauze starp pieprasījumiem (pieklājīga skrāpēšana)
USER_AGENT = "Mozilla/5.0 (compatible; likmes-skrapetajs/1.0; noguldijumu likmju apkopojums)"
# "lapas" — Excel lapas, atdalītas ar ";" (lapu saraksts: config/excel_lapas.csv, sk. runner/sheets.py)
# "nosaukums" — produkta nosaukums rezultātu tabulā (krājkontiem kolonna „Nosaukums”); tukšs — skripta PAVEIDS
BANKS_COLUMNS = ["regcode", "url", "segments", "valsts", "produkts", "skripts", "lapas", "nosaukums"]
MAX_PRODUCT_NAME = 100

# Sinonīmi no SINONIMI.md — segmenta noteikšanai pēc teksta bankas lapā
SEGMENT_SYNONYMS = {
    SEGMENT_HOUSEHOLDS: ("mājsaimniecīb", "privātperson", "fiziskām person", "fiziskas person",
                         "fiziskā person"),
    SEGMENT_BUSINESS: ("uzņēmum", "juridiskām person", "juridiskas person", "juridiskā person",
                       "bizness", "biznesa"),
}
DISCONTINUED_MARKERS = ("netiek slēgti", "netiek noslēgti", "netiek slēgts", "vairs netiek piedāvāt")


class ScrapeError(Exception):
    """Skrāpēšanas kļūda ar lietotājam saprotamu tekstu."""


# ---------- Sesija ----------

def make_session() -> httpx.Client:
    """HTTP sesija ar korektu User-Agent un pauzi starp pieprasījumiem."""
    last = [0.0]

    def _throttle(request: httpx.Request) -> None:
        wait = REQUEST_INTERVAL - (time.monotonic() - last[0])
        if wait > 0:
            time.sleep(wait)
        last[0] = time.monotonic()

    return httpx.Client(
        headers={"User-Agent": USER_AGENT, "Accept-Language": "lv,en;q=0.8"},
        timeout=TIMEOUT,
        follow_redirects=True,  # httpx pēc noklusējuma pāradresācijām neseko
        event_hooks={"request": [_throttle]},
    )


def render_page(url: str, wait_for: str | None = None) -> str:
    """Atver lapu Chromium (Playwright) un atgriež HTML pēc JavaScript izpildes.

    Lietot tikai lapām, kur likmes ielādē JavaScript un nav vienkārša JSON pieprasījuma.
    """
    from playwright.sync_api import sync_playwright  # imports šeit — vajadzīgs reti

    with sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            page = browser.new_page(user_agent=USER_AGENT)
            page.goto(url, timeout=TIMEOUT * 1000, wait_until="networkidle")
            if wait_for:
                page.wait_for_selector(wait_for, timeout=TIMEOUT * 1000)
            return page.content()
        finally:
            browser.close()


# ---------- Teksta parsēšana ----------

def parse_number(text: str) -> float | None:
    """'10 000 EUR' -> 10000.0; '1,5' -> 1.5; ja skaitļa nav — None."""
    cleaned = re.sub(r"[\s\xa0 ]", "", text or "")
    m = re.search(r"-?\d+(?:[.,]\d+)?|-?[.,]\d+", cleaned)
    return float(m.group(0).replace(",", ".")) if m else None


def parse_percent(text: str) -> float | None:
    """'2,00 %' -> 2.0; '-' vai tukšs -> None (banka šo termiņu nepiedāvā)."""
    if not text or "%" not in text and not re.search(r"\d", text):
        return None
    return parse_number(text.split("%")[0])


def parse_date_lv(text: str) -> str | None:
    """'Likmes spēkā no 01.01.2025.' -> '2025-01-01'."""
    m = re.search(r"(\d{1,2})\.(\d{1,2})\.(\d{4})", text or "")
    if not m:
        return None
    day, month, year = (int(x) for x in m.groups())
    return f"{year:04d}-{month:02d}-{day:02d}"


def parse_term_months(text: str) -> int:
    """'3 mēn.' -> 3; '1.5 g.' -> 18; '2 gadi' -> 24 (DATU_FORMATS.md: termiņš mēnešos)."""
    t = (text or "").lower().replace(",", ".")
    m = re.search(r"(\d+(?:\.\d+)?)\s*(mēn|mēneš|m\b|g\b|g\.|gad|gadi|gads)", t)
    if not m:
        raise ScrapeError(f"Nevar nolasīt termiņu: {text!r}")
    value = float(m.group(1))
    months = value * 12 if m.group(2).startswith("g") else value
    if months != int(months):
        raise ScrapeError(f"Termiņš nav vesels mēnešu skaits: {text!r}")
    return int(months)


def is_discontinued(text: str) -> bool:
    """Vai teksts norāda, ka jauni līgumi vairs netiek slēgti."""
    t = (text or "").lower()
    return any(marker in t for marker in DISCONTINUED_MARKERS)


def segment_from_label(label: str) -> str | None:
    """Nosaka segmentu pēc bankas lapas teksta (sinonīmi no SINONIMI.md)."""
    t = (label or "").lower()
    found = [seg for seg, words in SEGMENT_SYNONYMS.items() if any(w in t for w in words)]
    return found[0] if len(found) == 1 else None


# ---------- Banku saraksts un skripti ----------

def load_banks(path: Path) -> list[BankEntry]:
    """Nolasa config/banks.csv un pārbauda kolonnas un vērtības."""
    return parse_banks(Path(path).read_text(encoding="utf-8-sig"))


def parse_banks(text: str) -> list[BankEntry]:
    """Banku saraksts no CSV teksta (arī no lietotnes nosūtītā saraksta pirms ierakstīšanas DB)."""
    with io.StringIO(text.lstrip("﻿"), newline="") as f:
        reader = csv.DictReader(f)
        # Vecais formāts (kolonna "baltija") tiek pārveidots runner/db.py, pirms nonāk šeit;
        # iepriekšējā formātā vēl nebija kolonnas "nosaukums" — tā ir tukša
        if reader.fieldnames not in (BANKS_COLUMNS, BANKS_COLUMNS[:-1]):
            raise ValueError(f"banks.csv kolonnas {reader.fieldnames}, gaidītas {BANKS_COLUMNS}")
        entries = []
        for n, row in enumerate(reader, start=2):  # 1. rinda ir galvene
            row = {c: (row.get(c) or "").strip() for c in BANKS_COLUMNS}
            sheets = [t.strip() for t in row["lapas"].split(";") if t.strip()]
            problems = []
            if row["segments"] not in SEGMENTS:
                problems.append(f"segments '{row['segments']}' (atļauts: {', '.join(SEGMENTS)})")
            if row["produkts"] not in PRODUCTS:
                problems.append(f"produkts '{row['produkts']}' (atļauts: {', '.join(PRODUCTS)})")
            if not re.fullmatch(r"[A-Z]{2}", row["valsts"]):
                problems.append(f"valsts '{row['valsts']}' (jābūt 2 lielajiem burtiem)")
            if not row["url"].startswith(("http://", "https://")):
                problems.append(f"url '{row['url']}'")
            if not re.fullmatch(r"[a-z0-9_]+", row["skripts"]):
                problems.append(f"skripts '{row['skripts']}'")
            # "lapa:N" — rindas vieta lapā (secība Excel failā)
            titles = [t.partition(":")[0].strip() for t in sheets]
            if len(titles) != len(set(titles)):
                problems.append(f"lapas '{row['lapas']}' (lapa atkārtojas)")
            if any(t.partition(":")[2].strip() and not t.partition(":")[2].strip().isdigit() for t in sheets):
                problems.append(f"lapas '{row['lapas']}' (aiz „:” jābūt rindas vietai — skaitlim)")
            if len(row["nosaukums"]) > MAX_PRODUCT_NAME:
                problems.append(f"nosaukums (garāks par {MAX_PRODUCT_NAME} zīmēm)")
            if problems:
                raise ValueError(f"banks.csv {n}. rinda: nepareizs " + "; ".join(problems))
            entries.append(BankEntry(row["regcode"], row["url"], row["segments"], row["valsts"],
                                     row["produkts"], row["skripts"], tuple(sheets), row["nosaukums"]))
    return entries


def load_script(name: str) -> ModuleType:
    """Ielādē skriptu scrapers/<name>.py un pārbauda, vai tam ir vajadzīgās daļas."""
    try:
        module = importlib.import_module(f"{__package__}.{name}")
    except ModuleNotFoundError as e:
        raise ScrapeError(f"Skripts '{name}.py' nav atrasts") from e
    missing = [a for a in ("PRODUCT", "PAVEIDS", "fetch", "parse") if not hasattr(module, a)]
    if missing:
        raise ScrapeError(f"Skriptā '{name}.py' trūkst: {', '.join(missing)}")
    return module


def validate_rates(rates: list[Rate], entry: BankEntry, paveids: str) -> None:
    """Pārbauda, vai rezultāts atbilst DATU_FORMATS.md. Kļūdas gadījumā — ScrapeError."""
    if not rates:
        raise ScrapeError("Neviena likme nav atrasta")
    for r in rates:
        where = f"likme {r.rate} (termiņš {r.term_months})"
        if (r.regcode, r.country, r.segment, r.product) != (
                entry.regcode, entry.country, entry.segment, entry.product):
            raise ScrapeError(f"{where}: regcode/valsts/segments/produkts neatbilst banks.csv")
        if r.currency != CURRENCY:
            raise ScrapeError(f"{where}: valūta {r.currency}, atļauta tikai {CURRENCY}")
        if r.variant != paveids:
            raise ScrapeError(f"{where}: paveids '{r.variant}', gaidīts '{paveids}'")
        if not isinstance(r.rate, (int, float)) or not -5 <= r.rate <= 50:
            raise ScrapeError(f"{where}: neticama likmes vērtība")
        if r.product == PRODUCT_DEPOSIT and (not isinstance(r.term_months, int) or r.term_months <= 0):
            raise ScrapeError(f"{where}: noguldījumam termiņam jābūt veselam mēnešu skaitam")
        if r.product == PRODUCT_SAVINGS and r.term_months is not None:
            raise ScrapeError(f"{where}: krājkontam termiņa nav")
    if entry.product == PRODUCT_DEPOSIT:
        terms = [r.term_months for r in rates]
        if len(terms) != len(set(terms)):
            raise ScrapeError(f"Termiņi atkārtojas: {terms} — vai nav paņemti vairāki paveidi?")
    elif len(rates) != 1:
        # Excel krājkontu lapā bankai ir viena likme
        raise ScrapeError(f"Krājkontam gaidīta 1 likme, atrastas {len(rates)}")


def scrape_entry(entry: BankEntry, session: httpx.Client) -> list[Rate]:
    """Ielādē skriptu, lejupielādē, parsē un pārbauda vienas banks.csv rindas likmes."""
    module = load_script(entry.script)
    if module.PRODUCT != entry.product:
        raise ScrapeError(f"Skripts paredzēts produktam '{module.PRODUCT}', banks.csv: '{entry.product}'")
    raw = module.fetch(entry, session)
    rates = module.parse(raw, entry)
    validate_rates(rates, entry, module.PAVEIDS)
    return rates
