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
STATUS_ROBOT = "Traucē robots"  # bankas lapā robotu pārbaude — likmes ievada cilvēks (runner/manual.py)


@dataclass(frozen=True)
class BankEntry:
    """Viena config/banks.csv rinda."""
    regcode: str
    url: str
    segment: str
    country: str
    product: str
    script: str
    sheets: tuple[str, ...] = ()    # kolonna "lapas": Excel lapas, kurās iekļaut rindas likmes ("lapa:N" — vieta lapā)
    product_name: str = ""          # kolonna "nosaukums": nosaukums rezultātu tabulā; tukšs — PAVEIDS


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
    manual: bool = False            # likmes ievadītas manuāli (skripts netika palaists)
    manual_note: str = ""           # kad un kas ievadīja, piem., „ievadītas manuāli 2026-12-16 17:05 (Anna)”

    @property
    def ok(self) -> bool:
        return self.error is None

    @property
    def status(self) -> str:
        if self.manual:
            return STATUS_ROBOT
        return STATUS_OK if self.ok else STATUS_ERROR
