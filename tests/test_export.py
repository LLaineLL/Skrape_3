"""Excel faila struktūras testi (AGENTS.md „Rezultāts — Excel fails”, „Excel lapas”)."""
from dataclasses import replace
from pathlib import Path

import pandas as pd
import pytest
from openpyxl import load_workbook

from runner.export import build_excel
from runner.history import rates_frame
from runner.sheets import (LEGACY_TERMS_FILE, SHEETS_FILE, SheetDef, ensure_sheets_file, legacy_sheets, load_sheets,
                           parse_sheets, sheets_csv)
from scrapers.models import BankEntry, EntryResult, Rate

CONFIG_SHEETS = Path(__file__).resolve().parents[1] / "config" / SHEETS_FILE
LEGACY_TITLES = ["Latvijas majsaimn kraj", "Latvijas uznem", "Latvija majsaimn. term", "Baltija majsaimn",
                 "Krājkonti Uzņēmumi LV", "Noguldījumi Uzņēmumi ārpus LV", "Krājkonti Mājsaimn. ārpus LV",
                 "Krājkonti Uzņēmumi ārpus LV"]
LV_TERM_HEADER = ["KREDITIESTADE", "1 month", "3 months", "6 months", "9 months", "12 months",
                  "18 months", "24 months", "36 months", "48 months", "60 months"]

LV_HH_DEP = BankEntry("1", "https://a.lv", "Mājsaimniecība", "LV", "noguldījums", "a_noguldijums",
                      ("Latvija majsaimn. term",))
LV_BIZ_DEP = BankEntry("1", "https://a.lv/b", "Uzņēmums", "LV", "noguldījums", "a_noguldijums", ("Latvijas uznem",))
LV_HH_SAV = BankEntry("1", "https://a.lv/k", "Mājsaimniecība", "LV", "krājkonts", "a_krajkonts",
                      ("Latvijas majsaimn kraj",))
LV_BIZ_SAV = BankEntry("1", "https://a.lv/kb", "Uzņēmums", "LV", "krājkonts", "a_krajkonts",
                       ("Krājkonti Uzņēmumi LV",))
LT_HH_DEP = BankEntry("LT", "https://www.b.lt", "Mājsaimniecība", "LT", "noguldījums", "b_noguldijums",
                      ("Baltija majsaimn",))
EE_HH_DEP = BankEntry("EE", "https://www.c.ee", "Mājsaimniecība", "EE", "noguldījums", "c_noguldijums",
                      ("Baltija majsaimn",))


def rate(entry, term, value, variant="P", min_amount=None):
    return Rate(entry.regcode, entry.country, entry.segment, entry.product, variant, "EUR",
                term, value, entry.url, min_amount=min_amount)


def values(ws, row):
    return [c.value for c in ws[row]]


def make(tmp_path, results, sheets=None):
    path = tmp_path / "likmes.xlsx"
    warnings = build_excel(rates_frame(results), path, sheets or load_sheets(CONFIG_SHEETS))
    return load_workbook(path), warnings


@pytest.fixture
def workbook(tmp_path):
    results = [
        EntryResult(LV_HH_DEP, "Banka A", [rate(LV_HH_DEP, 3, 2.0), rate(LV_HH_DEP, 12, 2.5),
                                           rate(LV_HH_DEP, 2, 1.5)]),  # 2 mēn. LV lapā nav kolonnas
        EntryResult(LV_BIZ_DEP, "Banka A", [rate(LV_BIZ_DEP, 1, 1.7, min_amount=500),
                                            rate(LV_BIZ_DEP, 48, 2.6, min_amount=1000)]),
        EntryResult(LV_HH_SAV, "Banka A", [rate(LV_HH_SAV, None, 2.0, variant="Krājrīks")]),
        EntryResult(LV_BIZ_SAV, "Banka A", [rate(LV_BIZ_SAV, None, 0.5, variant="Biznesa krājkonts")]),
        EntryResult(LT_HH_DEP, "b.lt", [rate(LT_HH_DEP, 2, 1.1), rate(LT_HH_DEP, 120, 3.0)]),
        EntryResult(EE_HH_DEP, "c.ee", [rate(EE_HH_DEP, 60, 2.9)]),
    ]
    return make(tmp_path, results)


