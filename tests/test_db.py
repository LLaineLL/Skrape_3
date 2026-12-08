"""Banku saraksta un statusa SQLite tabulas testi (runner/db.py)."""
import shutil
import sqlite3
from datetime import datetime
from pathlib import Path

import pytest

from runner import db
from runner.history import save_run
from scrapers.base import load_banks
from scrapers.models import EntryResult, Rate

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def base(tmp_path):
    shutil.copytree(ROOT / "config", tmp_path / "config")
    return tmp_path


def ok(entry, name="Banka") -> EntryResult:
    return EntryResult(entry, name, [Rate(entry.regcode, entry.country, entry.segment, entry.product,
                                          "P", "EUR", None, 1.0, entry.url)])


def test_migration_reads_csv_and_last_status(base):
    entries = load_banks(base / "config" / "banks.csv")
    save_run([ok(entries[0], "Swedbank")], datetime(2026, 12, 1, 6, 0), base / "data" / "vesture")
    save_run([EntryResult(entries[0], "Swedbank", error="ScrapeError: x")], datetime(2026, 12, 2, 6, 0),
             base / "data" / "vesture")
    conn = db.connect(base)
    assert db.read_entries(conn) == entries
    rows = conn.execute("SELECT statuss, kluda, laiks FROM bankas ORDER BY id").fetchall()
    assert tuple(rows[0]) == ("kļūda", "ScrapeError: x", "2026-12-02 06:00")
    assert rows[1]["statuss"] == db.NOT_RUN
    conn.close()


def test_replace_keeps_status_of_unchanged_rows(base):
    conn = db.connect(base)
    entries = db.read_entries(conn)
    db.update_status(conn, [ok(e) for e in entries], datetime(2026, 12, 3, 6, 0))
    text = db.banks_csv(conn).replace(entries[0].url, "https://www.cits.lv/")
    db.replace_banks(conn, text)
    status = [r["statuss"] for r in conn.execute("SELECT statuss FROM bankas ORDER BY id")]
    assert status[0] == db.NOT_RUN and set(status[1:]) == {"izdevās"}
    with pytest.raises(ValueError):
        db.replace_banks(conn, text.replace("Uzņēmums", "Firma"))
    conn.close()


def test_replace_locks_before_reading_status(base, monkeypatch):
    """Kamēr saraksts tiek aizvietots, palaidiens nevar ierakstīt statusu (tas pagaida, nevis pazūd)."""
    conn = db.connect(base)
    text = db.banks_csv(conn)
    other = sqlite3.connect(base / db.DB_FILE, timeout=0)  # kā palaidiens, bet bez gaidīšanas
    blocked, real_rows = [], db._rows

    def rows_while_run_writes(c):
        try:
            other.execute("UPDATE bankas SET statuss = 'izdevās'")
            other.commit()
        except sqlite3.OperationalError:  # database is locked
            blocked.append(True)
        return real_rows(c)

    monkeypatch.setattr(db, "_rows", rows_while_run_writes)
    db.replace_banks(conn, text)
    other.close()
    conn.close()
    assert blocked


def test_save_checks_checksum_and_exports_csv(base, monkeypatch):
    monkeypatch.setattr("runner.git_sync.commit", lambda *a: "abc123")
    conn = db.connect(base)
    old_sum, text = db.checksum(conn), db.banks_csv(conn)
    conn.close()
    new_text = "\n".join(text.splitlines()[:-1]) + "\n"  # bez pēdējās rindas
    assert db.save(base, new_text, old_sum, "Laine", "dzēsta rinda") == "COMMIT: abc123"
    assert (base / "config" / "banks.csv").read_text(encoding="utf-8") == new_text
    assert db.save(base, text, old_sum, "Kolēģis", "atpakaļ").startswith("KONFLIKTS\n" + new_text)


OLD_CSV = ("regcode,url,segments,valsts,produkts,skripts,baltija\n"
           "1,https://a.lv,Mājsaimniecība,LV,noguldījums,a_noguldijums,jā\n"
           "LT,https://b.lt,Mājsaimniecība,LT,krājkonts,b_krajkonts,\n")


def test_old_csv_and_terms_are_upgraded(tmp_path):
    """Pāreja: vecais banks.csv (kolonna "baltija") un excel_termini.csv → kolonna "lapas" un excel_lapas.csv."""
    config = tmp_path / "config"
    config.mkdir()
    (config / "banks.csv").write_text(OLD_CSV, encoding="utf-8")
    (config / "excel_termini.csv").write_text("lapa,termini\nLatvijas uznem,1;2\n", encoding="utf-8")
    conn = db.connect(tmp_path)
    lv, lt = db.read_entries(conn)
    assert lv.sheets == ("Latvija majsaimn. term", "Baltija majsaimn")
    assert lt.sheets == ("Krājkonti Mājsaimn. ārpus LV",)
    assert (config / "excel_lapas.csv").exists() and not (config / "excel_termini.csv").exists()
    conn.close()


def test_old_table_is_upgraded(base):
    """Pāreja: veca DB tabula ar kolonnu "baltija" → "lapas"; statuss saglabājas, banks.csv pārrakstīts."""
    path = base / db.DB_FILE
    path.parent.mkdir(parents=True)
    old = sqlite3.connect(path)
    old.execute("CREATE TABLE bankas (id INTEGER PRIMARY KEY, regcode TEXT NOT NULL DEFAULT '', "
                "url TEXT NOT NULL DEFAULT '', segments TEXT NOT NULL DEFAULT '', valsts TEXT NOT NULL DEFAULT '', "
                "produkts TEXT NOT NULL DEFAULT '', skripts TEXT NOT NULL DEFAULT '', "
                "baltija TEXT NOT NULL DEFAULT '', banka TEXT NOT NULL DEFAULT '', "
                "statuss TEXT NOT NULL DEFAULT 'nav palaists', likmju_skaits INTEGER NOT NULL DEFAULT 0, "
                "kluda TEXT NOT NULL DEFAULT '', laiks TEXT NOT NULL DEFAULT '')")
    old.execute("INSERT INTO bankas (regcode, url, segments, valsts, produkts, skripts, baltija, statuss) "
                "VALUES ('LT', 'https://b.lt', 'Mājsaimniecība', 'LT', 'noguldījums', 'b_noguldijums', 'nē', 'izdevās')")
    old.commit()
    old.close()
    conn = db.connect(base)
    columns = {r[1] for r in conn.execute("PRAGMA table_info(bankas)")}
    assert "lapas" in columns and "baltija" not in columns
    [row] = conn.execute("SELECT lapas, statuss FROM bankas").fetchall()
    assert tuple(row) == ("", "izdevās")  # baltija=nē — nevienā lapā
    assert (base / "config" / "banks.csv").read_text(encoding="utf-8").splitlines()[0].endswith(",lapas")
    conn.close()