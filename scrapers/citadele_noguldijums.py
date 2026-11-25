"""Citadele termiņnoguldījumu likmes (EUR), procentu izmaksa termiņa beigās.

Likmes ir parastā HTML. Katra tabula lapā ir divreiz (abs-table_desktop un abs-table_mobile) —
izmanto desktop versiju. Noguldījumu tabulas pirmā galvenes šūna ir "Min. summa", pārējās —
termiņi ("3 mēn.", "1.5 g."). Paveidu nosaka tuvākais h3 virs tabulas.
Rindas: "100 EUR | 2,00 % | ..." — viena rinda katrai valūtai.
"""
from bs4 import BeautifulSoup

from .base import TIMEOUT, ScrapeError, is_discontinued, parse_date_lv, parse_number, parse_percent, parse_term_months
from .models import CURRENCY, PRODUCT_DEPOSIT, Rate

PRODUCT = PRODUCT_DEPOSIT
PAVEIDS = "Procentu izmaksa termiņa beigās"
H3_KEYWORD = "termiņa beigās"  # pēc šī teksta h3 virsrakstā atrod vajadzīgo tabulu

PAGE_FILE = "page.html"


def fetch(entry, session) -> dict[str, str]:
    r = session.get(entry.url, timeout=TIMEOUT)
    r.raise_for_status()
    return {PAGE_FILE: r.text}


def _find_table(soup):
    """Atrod tieši vienu noguldījumu tabulu ar izvēlēto paveidu."""
    found = []
    for table in soup.select("table.abs-table_desktop"):
        first = table.find(["th", "td"])
        if not first or not first.get_text(strip=True).lower().startswith("min"):
            continue
        h3 = table.find_previous("h3")
        title = h3.get_text(" ", strip=True) if h3 else ""
        if H3_KEYWORD in title.lower() and not is_discontinued(title):
            found.append(table)
    if len(found) != 1:
        raise ScrapeError(f"Gaidīta 1 noguldījumu tabula ar '{H3_KEYWORD}', atrastas {len(found)}")
    return found[0]


def parse(raw: dict[str, str], entry) -> list[Rate]:
    soup = BeautifulSoup(raw[PAGE_FILE], "html.parser")
    table = _find_table(soup)
    rows = [[c.get_text(" ", strip=True) for c in tr.find_all(["th", "td"])] for tr in table.find_all("tr")]
    header, body = rows[0], rows[1:]
    terms = [parse_term_months(h) for h in header[1:]]

    eur_rows = [r for r in body if CURRENCY in r[0]]
    if len(eur_rows) != 1:
        raise ScrapeError(f"Gaidīta 1 {CURRENCY} rinda, atrastas {len(eur_rows)}: {body}")
    row = eur_rows[0]
    if len(row) != len(header):
        raise ScrapeError(f"Rindā {len(row)} šūnas, galvenē {len(header)}: {row}")

    valid_text = table.find_next(string=lambda s: s and "spēkā no" in s)
    valid_from = parse_date_lv(valid_text) if valid_text else None
    min_amount = parse_number(row[0])

    rates = []
    for term, cell in zip(terms, row[1:]):
        value = parse_percent(cell)
        if value is None:  # banka šo termiņu nepiedāvā
            continue
        rates.append(Rate(
            regcode=entry.regcode,
            country=entry.country,
            segment=entry.segment,
            product=PRODUCT,
            variant=PAVEIDS,
            currency=CURRENCY,
            term_months=term,
            rate=value,
            url=entry.url,
            min_amount=min_amount,
            valid_from=valid_from,
        ))
    return rates
