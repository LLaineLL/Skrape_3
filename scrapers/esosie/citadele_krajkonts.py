"""Citadele krājkonta "Krājkonts" likme (EUR).

Katrs krājkonts lapā ir sadaļā ar h2 virsrakstu (Krājkase, Zaļais Krājkonts, Krājkonts, ...).
Sadaļas tabulā likmes ir rindās:
    "Gada procentu likmes privātpersonām"      | "EUR 1,00 %, USD 1,00 %"
    "Gada procentu likmes juridiskām personām" | "EUR 1,00 %, USD 1,00 %"
Ņem rindu, kas atbilst banks.csv segmentam. Zem tabulas: "Likmes spēkā no 01.01.2025."
"""
import re

from bs4 import BeautifulSoup, NavigableString, Tag

from .base import TIMEOUT, ScrapeError, is_discontinued, parse_date_lv, parse_number
from .models import CURRENCY, PRODUCT_SAVINGS, SEGMENT_BUSINESS, SEGMENT_HOUSEHOLDS, Rate

PRODUCT = PRODUCT_SAVINGS
PAVEIDS = "Krājkonts"  # precīzs h2 virsraksts (nevis "Zaļais Krājkonts" u.c.)

PAGE_FILE = "page.html"
RATE_RE = re.compile(rf"\b{CURRENCY}\s*(\d+(?:[.,]\d+)?)\s*%")
MAX_RE = re.compile(rf"nepārsniedz\s+([\d\s\xa0]+)\s*{CURRENCY}")


def fetch(entry, session) -> dict[str, str]:
    r = session.get(entry.url, timeout=TIMEOUT)
    r.raise_for_status()
    return {PAGE_FILE: r.text}


def _find_section(soup):
    headings = [h for h in soup.find_all("h2") if h.get_text(" ", strip=True).lower() == PAVEIDS.lower()]
    if len(headings) != 1:
        raise ScrapeError(f"Gaidīta 1 sadaļa '{PAVEIDS}', atrastas {len(headings)}")
    h2 = headings[0]
    if is_discontinued(h2.get_text(" ", strip=True)):
        raise ScrapeError(f"'{PAVEIDS}': jauni līgumi netiek slēgti — jāizvēlas cits paveids")
    section = []
    for el in h2.next_elements:  # elementi līdz nākamajam h2
        if isinstance(el, Tag) and el.name == "h2":
            break
        section.append(el)
    return section


def _segment_of(label: str) -> str | None:
    label = label.lower()
    if "juridisk" in label:
        return SEGMENT_BUSINESS
    if "privātperson" in label or "fizisk" in label:
        return SEGMENT_HOUSEHOLDS
    return None


def parse(raw: dict[str, str], entry) -> list[Rate]:
    soup = BeautifulSoup(raw[PAGE_FILE], "html.parser")
    section = _find_section(soup)

    rate_texts = []
    valid_from = None
    for el in section:
        if isinstance(el, Tag) and el.name == "table" and "abs-table_desktop" in el.get("class", []):
            for tr in el.find_all("tr"):
                th, td = tr.find("th"), tr.find("td")
                if not (th and td):
                    continue
                label = th.get_text(" ", strip=True)
                if "procentu likm" in label.lower() and _segment_of(label) == entry.segment:
                    rate_texts.append(td.get_text(" ", strip=True))
        elif isinstance(el, NavigableString) and "spēkā no" in el:
            valid_from = parse_date_lv(el)

    if len(rate_texts) != 1:
        raise ScrapeError(f"Gaidīta 1 likmju rinda segmentam {entry.segment}, atrastas {len(rate_texts)}")
    text = rate_texts[0]
    m = RATE_RE.search(text)
    if not m:
        raise ScrapeError(f"Nav atrasta {CURRENCY} likme: {text!r}")
    m_max = MAX_RE.search(text)

    return [Rate(
        regcode=entry.regcode,
        country=entry.country,
        segment=entry.segment,
        product=PRODUCT,
        variant=PAVEIDS,
        currency=CURRENCY,
        term_months=None,
        rate=float(m.group(1).replace(",", ".")),
        url=entry.url,
        max_amount=parse_number(m_max.group(1)) if m_max else None,
        valid_from=valid_from,
    )]
