"""Excel faila struktūras testi (AGENTS.md „Rezultāts — Excel fails”)."""
from pathlib import Path

import pytest
from openpyxl import load_workbook

from runner.export import TERMS_FILE, build_excel, load_excel_terms
from runner.history import rates_frame
from scrapers.models import BankEntry, EntryResult, Rate

CONFIG_TERMS = Path(__file__).resolve().parents[1] / "config" / TERMS_FILE

LV_HH_DEP = BankEntry("1", "https://a.lv", "Mājsaimniecība", "LV", "noguldījums", "a_noguldijums")
LV_BIZ_DEP = BankEntry("1", "https://a.lv/b", "Uzņēmums", "LV", "noguldījums", "a_noguldijums")
LV_HH_SAV = BankEntry("1", "https://a.lv/k", "Mājsaimniecība", "LV", "krājkonts", "a_krajkonts")
LV_BIZ_SAV = BankEntry("1", "https://a.lv/kb", "Uzņēmums", "LV", "krājkonts", "a_krajkonts")
LT_HH_DEP = BankEntry("LT", "https://www.b.lt", "Mājsaimniecība", "LT", "noguldījums", "b_noguldijums")
EE_HH_DEP = BankEntry("EE", "https://www.c.ee", "Mājsaimniecība", "EE", "noguldījums", "c_noguldijums")

EXPECTED_SHEETS = [
    "Latvijas majsaimn kraj", "Latvijas uznem", "Latvija majsaimn. term", "Baltija majsaimn",
    "Info", "Krājkonti Uzņēmumi LV", "Noguldījumi Uzņēmumi ārpus LV", "Krājkonti Mājsaimn. ārpus LV",
    "Krājkonti Uzņēmumi ārpus LV",
]
LV_TERM_HEADER = ["KREDITIESTADE", "1 month", "3 months", "6 months", "9 months", "12 months",
                  "18 months", "24 months", "36 months", "48 months", "60 months"]
BALTIC_HEADER = ["KREDITIESTADE", "Valsts", "1 month", *(f"{m} months" for m in range(2, 13)),
                 "18 months", "24 months", "36 months", "60 months", "Index"]


def rate(entry, term, value, variant="P", min_amount=None):
    return Rate(entry.regcode, entry.country, entry.segment, entry.product, variant, "EUR",
                term, value, entry.url, min_amount=min_amount)


def values(ws, row):
    return [c.value for c in ws[row]]


@pytest.fixture
def workbook(tmp_path):
    results = [
        EntryResult(LV_HH_DEP, "Banka A", [rate(LV_HH_DEP, 3, 2.0), rate(LV_HH_DEP, 12, 2.5),
                                           rate(LV_HH_DEP, 2, 1.5)]),  # 2 mēn. LV lapā nav kolonnas
        EntryResult(LV_BIZ_DEP, "Banka A", [rate(LV_BIZ_DEP, 1, 1.7, min_amount=500),
                                            rate(LV_BIZ_DEP, 48, 2.6, min_amount=1000)]),
        EntryResult(LV_HH_SAV, "Banka A", [rate(LV_HH_SAV, None, 2.0, variant="Krājrīks")]),
        EntryResult(LV_BIZ_SAV, "Banka A", [rate(LV_BIZ_SAV, None, 0.5, min_amount=100)]),
        EntryResult(LT_HH_DEP, "b.lt", [rate(LT_HH_DEP, 2, 1.1), rate(LT_HH_DEP, 120, 3.0)]),
        EntryResult(EE_HH_DEP, "c.ee", [rate(EE_HH_DEP, 60, 2.9)]),
    ]
    path = tmp_path / "likmes.xlsx"
    warnings = build_excel(rates_frame(results), path, load_excel_terms(CONFIG_TERMS))
    return load_workbook(path), warnings


def test_sheet_names_and_order(workbook):
    wb, _ = workbook
    assert wb.sheetnames == EXPECTED_SHEETS
    assert all(len(name) <= 31 for name in wb.sheetnames)


def test_savings_named(workbook):
    ws = workbook[0]["Latvijas majsaimn kraj"]
    assert values(ws, 1) == ["KREDITIESTADE", "Nosaukums", "Procentu likme"]
    assert values(ws, 2) == ["Banka A", "Krājrīks", 2.0]


def test_lv_term_sheets(workbook):
    wb, _ = workbook
    hh = wb["Latvija majsaimn. term"]
    assert values(hh, 1) == LV_TERM_HEADER
    assert values(hh, 2) == ["Banka A", None, 2.0, None, None, 2.5, None, None, None, None, None]
    biz = wb["Latvijas uznem"]
    assert values(biz, 1) == LV_TERM_HEADER
    assert values(biz, 2) == ["Banka A", 1.7, None, None, None, None, None, None, None, 2.6, None]


def test_baltic_sheet(workbook):
    ws = workbook[0]["Baltija majsaimn"]
    assert values(ws, 1) == BALTIC_HEADER
    ee, lt = values(ws, 2), values(ws, 3)  # sakārtots pēc valsts: EE, LT
    assert ee[:2] == ["c.ee", "EE"] and ee[-2:] == [2.9, 1]
    assert lt[:2] == ["b.lt", "LT"] and lt[3] == 1.1 and lt[-1] == 2


