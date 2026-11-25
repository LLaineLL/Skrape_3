"""Swedbank termiņnoguldījumu likmes (EUR).

Viens skripts der abām banks.csv lapām — mājsaimniecību un uzņēmumu; segmentu nosaka banks.csv.
JSON atbilde: {"validFrom": "10.11.2026", "interestRates": {"EUR": {"1": 1.7, "3": 1.9, ...}, ...}}
— atslēgas ir termiņš mēnešos. Minimālā summa ir lapas JavaScript konstantēs.
"""
import re

from .base import ScrapeError, parse_date_lv
from .models import CURRENCY, PRODUCT_DEPOSIT, SEGMENT_HOUSEHOLDS, Rate
from .swedbank_common import PAGE_FILE, call_action, get_page, load_json

PRODUCT = PRODUCT_DEPOSIT
PAVEIDS = "Termiņnoguldījums"

ACTION = "getTermDepositInterestRates"
RATES_FILE = "term_rates.json"


def fetch(entry, session) -> dict[str, str]:
    html = get_page(session, entry.url)
    private = entry.segment == SEGMENT_HOUSEHOLDS
    return {PAGE_FILE: html, RATES_FILE: call_action(session, html, entry.url, ACTION, private)}


def _min_amount(html: str, segment: str) -> float | None:
    # JS: MINIMUM_DEPOSIT_AMOUNT=100 (privātpersonām EUR); MINIMUM_DEPOSIT_AMOUNT_BUSINESS=.01
    name = "MINIMUM_DEPOSIT_AMOUNT" if segment == SEGMENT_HOUSEHOLDS else "MINIMUM_DEPOSIT_AMOUNT_BUSINESS"
    m = re.search(rf"\b{name}=([\d.eE]+)", html)
    return float(m.group(1)) if m else None


def parse(raw: dict[str, str], entry) -> list[Rate]:
    payload = load_json(raw, RATES_FILE)
    by_term = payload["interestRates"].get(CURRENCY)
    if not by_term:
        raise ScrapeError(f"JSON nav {CURRENCY} likmju")
    valid_from = parse_date_lv(payload.get("validFrom") or "")
    min_amount = _min_amount(raw[PAGE_FILE], entry.segment)
    return [
        Rate(
            regcode=entry.regcode,
            country=entry.country,
            segment=entry.segment,
            product=PRODUCT,
            variant=PAVEIDS,
            currency=CURRENCY,
            term_months=int(term),
            rate=float(value),
            url=entry.url,
            min_amount=min_amount,
            valid_from=valid_from,
        )
        for term, value in sorted(by_term.items(), key=lambda kv: int(kv[0]))
    ]
