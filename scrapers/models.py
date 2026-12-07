"""Kopējās datu struktūras un konstantes (sk. DATU_FORMATS.md)."""
from dataclasses import dataclass, field

# Vērtības sakrīt ar config/banks.csv kolonnām "segments" un "produkts"
SEGMENT_HOUSEHOLDS = "Mājsaimniecība"
SEGMENT_BUSINESS = "Uzņēmums"
SEGMENTS = (SEGMENT_HOUSEHOLDS, SEGMENT_BUSINESS)

PRODUCT_DEPOSIT = "noguldījums"
PRODUCT_SAVINGS = "krājkonts"
PRODUCTS = (PRODUCT_DEPOSIT, PRODUCT_SAVINGS)

CURRENCY = "EUR"  # skrāpē tikai EUR likmes
HOME_COUNTRY = "LV"

STATUS_OK = "izdevās"
STATUS_ERROR = "kļūda"


@dataclass(frozen=True)
class BankEntry:
    """Viena config/banks.csv rinda."""
    regcode: str
    url: str
    segment: str
    country: str
    product: str
    script: str
    baltic: bool | None = None      # kolonna "baltija"; None — nav norādīts (noklusējums sk. in_baltic)

    @property
    def in_baltic(self) -> bool:
        """Vai rindas likmes iekļaut Excel lapā „Baltija majsaimn” (tikai mājsaimniecību noguldījumi).

        Ja banks.csv nav norādīts, iekļauj ārpus LV rindas — kā pirms kolonnas "baltija" ieviešanas.
        """
        if self.product != PRODUCT_DEPOSIT or self.segment != SEGMENT_HOUSEHOLDS:
            return False
        return self.country != HOME_COUNTRY if self.baltic is None else self.baltic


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


@dataclass
class EntryResult:
    """Vienas banks.csv rindas skrāpēšanas rezultāts (likmes vai kļūda)."""
    entry: BankEntry
    bank_name: str
    rates: list[Rate] = field(default_factory=list)
    error: str | None = None

    @property
    def ok(self) -> bool:
        return self.error is None

    @property
    def status(self) -> str:
        return STATUS_OK if self.ok else STATUS_ERROR