def test_info_sheet(workbook):
    ws = workbook[0]["Info"]
    assert values(ws, 1) == ["VEIDS", "KREDITIESTADE", "MIN_SUMMA", "SAIKNE"]
    assert [values(ws, r) for r in range(2, ws.max_row + 1)] == [
        ["Latvijas majsaimn kraj", "Banka A", "Krājkonti", "https://a.lv/k"],
        ["Latvijas uznem", "Banka A", 500, "https://a.lv/b"],      # mazākā min. summa
        ["Latvija majsaimn. term", "Banka A", None, "https://a.lv"],  # min. summa lapā nav norādīta
        ["Baltija majsaimn", "c.ee", "EE", "https://www.c.ee"],
        ["Baltija majsaimn", "b.lt", "LT", "https://www.b.lt"],
    ]


def test_baltic_checkbox(tmp_path):
    """Ķeksītis banks.csv kolonnā "baltija": LV rindu var iekļaut, ārzemju — izslēgt."""
    lv = BankEntry("1", "https://a.lv", "Mājsaimniecība", "LV", "noguldījums", "a_noguldijums", True)
    lt = BankEntry("LT", "https://www.b.lt", "Mājsaimniecība", "LT", "noguldījums", "b_noguldijums", False)
    results = [EntryResult(lv, "Banka A", [rate(lv, 12, 2.5)]), EntryResult(lt, "b.lt", [rate(lt, 12, 3.0)])]
    path = tmp_path / "likmes.xlsx"
    build_excel(rates_frame(results), path, load_excel_terms(CONFIG_TERMS))
    wb = load_workbook(path)
    assert [r[:2] for r in wb["Baltija majsaimn"].iter_rows(min_row=2, values_only=True)] == [("Banka A", "LV")]
    assert values(wb["Latvija majsaimn. term"], 2)[0] == "Banka A"  # LV lapā paliek
    assert ["Baltija majsaimn", "Banka A", "LV", "https://a.lv"] in [
        list(r) for r in wb["Info"].iter_rows(min_row=2, values_only=True)]


def test_old_history_without_baltic_column(tmp_path):
    """Vecā vēsture bez kolonnas "baltija": lapā „Baltija majsaimn” — ārpus LV rindas."""
    lv = BankEntry("1", "https://a.lv", "Mājsaimniecība", "LV", "noguldījums", "a_noguldijums", True)
    results = [EntryResult(lv, "Banka A", [rate(lv, 12, 2.5)]),
               EntryResult(LT_HH_DEP, "b.lt", [rate(LT_HH_DEP, 12, 3.0)])]
    path = tmp_path / "likmes.xlsx"
    build_excel(rates_frame(results).drop(columns="baltija"), path, load_excel_terms(CONFIG_TERMS))
    rows = list(load_workbook(path)["Baltija majsaimn"].iter_rows(min_row=2, values_only=True))
    assert [r[:2] for r in rows] == [("b.lt", "LT")]


def test_terms_outside_columns_are_warned(workbook):
    _, warnings = workbook
    assert len(warnings) == 2
    assert any("Latvija majsaimn. term" in w and "[2]" in w for w in warnings)
    assert any("Baltija majsaimn" in w and "[120]" in w for w in warnings)


def test_new_term_from_config(tmp_path):
    """Lietotājs pievieno termiņu failā — tas parādās kā kolonna bez koda izmaiņām."""
    terms = load_excel_terms(CONFIG_TERMS)
    terms["Latvija majsaimn. term"] = (1, 2)
    results = [EntryResult(LV_HH_DEP, "Banka A", [rate(LV_HH_DEP, 2, 1.5)])]
    path = tmp_path / "likmes.xlsx"
    assert build_excel(rates_frame(results), path, terms) == []
    ws = load_workbook(path)["Latvija majsaimn. term"]
    assert values(ws, 1) == ["KREDITIESTADE", "1 month", "2 months"]
    assert values(ws, 2) == ["Banka A", None, 1.5]


def write_terms(tmp_path, text):
    p = tmp_path / TERMS_FILE
    p.write_text(text, encoding="utf-8")
    return p


def test_load_terms_sorted(tmp_path):
    p = write_terms(tmp_path, "lapa,termini\nLatvijas uznem,12; 3;1\nLatvija majsaimn. term,1\n"
                              "Baltija majsaimn,60;2\n")
    assert load_excel_terms(p) == {"Latvijas uznem": (1, 3, 12), "Latvija majsaimn. term": (1,),
                                   "Baltija majsaimn": (2, 60)}


@pytest.mark.parametrize("text, message", [
    ("lapa,termini\nNezināma,1\n", "nezināma lapa"),
    ("lapa,termini\nLatvijas uznem,1;x\n", "veseliem mēnešiem"),
    ("lapa,termini\nLatvijas uznem,0\n", "veseliem mēnešiem"),
    ("lapa,termini\nLatvijas uznem,1;1\n", "atkārtojas"),
    ("lapa,termini\nLatvijas uznem,1\n", "trūkst lapu"),
    ("lapa;termini\nLatvijas uznem;1\n", "kolonnas"),
])
def test_load_terms_errors(tmp_path, text, message):
    with pytest.raises(ValueError, match=message):
        load_excel_terms(write_terms(tmp_path, text))


def test_old_format_sheets(workbook):
    wb, _ = workbook
    sav = wb["Krājkonti Uzņēmumi LV"]
    assert values(sav, 1) == ["Banka", "Min. summa", "Maks. summa", "Likme"]
    assert values(sav, 2) == ["Banka A", 100, None, 0.5]
    empty = wb["Noguldījumi Uzņēmumi ārpus LV"]  # lapa bez datiem — tikai galvene
    assert empty.max_row == 1 and values(empty, 1) == ["Banka", "Min. summa", "Maks. summa"]
