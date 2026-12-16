"""Palaidiena, vēstures un Excel testi (bez interneta)."""
from dataclasses import replace
from datetime import datetime

import pandas as pd
import pytest

from runner import manual, notify, run_all
from runner.export import build_excel
from runner.sheets import SheetDef
from runner.history import RATE_COLUMNS, rates_frame, save_run
from runner.registry import Registry, domain_name
from scrapers.base import ScrapeError
from scrapers.models import STATUS_ROBOT, BankEntry, EntryResult, Rate

LV_DEP = BankEntry("1", "https://a.lv", "Mājsaimniecība", "LV", "noguldījums", "a_noguldijums")
LT_SAV = BankEntry("LT", "https://www.b.lt/x", "Uzņēmums", "LT", "krājkonts", "b_krajkonts")


def make_rate(entry, term, value, min_amount=None):
    return Rate(entry.regcode, entry.country, entry.segment, entry.product, "P", "EUR",
                term, value, entry.url, min_amount=min_amount)


@pytest.fixture
def results():
    return [
        EntryResult(LV_DEP, "Banka A", [make_rate(LV_DEP, 12, 2.5, 100), make_rate(LV_DEP, 3, 2.0, 100)]),
        EntryResult(LT_SAV, "b.lt", [make_rate(LT_SAV, None, 1.25)]),
    ]


def test_full_run_only_excel_rows(tmp_path, monkeypatch):
    """Visu banku palaidiens skrāpē tikai Excel lapu rindas (rinda bez lapas — tikai ar roku);
    kļūda Excel lapas rindā — Excel netiek veidots."""
    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    (tmp_path / "config").mkdir()
    banks = (root / "config" / "banks.csv").read_text(encoding="utf-8")
    banks += "40000000000,https://x.lv,Mājsaimniecība,LV,noguldījums,x_noguldijums,\n"  # nav nevienā lapā
    (tmp_path / "config" / "banks.csv").write_text(banks, encoding="utf-8")
    (tmp_path / "config" / "excel_lapas.csv").write_text(
        (root / "config" / "excel_lapas.csv").read_text(encoding="utf-8"), encoding="utf-8")
    monkeypatch.setenv("APP_DIR", str(tmp_path))
    for key in ("SMTP_HOST", "EMAIL_TO"):
        monkeypatch.delenv(key, raising=False)
    failing, scraped = {"x_noguldijums"}, []

    def fake_scrape(entries, registry, *manual):
        scraped[:] = [e.script for e in entries]
        return [EntryResult(e, e.script, [] if e.script in failing else [make_rate(e, None if e.product == "krājkonts"
                                                                                     else 12, 2.0)],
                            "ScrapeError: x" if e.script in failing else None) for e in entries]
    monkeypatch.setattr(run_all, "scrape_all", fake_scrape)
    assert run_all.affects_excel(BankEntry("1", "u", "Mājsaimniecība", "LV", "noguldījums", "a",
                                           ("Latvija majsaimn. term",)), []) is False  # lapas nav sarakstā
    assert run_all.run() == 0  # rinda bez lapas netiek skrāpēta — Excel izveidots
    assert "x_noguldijums" not in scraped and len(scraped) == 5
    assert len(list((tmp_path / "output").glob("likmes_*.xlsx"))) == 1
    assert run_all.run(scripts=["x_noguldijums"]) == 1 and scraped == ["x_noguldijums"]  # ar roku — palaiž

    for f in (tmp_path / "output").glob("*.xlsx"):
        f.unlink()
    failing.add("citadele_krajkonts")  # Excel lapas rinda — Excel netiek veidots
    run_all.run()
    assert not list((tmp_path / "output").glob("likmes_*.xlsx"))


def test_domain_name():
    assert domain_name("https://www.swedbank.lt/private") == "swedbank.lt"


def test_registry_foreign_and_cache(tmp_path):
    reg = Registry(tmp_path / "cache.json")
    assert reg.bank_name(LT_SAV) == "b.lt"
    reg.cache["1"] = {"name": "Kešota banka", "saved": datetime.now().timestamp()}
    assert reg.bank_name(LV_DEP) == "Kešota banka"  # svaigs kešs — API netiek saukts


def test_save_run(tmp_path, results):
    rates_path, status_path = save_run(results, datetime(2026, 11, 20, 8, 0, 0), tmp_path)
    assert rates_path.name == "likmes_2026-11-20_08-00-00.csv"
    assert rates_path.read_bytes().startswith(b"\xef\xbb\xbf")  # UTF-8 ar BOM
    df = pd.read_csv(rates_path, encoding="utf-8-sig")
    assert list(df.columns) == RATE_COLUMNS and len(df) == 3
    status = pd.read_csv(status_path, encoding="utf-8-sig")
    assert list(status["statuss"]) == ["izdevās", "izdevās"]


def test_one_error_does_not_stop_others(tmp_path, monkeypatch):
    def fake_scrape(entry, session):
        if entry is LV_DEP:
            raise ScrapeError("lapa mainījusies")
        return [make_rate(entry, None, 1.0)]

    monkeypatch.setattr(run_all, "scrape_entry", fake_scrape)
    res = run_all.scrape_all([LV_DEP, LT_SAV], Registry(tmp_path / "c.json"))
    assert [r.ok for r in res] == [False, True]
    assert "lapa mainījusies" in res[0].error
    assert "Neizdevās: 1" in notify.summary_text(res)


