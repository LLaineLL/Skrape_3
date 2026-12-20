"""Analītika (16.): dati tikai no Excel failiem, iekrāsotās izmaiņas un MI rīku grafiki."""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))

import analytics  # noqa: E402
import excel_data  # noqa: E402
import tools  # noqa: E402
from runner.export import build_excel  # noqa: E402
from runner.history import rates_frame  # noqa: E402
from runner.sheets import SheetDef  # noqa: E402
from scrapers.models import BankEntry, EntryResult, Rate  # noqa: E402
from tests.fake_vm import FakeVM  # noqa: E402

SHEETS = [SheetDef("Term", "noguldījums", (3, 12)), SheetDef("Kraj", "krājkonts")]
DEP_A = BankEntry("1", "https://a.lv", "Mājsaimniecība", "LV", "noguldījums", "a_noguldijums", ("Term",))
DEP_B = BankEntry("2", "https://b.lv", "Mājsaimniecība", "LV", "noguldījums", "b_noguldijums", ("Term",))
SAV_A = BankEntry("1", "https://a.lv/k", "Mājsaimniecība", "LV", "krājkonts", "a_krajkonts", ("Kraj",),
                  "Krājkonts EUR")


def rate(entry, term, value, variant="P"):
    return Rate(entry.regcode, entry.country, entry.segment, entry.product, variant, "EUR", term, value, entry.url)


def excel(root: Path, day: str, a3: float, b12: float | None, sav: float) -> None:
    results = [EntryResult(DEP_A, "Banka A", [rate(DEP_A, 3, a3), rate(DEP_A, 12, 2.5)]),
               EntryResult(DEP_B, "Banka B", [rate(DEP_B, 12, b12)] if b12 is not None else []),
               EntryResult(SAV_A, "Banka A", [rate(SAV_A, None, sav, "Krājrīks")])]
    build_excel(rates_frame(results), root / "output" / f"likmes_{day}.xlsx", SHEETS)


@pytest.fixture
def vm(tmp_path):
    excel_data._cache.clear()
    excel(tmp_path, "2026-12-01", 2.0, None, 1.0)
    excel(tmp_path, "2026-12-08", 2.25, 2.7, 1.0)
    return FakeVM(tmp_path)


def test_excel_read_back(vm):
    data = excel_data.load_results(vm)
    assert excel_data.files(data) == ["likmes_2026-12-08.xlsx", "likmes_2026-12-01.xlsx"]
    assert excel_data.sheets(data, "likmes_2026-12-08.xlsx") == ["Term", "Kraj"]  # bez „Info”
    table = excel_data.wide(data, "likmes_2026-12-08.xlsx", "Term")
    assert list(table.columns) == ["KREDITIESTADE", "3 months", "12 months"]
    assert table.set_index("KREDITIESTADE").loc["Banka B", "12 months"] == 2.7
    kraj = excel_data.wide(data, "likmes_2026-12-08.xlsx", "Kraj")
    assert kraj.iloc[0].tolist() == ["Banka A", "Krājkonts EUR", 1.0]  # rindas nosaukums, ne PAVEIDS


def test_wide_keeps_file_order(tmp_path):
    """Rindas analītikā tādā secībā kā Excel failā (lietotāja ▲/▼), nevis pēc alfabēta."""
    excel_data._cache.clear()
    b_first = BankEntry("2", "https://b.lv", "Mājsaimniecība", "LV", "noguldījums", "b_noguldijums", ("Term:1",))
    a_last = BankEntry("1", "https://a.lv", "Mājsaimniecība", "LV", "noguldījums", "a_noguldijums", ("Term:2",))
    results = [EntryResult(a_last, "A banka", [rate(a_last, 3, 2.0)]),
               EntryResult(b_first, "Z banka", [rate(b_first, 12, 2.5)])]
    build_excel(rates_frame(results), tmp_path / "output" / "likmes_2026-12-16.xlsx", SHEETS)
    data = excel_data.load_results(FakeVM(tmp_path))
    assert excel_data.wide(data, "likmes_2026-12-16.xlsx", "Term")["KREDITIESTADE"].tolist() == ["Z banka", "A banka"]


def test_same_bank_twice_in_sheet(tmp_path):
    """Divas vienas bankas rindas lapā (dažādi skripti) analītikā nesaplūst."""
    excel_data._cache.clear()
    kase = BankEntry("1", "https://a.lv/kase", "Mājsaimniecība", "LV", "krājkonts", "a_krajkase", ("Kraj",))
    results = [EntryResult(SAV_A, "Banka A", [rate(SAV_A, None, 1.0, "Krājrīks")]),
               EntryResult(kase, "Banka A", [rate(kase, None, 0.5, "Krājkase")])]
    build_excel(rates_frame(results), tmp_path / "output" / "likmes_2026-12-16.xlsx", SHEETS)
    data = excel_data.load_results(FakeVM(tmp_path))
    kraj = excel_data.wide(data, "likmes_2026-12-16.xlsx", "Kraj")
    assert sorted(kraj["KREDITIESTADE"]) == ["Banka A", "Banka A — Krājkonts EUR"]


