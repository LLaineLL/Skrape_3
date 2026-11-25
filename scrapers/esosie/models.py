"""Kopējās datu struktūras un konstantes (sk. DATU_FORMATS.md)."""
from dataclasses import dataclass

# Vērtības sakrīt ar config/banks.csv kolonnām "segments" un "produkts"
SEGMENT_HOUSEHOLDS = "Mājsaimniecība"
SEGMENT_BUSINESS = "Uzņēmums"
SEGMENTS = (SEGMENT_HOUSEHOLDS, SEGMENT_BUSINESS)

PRODUCT_DEPOSIT = "noguldījums"
PRODUCT_SAVINGS = "krājkonts"
PRODUCTS = (PRODUCT_DEPOSIT, PRODUCT_SAVINGS)

CURRENCY = "EUR"  # skrāpē tikai EUR likmes
HOME_COUNTRY = "LV"


@dataclass(frozen=True)
class BankEntry:
    """Viena config/banks.csv rinda."""
    regcode: str
    url: str
    segment: str
    country: str
    product: str
    script: str


@dataclass
class Rate:
    """Viena noskrāpēta likme."""
    regcode: str
    country: str
    segment: str
    product: str
    variant: str                    # paveids — skripta konstante PAVEIDS
    currency: str
    term_months: int | None         # noguldījumiem obligāts, krājkontiem None
    rate: float                     # gada procentu likme, piem. 2.75
    url: str
    min_amount: float | None = None
    max_amount: float | None = None
    valid_from: str | None = None   # ISO datums GGGG-MM-DD, ja lapā norādīts
