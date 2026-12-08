"""VM komandas lietotnei (runner/store.py, runner/locks.py): saglabāšana vienā transakcijā un atzīmes."""
import json
import shutil
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from runner import db, locks, store

ROOT = Path(__file__).resolve().parents[1]
BANKS, SHEETS = db.BANKS_FILE, db.SHEETS_PATH


@pytest.fixture
def base(tmp_path, monkeypatch):
    shutil.copytree(ROOT / "config", tmp_path / "config")
    monkeypatch.setattr("runner.git_sync.commit", lambda *a: "abc123")
    return tmp_path


def state(base):
    conn = db.connect(base)
    try:
        return {BANKS: (db.banks_csv(conn), db.checksum(conn)), SHEETS: (db.sheets_text(conn), db.sheets_checksum(conn))}
    finally:
        conn.close()


def test_sheets_imported_and_exported(base):
    (base / "config" / "excel_lapas.csv").unlink()  # nav — sākotnējās lapas (vecais formāts)
    text, _ = state(base)[SHEETS]
    assert text.splitlines()[1] == "Latvijas majsaimn kraj,krājkonts,"
    assert (base / "config" / "excel_lapas.csv").read_text(encoding="utf-8") == text
    code, out = store.run_command(base, ["sheets"])
    assert code == 0 and out.startswith("KONTROLSUMMA: ") and out.endswith(text)


def test_save_banks_checks_checksum(base):
    (text, old_sum) = state(base)[BANKS]
    new_text = "\n".join(text.splitlines()[:-1]) + "\n"  # bez pēdējās rindas
    assert store.save(base, {BANKS: (new_text, old_sum)}, "Laine", "dzēsta rinda") == "COMMIT: abc123"
    assert (base / "config" / "banks.csv").read_text(encoding="utf-8") == new_text
    assert store.save(base, {BANKS: (text, old_sum)}, "Kolēģis", "atpakaļ") == f"KONFLIKTS {BANKS}\n{new_text}"


def test_rename_sheet_with_rows_in_one_transaction(base):
    now = state(base)
    sheets = now[SHEETS][0].replace("Latvija majsaimn. term", "LV term")
    banks = now[BANKS][0].replace("Latvija majsaimn. term", "LV term")
    # Tikai lapas, bez rindām: rindās paliek vecais nosaukums → kļūda, nekas netiek mainīts
    out = store.save(base, {SHEETS: (sheets, now[SHEETS][1])}, "Laine", "x")
    assert out.startswith("KĻŪDA: banks.csv 3. rinda: lapas „Latvija majsaimn. term” nav")
    assert state(base) == now
    payload = json.dumps({"banks": banks, "lapas": sheets})
    code, out = store.run_command(base, ["save", "Laine", "pārdēvēta", now[BANKS][1], now[SHEETS][1]], payload)
    assert (code, out) == (0, "COMMIT: abc123")
    assert state(base)[SHEETS][0] == sheets and state(base)[BANKS][0] == banks
    assert (base / "config" / "excel_lapas.csv").read_text(encoding="utf-8") == sheets


def test_save_rejects_wrong_kind_and_conflict_of_sheets(base):
    now = state(base)
    banks = now[BANKS][0].replace("easySaver?language=LAT,Mājsaimniecība,LV,krājkonts,swedbank_krajkonts,"
                                  "Latvijas majsaimn kraj", "easySaver?language=LAT,Mājsaimniecība,LV,krājkonts,"
                                  "swedbank_krajkonts,Latvijas uznem")
    assert "ir noguldījums lapa" in store.save(base, {BANKS: (banks, now[BANKS][1])}, "Laine", "x")
    out = store.save(base, {SHEETS: (now[SHEETS][0], "0" * 64)}, "Laine", "x")
    assert out == f"KONFLIKTS {SHEETS}\n{now[SHEETS][0]}"
    assert store.run_command(base, ["save", "Laine", "x", "-", "-"], "{}")[0] == 2


def test_locks_take_renew_expire(base):
    conn = db.connect(base)
    t0 = datetime(2026, 12, 8, 10, 0)
    assert locks.take(conn, BANKS, "Laine", t0) == ""
    assert locks.take(conn, BANKS, "Kolēģis", t0 + timedelta(minutes=30)) == "Laine"
    assert locks.take(conn, BANKS, "Laine", t0 + timedelta(minutes=50)) == ""   # atjauno laiku
    assert locks.take(conn, BANKS, "Kolēģis", t0 + timedelta(minutes=100)) == "Laine"
    assert locks.take(conn, BANKS, "Kolēģis", t0 + timedelta(minutes=111)) == ""  # 60 min neaktivitātes
    assert locks.active(conn, t0 + timedelta(minutes=111)) == [(BANKS, "Kolēģis", "2026-12-08 11:51:00")]
    locks.release(conn, BANKS, "Laine")  # svešu atzīmi nenoņem
    assert locks.holder(conn, BANKS, "Laine", t0 + timedelta(minutes=112)) == "Kolēģis"
    with pytest.raises(ValueError):
        locks.take(conn, "data/likmes.db", "Laine")
    conn.close()


def test_save_refused_while_other_user_edits(base):
    assert store.run_command(base, ["lock", "Kolēģis", SHEETS]) == (0, "OK")
    assert store.run_command(base, ["lock", "Laine", SHEETS]) == (0, "AIZŅEMTS: Kolēģis")
    now = state(base)
    assert store.save(base, {SHEETS: now[SHEETS]}, "Laine", "x") == "BLOĶĒTS: Kolēģis"
    assert store.save(base, {SHEETS: now[SHEETS]}, "Kolēģis", "x") == "COMMIT: abc123"
    code, out = store.run_command(base, ["locks"])
    assert out.splitlines()[1].startswith(f"{SHEETS},Kolēģis,")
    store.run_command(base, ["unlock", "Kolēģis", SHEETS])
    assert store.run_command(base, ["locks"])[1] == "objekts,lietotajs,laiks\n"