def test_compare_marks_changed_and_new(vm):
    data = excel_data.load_results(vm)
    changed = excel_data.compare(data, "likmes_2026-12-08.xlsx", "likmes_2026-12-01.xlsx", "Term")
    marks = {(r.banka, r.kolonna): r.bija for r in changed.itertuples()}
    assert marks[("Banka A", "3 months")] == 2.0          # mainījusies
    assert ("Banka B", "12 months") in marks              # jauna
    assert ("Banka A", "12 months") not in marks          # nemainīga
    assert excel_data.compare(data, "likmes_2026-12-08.xlsx", "likmes_2026-12-01.xlsx", "Kraj").empty
    html = analytics.table_html(excel_data.wide(data, "likmes_2026-12-08.xlsx", "Term"), changed)
    assert html.count('class="num changed"') == 2 and 'title="bija 2"' in html


def test_tools_default_to_newest_and_previous(vm):
    item = tools.result_table(vm, "term")  # lapas nosaukums bez reģistra
    assert item["title"] == "Term — 2026-12-08 pret 2026-12-01"
    assert "Banka A, 3 months: 2 → 2.25" in item["summary"]
    assert "Excel faili (jaunākais pirmais): 2026-12-08, 2026-12-01" in tools.results_overview(vm)


def test_anomalies_latest_against_previous(vm, tmp_path):
    """Lielas izmaiņas (≥ 0,5 p.p.), pazudušas likmes, neticamas likmes, termiņu līkne; mazas izmaiņas — nav."""
    small = tools.find_anomalies(vm)  # 2026-12-08 pret 2026-12-01: 3 months +0,25 — nav anomālija
    # Banka B parādījās — jauns produkts sarakstā „Produktu izmaiņas”, nevis anomālija
    assert small["title"] == "Produktu izmaiņas — 2026-12-08 pret 2026-12-01"
    assert small["summary"].startswith("Anomāliju nav") and "Term — Banka B: jauns produkts" in small["summary"]
    assert "Produktu izmaiņas pret iepriekšējo failu" in small["html"]
    excel(tmp_path, "2026-12-15", 4.0, None, 12.0)  # 3 m. +1,75; B pazudusi; krājkonts 12 %
    excel_data._cache.clear()
    item = tools.find_anomalies(vm)
    assert item["title"] == "Anomālijas — 2026-12-15 pret 2026-12-08"
    s = item["summary"]
    assert "Term — Banka A, 3 months: liela izmaiņa — 2.25 → 4 (+1.75 p.p.)" in s
    assert "Term — Banka B: produkta vairs nav" in s and s.index("Produktu izmaiņas") < s.index("Banka B")
    assert "Kraj — Banka A, Procentu likme: neticama likme — 12 % (ārpus 0–10 %)" in s
    assert "Term — Banka A, 12 months: termiņu līkne — likme 2.5 — par 1.5 p.p. zemāka nekā 3 months (4)" in s
    assert "<table" in item["html"] and "≥ 0.5 p.p." in s


def test_charts(vm):
    history = tools.chart_history(vm, "Term", "12", banks="banka a")
    assert history["html"].count('"mode":"lines+markers"') == 1 and "2026-12-01 2.5" in history["summary"]
    bars = tools.chart_banks(vm, "Term", "12 months")
    assert bars["summary"].startswith("Banka B 2.7; Banka A 2.5")
    terms = tools.chart_terms(vm, "Term", date="2026-12-08")
    assert "Banka A: 3 mēn. 2.25, 12 mēn. 2.5" in terms["summary"]


@pytest.mark.parametrize("call, message", [
    (lambda vm: tools.chart_banks(vm, "Nav", "12"), "Ir: Term; Kraj"),
    (lambda vm: tools.chart_banks(vm, "Term", "24"), "Ir: 3 months; 12 months"),
    (lambda vm: tools.chart_history(vm, "Term", "12", banks="Swedbank"), "Ir: Banka A; Banka B"),
    (lambda vm: tools.chart_terms(vm, "Kraj"), "krājkontu tabula"),
    (lambda vm: tools.result_table(vm, "Term", date="2025-01-01"), "Ir: 2026-12-08, 2026-12-01"),
])
def test_bad_parameters_list_valid_values(vm, call, message):
    with pytest.raises(ValueError, match=message):
        call(vm)
