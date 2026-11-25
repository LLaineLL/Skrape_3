"""Swedbank Krājrīks — krājkonta likme (EUR), mājsaimniecības.

Lapas cenrādī likme ir tukša (<span id="easy-saver-interest-rate"/>); to ielādē JavaScript.
JSON atbilde: {"validFrom": "19.06.2026",
               "interestRates": {"currencyCode": "EUR", "interestRate": 2, "amountRangeMin": 0, ...}}
"""
from .base import ScrapeError, parse_date_lv
from .models import CURRENCY, PRODUCT_SAVINGS, SEGMENT_HOUSEHOLDS, Rate
from .swedbank_common import PAGE_FILE, call_action, get_page, load_json

PRODUCT = PRODUCT_SAVINGS
PAVEIDS = "Krājrīks"

ACTION = "getEasySaverInterestRates"
RATES_FILE = "easy_saver_rates.json"


def fetch(entry, session) -> dict[str, str]:
    html = get_page(session, entry.url)
    private = entry.segment == SEGMENT_HOUSEHOLDS
    return {PAGE_FILE: html, RATES_FILE: call_action(session, html, entry.url, ACTION, private)}


def parse(raw: dict[str, str], entry) -> list[Rate]:
    payload = load_json(raw, RATES_FILE)
    data = payload["interestRates"]
    if not isinstance(data, dict) or "interestRate" not in data:
        raise ScrapeError(f"JSON nav 'interestRate': {str(data)[:200]}")
    if data.get("currencyCode") != CURRENCY:
        raise ScrapeError(f"Krājrīka likme valūtā {data.get('currencyCode')!r}, gaidīts {CURRENCY}")
    min_amount = data.get("amountRangeMin")
    return [Rate(
        regcode=entry.regcode,
        country=entry.country,
        segment=entry.segment,
        product=PRODUCT,
        variant=PAVEIDS,
        currency=CURRENCY,
        term_months=None,
        rate=float(data["interestRate"]),
        url=entry.url,
        # 0 nozīmē "bez minimālās summas" — DATU_FORMATS.md: summu raksta tikai, ja tā norādīta
        min_amount=float(min_amount) if min_amount else None,
        valid_from=parse_date_lv(payload.get("validFrom") or ""),
    )]