def test_sheet_names_and_order(workbook):
    """Lapas — no excel_lapas.csv tajā pašā secībā, „Info” vienmēr pēdējā."""
    wb, _ = workbook
    assert wb.sheetnames == LEGACY_TITLES + ["Info"]
    assert all(len(name) <= 31 for name in wb.sheetnames)


def test_savings_sheets(workbook):
    wb, _ = workbook
    assert values(wb["Latvijas majsaimn kraj"], 1) == ["KREDITIESTADE", "Nosaukums", "Procentu likme"]
    assert values(wb["Latvijas majsaimn kraj"], 2) == ["Banka A", "Krājrīks", 2.0]
    assert values(wb["Krājkonti Uzņēmumi LV"], 2) == ["Banka A", "Biznesa krājkonts", 0.5]


def test_savings_name_from_bank_row(tmp_path):
    """Rindas kolonna "nosaukums" aizstāj PAVEIDS krājkontu lapā un vēsturē; vecā vēsturē bez tās — paveids."""
    named = replace(LV_HH_SAV, product_name="Krājkonts EUR")
    rates = rates_frame([EntryResult(named, "Banka A", [rate(named, None, 2.0, variant="Krājrīks")])])
    assert rates[["paveids", "nosaukums"]].values.tolist() == [["Krājrīks", "Krājkonts EUR"]]
    wb, _ = make(tmp_path, [EntryResult(named, "Banka A", [rate(named, None, 2.0, variant="Krājrīks")])])
    assert values(wb["Latvijas majsaimn kraj"], 2) == ["Banka A", "Krājkonts EUR", 2.0]
    path = tmp_path / "vecais.xlsx"
    build_excel(rates.drop(columns="nosaukums"), path, load_sheets(CONFIG_SHEETS))
    assert values(load_workbook(path)["Latvijas majsaimn kraj"], 2) == ["Banka A", "Krājrīks", 2.0]


def test_deposit_sheets(workbook):
    wb, _ = workbook
    hh = wb["Latvija majsaimn. term"]
    assert values(hh, 1) == LV_TERM_HEADER
    assert values(hh, 2) == ["Banka A", None, 2.0, None, None, 2.5, None, None, None, None, None]
    biz = wb["Latvijas uznem"]
    assert values(biz, 2) == ["Banka A", 1.7, None, None, None, None, None, None, None, 2.6, None]
    baltic = wb["Baltija majsaimn"]
    assert values(baltic, 1)[:3] == ["KREDITIESTADE", "1 month", "2 months"]
    assert [values(baltic, r)[0] for r in (2, 3)] == ["b.lt", "c.ee"]  # pēc bankas nosaukuma
    empty = wb["Noguldījumi Uzņēmumi ārpus LV"]  # lapa bez datiem — tikai galvene
    assert empty.max_row == 1 and values(empty, 1)[0] == "KREDITIESTADE"


def test_info_sheet_describes_all_sheets(workbook):
    ws = workbook[0]["Info"]
    assert values(ws, 1) == ["VEIDS", "KREDITIESTADE", "MIN_SUMMA", "SAIKNE"]
    assert [values(ws, r) for r in range(2, ws.max_row + 1)] == [
        ["Latvijas majsaimn kraj", "Banka A", "Krājkonti", "https://a.lv/k"],
        ["Latvijas uznem", "Banka A", 500, "https://a.lv/b"],         # mazākā min. summa
        ["Latvija majsaimn. term", "Banka A", None, "https://a.lv"],  # min. summa lapā nav norādīta
        ["Baltija majsaimn", "b.lt", None, "https://www.b.lt"],
        ["Baltija majsaimn", "c.ee", None, "https://www.c.ee"],
        ["Krājkonti Uzņēmumi LV", "Banka A", "Krājkonti", "https://a.lv/kb"],
    ]


def test_terms_outside_columns_are_warned(workbook):
    _, warnings = workbook
    assert len(warnings) == 2
    assert any("Latvija majsaimn. term" in w and "[2]" in w for w in warnings)
    assert any("Baltija majsaimn" in w and "[120]" in w for w in warnings)


