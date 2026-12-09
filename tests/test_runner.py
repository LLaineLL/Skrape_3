"""Palaidiena, vēstures un Excel testi (bez interneta)."""
from datetime import datetime

import pandas as pd
import pytest

from runner import notify, run_all
from runner.history import RATE_COLUMNS, rates_frame, save_run
from runner.registry import Registry, domain_name
from scrapers.base import ScrapeError
from scrapers.models import BankEntry, EntryResult, Rate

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

    def fake_scrape(entries, registry):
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