def manual_lines(entry, when: str, rate="2.5", term="12"):
    return {manual.entry_key(entry): [dict(zip(manual.KEY, manual.entry_key(entry))) | {
        "paveids": "P", "termins_men": term, "likme": rate, "min_summa": "", "ievadits": when, "ievadija": "Anna"}]}


def test_manual_rows_skip_script(tmp_path, monkeypatch):
    """Rindai ar manuāli ievadītām likmēm skripts netiek palaists; statuss „Traucē robots”."""
    monkeypatch.setattr(run_all, "scrape_entry", lambda e, s: pytest.fail("skriptu nedrīkst palaist"))
    res = run_all.scrape_all([LV_DEP], Registry(tmp_path / "c.json"), manual_lines(LV_DEP, "2026-12-01 10:00"))
    assert res[0].ok and res[0].manual and res[0].status == STATUS_ROBOT
    assert [(r.term_months, r.rate) for r in res[0].rates] == [(12, 2.5)]
    assert "manuāli" in notify.summary_text(res)


def test_manual_rates_must_be_fresh_for_full_run(tmp_path, monkeypatch):
    """Visu banku skrāpēšanā vecas manuālās likmes ir kļūda (Excel netiek veidots) ar atgādinājumu."""
    lines = manual_lines(LV_DEP, "2026-12-01 10:00")
    old = run_all.scrape_all([LV_DEP], Registry(tmp_path / "c.json"), lines, datetime(2026, 12, 7, 6, 0))
    assert not old[0].ok and old[0].status == STATUS_ROBOT and "ievadi likmes no jauna" in old[0].error
    assert "jāievada manuāli" in notify.body_text(old, datetime(2026, 12, 7, 6, 0), None)
    fresh = run_all.scrape_all([LV_DEP], Registry(tmp_path / "c.json"), lines, datetime(2026, 11, 30, 6, 0))
    assert fresh[0].ok
    bad = run_all.scrape_all([LV_DEP], Registry(tmp_path / "c.json"), manual_lines(LV_DEP, "2026-12-01 10:00", "99"))
    assert not bad[0].ok and "nav derīgas" in bad[0].error  # tās pašas pārbaudes kā skriptam


def test_manual_same_day_and_excel_warning(tmp_path):
    """Likmes, kas ievadītas visu banku skrāpēšanas dienā, der arī tad, ja tajā dienā jau bija skrāpēšana;
    brīdinājumā — ievadīšanas laiks un iemesls, nevis ieteikums pievienot termiņu kolonnas."""
    entry = replace(LV_DEP, sheets=("Termiņi",))
    lines = manual_lines(entry, "2026-12-16 17:05")
    lines[manual.entry_key(entry)].append(lines[manual.entry_key(entry)][0] | {"termins_men": "120", "likme": "3"})
    since = datetime(2026, 12, 16, 17, 10)  # tās pašas dienas skrāpēšana pēc ievadīšanas
    res = run_all.scrape_all([entry], Registry(tmp_path / "c.json"), lines, since, since.date())
    assert res[0].ok and res[0].manual_note == "ievadītas manuāli 2026-12-16 17:05 (Anna)"
    assert not run_all.scrape_all([entry], Registry(tmp_path / "c.json"), lines, since,
                                  datetime(2026, 12, 17).date())[0].ok  # nākamajā dienā — no jauna
    assert "17:05 (Anna) — traucē robots" in notify.summary_text(res)
    [warning] = run_all.manual_warnings(res)
    assert warning.endswith("likmes ievadītas manuāli 2026-12-16 17:05 (Anna), jo bankas vietnei uzstādīta "
                            "aizsardzība pret robotiem")
    sheets = [SheetDef("Termiņi", "noguldījums", (12,))]
    assert run_all.excel_rates(res, sheets)["termiņš_mēn"].tolist() == [12]  # 120 mēn. — tikai vēsturē
    assert len(res[0].rates) == 2
    warnings = build_excel(run_all.excel_rates(res, sheets), tmp_path / "x.xlsx", sheets)
    assert not any("nav Excel kolonnās" in w for w in warnings)


def test_manual_file_and_last_full_run(tmp_path):
    groups = manual_lines(LV_DEP, "2026-12-01 10:00") | manual_lines(LT_SAV, "2026-12-01 10:05", "1", "")
    (tmp_path / "config").mkdir()
    (tmp_path / manual.MANUAL_FILE).write_text(manual.manual_csv(groups), encoding="utf-8")
    assert manual.read_manual(tmp_path) == groups
    assert manual.last_full_run(tmp_path) is None
    manual.save_full_run(tmp_path, datetime(2026, 12, 7, 6, 0, 12))
    assert manual.last_full_run(tmp_path) == datetime(2026, 12, 7, 6, 0)
    with pytest.raises(ValueError):
        manual.parse_manual("a,b\n1,2\n")