def test_row_in_several_sheets_and_custom_sheets(tmp_path):
    """Lietotāja lapas: viena rinda var būt vairākās lapās; nezināma lapa vai cits veids — brīdinājums."""
    sheets = [SheetDef("Mani noguldījumi", "noguldījums", (1, 2)), SheetDef("Visi", "noguldījums", (2,)),
              SheetDef("Krājkonti", "krājkonts")]
    entry = BankEntry("1", "https://a.lv", "Mājsaimniecība", "LV", "noguldījums", "a_noguldijums",
                      ("Mani noguldījumi", "Visi", "Krājkonti", "Nav tādas"))
    wb, warnings = make(tmp_path, [EntryResult(entry, "Banka A", [rate(entry, 2, 1.5)])], sheets)
    assert wb.sheetnames == ["Mani noguldījumi", "Visi", "Krājkonti", "Info"]
    assert values(wb["Mani noguldījumi"], 2) == ["Banka A", None, 1.5]
    assert values(wb["Visi"], 2) == ["Banka A", 1.5]
    assert wb["Krājkonti"].max_row == 1
    assert any("Nav tādas" in w for w in warnings) and any("krājkonts lapa" in w for w in warnings)


def test_user_row_order_in_sheet(tmp_path):
    """„lapa:N” kolonnā "lapas" nosaka banku secību lapā un Info; bez vietas — beigās pēc nosaukuma."""
    sheets = [SheetDef("Visi", "noguldījums", (12,))]
    a, b, c = (BankEntry(r, f"https://{r}.lv", "Mājsaimniecība", "LV", "noguldījums", "x", (s,))
               for r, s in (("1", "Visi:2"), ("2", "Visi:1"), ("3", "Visi")))
    results = [EntryResult(e, n, [rate(e, 12, 2.0)]) for e, n in ((a, "A"), (b, "B"), (c, "AA"))]
    wb, _ = make(tmp_path, results, sheets)
    assert [values(wb["Visi"], r)[0] for r in (2, 3, 4)] == ["B", "A", "AA"]
    assert [values(wb["Info"], r)[1] for r in (2, 3, 4)] == ["B", "A", "AA"]


def test_same_bank_twice_with_different_scripts(tmp_path):
    """Vienai bankai lapā var būt divas rindas, ja skripti atšķiras (piem., Krājkase un Krājkonts)."""
    kase = replace(LV_HH_SAV, url="https://a.lv/kase", script="a_krajkase")
    wb, _ = make(tmp_path, [EntryResult(LV_HH_SAV, "Banka A", [rate(LV_HH_SAV, None, 2.0, variant="Krājkonts")]),
                            EntryResult(kase, "Banka A", [rate(kase, None, 1.0, variant="Krājkase")])])
    ws = wb["Latvijas majsaimn kraj"]
    assert sorted(values(ws, r)[1] for r in (2, 3)) == ["Krājkase", "Krājkonts"]
    info = [values(wb["Info"], r) for r in range(2, wb["Info"].max_row + 1)]
    assert sorted(r[3] for r in info) == ["https://a.lv/k", "https://a.lv/kase"]


def test_same_script_twice_in_sheet_is_error(tmp_path):
    other = replace(LV_HH_SAV, url="https://a.lv/k2")
    with pytest.raises(ValueError, match="gaidīta 1 likme"):
        make(tmp_path, [EntryResult(LV_HH_SAV, "Banka A", [rate(LV_HH_SAV, None, 2.0)]),
                        EntryResult(other, "Banka A", [rate(other, None, 1.0)])])


def test_info_only_banks_with_rates_in_sheet(tmp_path):
    """Ja bankai lapā nav nevienas likmes (termiņi ārpus kolonnām), Info tai rindas nav."""
    sheets = [SheetDef("Īsie", "noguldījums", (1, 3)), SheetDef("Garie", "noguldījums", (12,))]
    entry = BankEntry("1", "https://a.lv", "Mājsaimniecība", "LV", "noguldījums", "a_noguldijums", ("Īsie", "Garie"))
    wb, _ = make(tmp_path, [EntryResult(entry, "Banka A", [rate(entry, 12, 2.5)])], sheets)
    assert values(wb["Īsie"], 2) == ["Banka A", None, None]  # lapas saturs nemainās
    assert [values(wb["Info"], r) for r in range(2, wb["Info"].max_row + 1)] == [
        ["Garie", "Banka A", None, "https://a.lv"]]


