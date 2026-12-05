"""<Banka> — <produkts> (jauns skripts no veidnes scrapers/_veidne.py).

Aizpildi fetch() un parse(). Gatavās palīgfunkcijas ir scrapers/base.py:
render_page (lapām, kur likmes ielādē JavaScript), parse_percent, parse_number,
parse_term_months, parse_date_lv, is_discontinued, segment_from_label.
Segmentu, valsti un produktu ņem no banks.csv rindas (entry), nevis no lapas.
"""
from bs4 import BeautifulSoup

from .base import TIMEOUT, ScrapeError, parse_percent, parse_term_months
from .models import CURRENCY, Rate

PRODUCT = "noguldījums"        # "noguldījums" vai "krājkonts" — tāpat kā banks.csv
PAVEIDS = "Paveida nosaukums"  # tieši viens paveids, piem., "Termiņnoguldījums" vai "Krājkonts"

PAGE_FILE = "page.html"


def fetch(entry, session) -> dict[str, str]:
    """Lejupielādē lapu. Ja likmes ielādē JavaScript: {PAGE_FILE: render_page(entry.url)}."""
    response = session.get(entry.url, timeout=TIMEOUT)
    response.raise_for_status()
    return {PAGE_FILE: response.text}


def parse(raw: dict[str, str], entry) -> list[Rate]:
    """Iegūst izvēlētā paveida EUR likmes banks.csv segmentam."""
    soup = BeautifulSoup(raw[PAGE_FILE], "lxml")
    rates: list[Rate] = []
    # Piemērs noguldījumam (krājkontam term_months=None un tieši viena likme):
    # for row in soup.select("table tr"):
    #     cells = [c.get_text(" ", strip=True) for c in row.find_all("td")]
    #     if len(cells) >= 2 and parse_percent(cells[1]) is not None:
    #         rates.append(Rate(regcode=entry.regcode, country=entry.country, segment=entry.segment,
    #                           product=PRODUCT, variant=PAVEIDS, currency=CURRENCY,
    #                           term_months=parse_term_months(cells[0]),
    #                           rate=parse_percent(cells[1]), url=entry.url))
    _ = (soup, parse_percent, parse_term_months, CURRENCY)  # izmanto, kad aizpildi piemēru
    if not rates:
        raise ScrapeError("Skripts vēl nav aizpildīts: likmes netika atrastas")
    return rates
