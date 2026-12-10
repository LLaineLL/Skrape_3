"""Kopējo funkciju testi (scrapers/base.py)."""
import pytest

from scrapers.base import (ScrapeError, is_discontinued, load_banks, parse_date_lv, parse_number,
                           parse_percent, parse_term_months, segment_from_label, validate_rates)
from scrapers.models import BankEntry, Rate

DEPOSIT = BankEntry("40003074764", "https://x.lv", "Mājsaimniecība", "LV", "noguldījums", "x_noguldijums")
SAVINGS = BankEntry("40003074764", "https://x.lv", "Mājsaimniecība", "LV", "krājkonts", "x_krajkonts")


def rate(entry, term, value=2.0, variant="P", currency="EUR"):
    return Rate(entry.regcode, entry.country, entry.segment, entry.product, variant, currency,
                term, value, entry.url)


@pytest.mark.parametrize("text, expected", [
    ("10 000 EUR", 10000.0), ("1,5", 1.5), (".01", 0.01), ("100\xa0EUR", 100.0), ("nav", None),
])
def test_parse_number(text, expected):
    assert parse_number(text) == expected


@pytest.mark.parametrize("text, expected", [("2,00 %", 2.0), ("3.5%", 3.5), ("-", None), ("", None)])
def test_parse_percent(text, expected):
    assert parse_percent(text) == expected


def test_parse_date_lv():
    assert parse_date_lv("Likmes spēkā no 01.01.2025.") == "2025-01-01"
    assert parse_date_lv("bez datuma") is None


@pytest.mark.parametrize("text, months", [
    ("3 mēn.", 3), ("1.5 g.", 18), ("1,5 g.", 18), ("2 gadi", 24), ("1 gads", 12), ("5 gadi", 60),
    ("24 mēneši", 24),
])
def test_parse_term_months(text, months):
    assert parse_term_months(text) == months


def test_parse_term_months_error():
    with pytest.raises(ScrapeError):
        parse_term_months("bez termiņa")


def test_is_discontinued():
    assert is_discontinued("Krājkonts (jauni līgumi netiek slēgti no 02.12.2019)")
    assert not is_discontinued("Krājkonts")


@pytest.mark.parametrize("label, segment", [
    ("Gada procentu likmes privātpersonām", "Mājsaimniecība"),
    ("Gada procentu likmes juridiskām personām", "Uzņēmums"),
    ("Bizness", "Uzņēmums"),
    ("Gada procentu likmes", None),
])
def test_segment_from_label(label, segment):
    assert segment_from_label(label) == segment


def test_load_banks(tmp_path):
    p = tmp_path / "banks.csv"
    p.write_text("regcode,url,segments,valsts,produkts,skripts,lapas\n"
                 "1,https://a.lv,Uzņēmums,LV,noguldījums,a_noguldijums,A; B\n"
                 "2,https://b.lv,Uzņēmums,LV,krājkonts,b_krajkonts,\n", encoding="utf-8-sig")
    a, b = load_banks(p)  # iepriekšējais formāts bez kolonnas "nosaukums"
    assert a.segment == "Uzņēmums" and a.script == "a_noguldijums" and a.sheets == ("A", "B")
    assert b.sheets == () and b.product_name == ""
    p.write_text("regcode,url,segments,valsts,produkts,skripts,lapas,nosaukums\n"
                 "2,https://b.lv,Uzņēmums,LV,krājkonts,b_krajkonts,, Krājkonts EUR \n", encoding="utf-8")
    assert load_banks(p)[0].product_name == "Krājkonts EUR"


@pytest.mark.parametrize("header, line, message", [
    ("regcode,url,segments,valsts,produkts,skripts", "1,https://a.lv,Firma,LV,noguldījums,a", "kolonnas"),
    ("regcode,url,segments,valsts,produkts,skripts,lapas", "1,https://a.lv,Firma,LV,noguldījums,a,", "2. rinda"),
    ("regcode,url,segments,valsts,produkts,skripts,lapas", "1,https://a.lv,Uzņēmums,LV,noguldījums,a,A;A",
     "atkārtojas"),
])
def test_load_banks_bad_value(tmp_path, header, line, message):
    p = tmp_path / "banks.csv"
    p.write_text(f"{header}\n{line}\n", encoding="utf-8")
    with pytest.raises(ValueError, match=message):
        load_banks(p)

def test_validate_ok():
    validate_rates([rate(DEPOSIT, 3), rate(DEPOSIT, 12)], DEPOSIT, "P")
    validate_rates([rate(SAVINGS, None)], SAVINGS, "P")


@pytest.mark.parametrize("rates, entry, msg", [
    ([], DEPOSIT, "Neviena"),
    ([rate(DEPOSIT, 3, currency="USD")], DEPOSIT, "valūta"),
    ([rate(DEPOSIT, None)], DEPOSIT, "termiņ"),
    ([rate(DEPOSIT, 3), rate(DEPOSIT, 3)], DEPOSIT, "atkārtojas"),
    ([rate(DEPOSIT, 3, variant="Cits")], DEPOSIT, "paveids"),
    ([rate(SAVINGS, None), rate(SAVINGS, None)], SAVINGS, "1 likme"),
    ([rate(SAVINGS, 12)], SAVINGS, "termiņa nav"),
])
def test_validate_errors(rates, entry, msg):
    with pytest.raises(ScrapeError, match=msg):
        validate_rates(rates, entry, "P")