def test_old_history_without_sheets_column(tmp_path):
    """Vecā vēsture (kolonna "baltija", nav "lapas"): lapas pēc vecajiem noteikumiem."""
    lv = BankEntry("1", "https://a.lv", "Mājsaimniecība", "LV", "noguldījums", "a_noguldijums")
    rates = rates_frame([EntryResult(lv, "Banka A", [rate(lv, 12, 2.5)]),
                         EntryResult(LT_HH_DEP, "b.lt", [rate(LT_HH_DEP, 12, 3.0)])])
    rates = rates.drop(columns="lapas").assign(baltija=["jā", ""])
    path = tmp_path / "likmes.xlsx"
    build_excel(rates, path, load_sheets(CONFIG_SHEETS))
    wb = load_workbook(path)
    assert [r[0] for r in wb["Baltija majsaimn"].iter_rows(min_row=2, values_only=True)] == ["Banka A", "b.lt"]
    assert values(wb["Latvija majsaimn. term"], 2)[0] == "Banka A"


@pytest.mark.parametrize("product, segment, country, baltija, expected", [
    ("noguldījums", "Mājsaimniecība", "LV", "", ["Latvija majsaimn. term"]),
    ("noguldījums", "Mājsaimniecība", "LV", "jā", ["Latvija majsaimn. term", "Baltija majsaimn"]),
    ("noguldījums", "Mājsaimniecība", "LT", "", ["Baltija majsaimn"]),
    ("noguldījums", "Mājsaimniecība", "LT", "nē", []),
    ("krājkonts", "Uzņēmums", "EE", None, ["Krājkonti Uzņēmumi ārpus LV"]),
])
def test_legacy_sheets(product, segment, country, baltija, expected):
    assert legacy_sheets(product, segment, country, baltija) == expected


def test_parse_sheets_roundtrip():
    sheets = load_sheets(CONFIG_SHEETS)
    assert [s.title for s in sheets] == LEGACY_TITLES
    assert parse_sheets(sheets_csv(sheets)) == sheets
    assert parse_sheets("lapa,veids,termini\nA,noguldījums,12; 3;1\nB,krājkonts,5\n") == [
        SheetDef("A", "noguldījums", (1, 3, 12)), SheetDef("B", "krājkonts")]  # krājkontam termiņi neder


@pytest.mark.parametrize("text, message", [
    ("lapa,veids,termini\nA,noguldījums,1;x\n", "veseliem mēnešiem"),
    ("lapa,veids,termini\nA,noguldījums,0\n", "veseliem mēnešiem"),
    ("lapa,veids,termini\nA,noguldījums,1;1\n", "atkārtojas"),
    ("lapa,veids,termini\nA,noguldījums,\n", "veseliem mēnešiem"),
    ("lapa,veids,termini\nA,kredīts,1\n", "veids"),
    ("lapa,veids,termini\nA,krājkonts,\na,krājkonts,\n", "atkārtojas"),
    ("lapa,veids,termini\nInfo,krājkonts,\n", "Info"),
    ("lapa,veids,termini\nA:B,krājkonts,\n", "nedrīkst"),
    (f"lapa,veids,termini\n{'x' * 32},krājkonts,\n", "31"),
    ("lapa,termini\nA,1\n", "kolonnas"),
])
def test_parse_sheets_errors(text, message):
    with pytest.raises(ValueError, match=message):
        parse_sheets(text)


def test_sheets_file_from_old_terms(tmp_path):
    """Pāreja: excel_lapas.csv no vecā excel_termini.csv (lietotāja termiņi saglabājas), vecais tiek dzēsts."""
    (tmp_path / LEGACY_TERMS_FILE).write_text("lapa,termini\nLatvijas uznem,1;2\nLatvija majsaimn. term,x\n",
                                              encoding="utf-8")
    assert ensure_sheets_file(tmp_path)
    sheets = {s.title: s for s in load_sheets(tmp_path / SHEETS_FILE)}
    assert list(sheets) == LEGACY_TITLES
    assert sheets["Latvijas uznem"].terms == (1, 2)
    assert sheets["Latvija majsaimn. term"].terms == (1, 3, 6, 9, 12, 18, 24, 36, 48, 60)  # kļūdaina — noklusējums
    assert sheets["Baltija majsaimn"].terms[:3] == (1, 2, 3)
    assert not (tmp_path / LEGACY_TERMS_FILE).exists()
    assert not ensure_sheets_file(tmp_path)  # otrreiz neko nemaina


def test_rates_frame_keeps_sheets():
    df = rates_frame([EntryResult(LV_HH_DEP, "Banka A", [rate(LV_HH_DEP, 3, 2.0)])])
    assert isinstance(df, pd.DataFrame) and df["lapas"].tolist() == ["Latvija majsaimn. term"]
