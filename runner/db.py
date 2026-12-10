"""VM datubāze data/likmes.db: banku saraksts ar pēdējo statusu, Excel lapas un bloķēšanas atzīmes.

Galvenā kopija ir DB. Pēc katras izmaiņas config/banks.csv un config/excel_lapas.csv tiek pārrakstīti
no DB, lai VM Git un rezerves kopijā paliek izmaiņu vēsture. Lietotne DB maina tikai ar runner/store.py
(likmes-cmd), kur saraksts un lapas tiek saglabāti vienā transakcijā.
"""
import csv
import hashlib
import io
import sqlite3
from datetime import datetime
from pathlib import Path

from scrapers.base import BANKS_COLUMNS, parse_banks
from scrapers.models import BankEntry, EntryResult

from . import locks
from .sheets import SHEETS_FILE, SheetDef, ensure_sheets_file, legacy_sheets, parse_sheets, sheets_csv

DB_FILE = "data/likmes.db"
BANKS_FILE = "config/banks.csv"
SHEETS_PATH = f"config/{SHEETS_FILE}"
HISTORY_DIR = "data/vesture"
NOT_RUN = "nav palaists"
STATUS_COLUMNS = ["banka", "statuss", "likmju_skaits", "kluda", "laiks"]
OUTPUT_COLUMNS = BANKS_COLUMNS + ["banka", "statuss", "likmju_skaits", "kļūda", "laiks"]
KEY = ["regcode", "url", "segments", "produkts", "skripts"]  # pēc šīm vērtībām statuss pieder rindai

SCHEMA = f"""CREATE TABLE IF NOT EXISTS bankas (
    id INTEGER PRIMARY KEY,
    {", ".join(f"{c} TEXT NOT NULL DEFAULT ''" for c in BANKS_COLUMNS)},
    banka TEXT NOT NULL DEFAULT '',
    statuss TEXT NOT NULL DEFAULT '{NOT_RUN}',
    likmju_skaits INTEGER NOT NULL DEFAULT 0,
    kluda TEXT NOT NULL DEFAULT '',
    laiks TEXT NOT NULL DEFAULT '')"""
SHEETS_SCHEMA = """CREATE TABLE IF NOT EXISTS excel_lapas (
    id INTEGER PRIMARY KEY,
    lapa TEXT NOT NULL UNIQUE COLLATE NOCASE,
    veids TEXT NOT NULL,
    termini TEXT NOT NULL DEFAULT '')"""


def connect(base: Path) -> sqlite3.Connection:
    """Atver DB. Pirmajā reizē ielasa config/ failus (un pēdējo statusu no vēstures), vecos formātus pārveido."""
    base = Path(base)
    path = base / DB_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=60)  # gaida, ja palaidiens vienlaikus raksta statusu
    conn.row_factory = sqlite3.Row
    for schema in (SCHEMA, SHEETS_SCHEMA, locks.SCHEMA):
        conn.execute(schema)
    changed = _upgrade_table(conn)  # pirms ierakstīšanas: vecai tabulai vēl nav jauno kolonnu
    if not conn.execute("SELECT 1 FROM excel_lapas LIMIT 1").fetchone():
        ensure_sheets_file(base / "config")  # pāreja: excel_termini.csv → excel_lapas.csv
        with conn:
            _write_sheets(conn, parse_sheets((base / SHEETS_PATH).read_text(encoding="utf-8-sig")))
        changed = True
    csv_path = base / BANKS_FILE
    if not conn.execute("SELECT 1 FROM bankas LIMIT 1").fetchone() and csv_path.exists():
        replace_banks(conn, upgrade_banks_text(csv_path.read_text(encoding="utf-8-sig")))
        _status_from_history(conn, base / HISTORY_DIR)
        changed = True
    if changed:
        export_csv(conn, base)  # Git kopija jaunajā formātā (commit — ar nākamo saglabāšanu)
    return conn


def upgrade_banks_text(text: str) -> str:
    """Vecais banks.csv (kolonna "baltija" vai bez tās) → kolonna "lapas" pēc vecajiem noteikumiem."""
    reader = csv.DictReader(io.StringIO(text.lstrip("﻿")))
    rows = list(reader)
    if "lapas" in (reader.fieldnames or []):
        return text
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(BANKS_COLUMNS)
    for r in rows:
        r = {k: (v or "").strip() for k, v in r.items()}
        r["lapas"] = ";".join(legacy_sheets(r.get("produkts", ""), r.get("segments", ""), r.get("valsts", ""),
                                            r.get("baltija", "")))
        writer.writerow([r.get(c, "") for c in BANKS_COLUMNS])
    return out.getvalue()


def _upgrade_table(conn: sqlite3.Connection) -> bool:
    """Veca DB tabula: kolonna "baltija" → "lapas"; pievieno kolonnu "nosaukums". True — tabula pārveidota."""
    columns = {r[1] for r in conn.execute("PRAGMA table_info(bankas)")}
    changed = False
    if "nosaukums" not in columns:
        with conn:
            conn.execute("ALTER TABLE bankas ADD COLUMN nosaukums TEXT NOT NULL DEFAULT ''")
        changed = True
    if "lapas" in columns:
        return changed
    baltija = "baltija" if "baltija" in columns else "''"
    with conn:
        conn.execute("ALTER TABLE bankas ADD COLUMN lapas TEXT NOT NULL DEFAULT ''")
        for row in conn.execute(f"SELECT id, produkts, segments, valsts, {baltija} AS b FROM bankas").fetchall():
            sheets = legacy_sheets(row["produkts"], row["segments"], row["valsts"], row["b"])
            conn.execute("UPDATE bankas SET lapas = ? WHERE id = ?", (";".join(sheets), row["id"]))
        if "baltija" in columns:
            conn.execute("ALTER TABLE bankas DROP COLUMN baltija")
    return True


def _status_from_history(conn: sqlite3.Connection, history: Path) -> None:
    """Pāreja no statuss_*.csv: katrai rindai — pēdējais statuss jebkurā palaidienā."""
    for path in sorted(history.glob("statuss_*.csv")):
        laiks = datetime.strptime(path.stem.removeprefix("statuss_"), "%Y-%m-%d_%H-%M-%S")
        with path.open(encoding="utf-8-sig", newline="") as f:
            for row in csv.DictReader(f):
                _set_status(conn, [row["regcode"], row["saite"], row["segments"], row["produkts"], row["skripts"]],
                            [row["banka"], row["statuss"], int(row["likmju_skaits"] or 0), row["kļūda"],
                             f"{laiks:%Y-%m-%d %H:%M}"])
    conn.commit()


def _set_status(conn: sqlite3.Connection, key: list, values: list) -> None:
    conn.execute(f"UPDATE bankas SET {', '.join(f'{c} = ?' for c in STATUS_COLUMNS)} "
                 f"WHERE {' AND '.join(f'{c} = ?' for c in KEY)}", [*values, *key])


def _rows(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    return conn.execute("SELECT * FROM bankas ORDER BY id").fetchall()


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


# ---------- Banku saraksts ----------

def read_entries(conn: sqlite3.Connection) -> list[BankEntry]:
    """Skrāpētājam: saraksts tādā pašā pārbaudē kā config/banks.csv."""
    return parse_banks(banks_csv(conn))


def banks_csv(conn: sqlite3.Connection) -> str:
    """Saraksta kolonnas CSV formātā — config/banks.csv saturs un kontrolsummas pamats."""
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(BANKS_COLUMNS)
    writer.writerows([row[c] for c in BANKS_COLUMNS] for row in _rows(conn))
    return out.getvalue()


def checksum(conn: sqlite3.Connection) -> str:
    return _sha(banks_csv(conn))


def table_csv(conn: sqlite3.Connection) -> str:
    """Visa tabula (saraksts + pēdējais statuss) lietotnei."""
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(OUTPUT_COLUMNS)
    writer.writerows([row[c] for c in BANKS_COLUMNS + STATUS_COLUMNS] for row in _rows(conn))
    return out.getvalue()


def write_banks(conn: sqlite3.Connection, entries: list[BankEntry]) -> None:
    """Aizvieto sarakstu atvērtā transakcijā; nemainītām rindām statuss saglabājas."""
    old = {tuple(row[c] for c in KEY): [row[c] for c in STATUS_COLUMNS] for row in _rows(conn)}
    conn.execute("DELETE FROM bankas")
    for e in entries:
        values = [e.regcode, e.url, e.segment, e.country, e.product, e.script, ";".join(e.sheets), e.product_name]
        status = old.get((e.regcode, e.url, e.segment, e.product, e.script), ["", NOT_RUN, 0, "", ""])
        conn.execute(f"INSERT INTO bankas ({', '.join(BANKS_COLUMNS + STATUS_COLUMNS)}) "
                     f"VALUES ({', '.join('?' * (len(BANKS_COLUMNS) + len(STATUS_COLUMNS)))})",
                     values + status)


def replace_banks(conn: sqlite3.Connection, text: str) -> None:
    """Aizvieto sarakstu (ValueError, ja tas nav derīgs) atsevišķā transakcijā."""
    entries = parse_banks(text)
    with conn:
        # Slēdzene jau pirms statusu nolasīšanas: citādi palaidiens starplaikā var ierakstīt jaunu
        # statusu, ko šeit pārrakstītu ar veco
        conn.execute("BEGIN IMMEDIATE")
        write_banks(conn, entries)


def update_status(conn: sqlite3.Connection, results: list[EntryResult], started: datetime) -> None:
    """Ieraksta palaidiena statusu; rindas, kas netika palaistas, nemainās."""
    with conn:
        for res in results:
            e = res.entry
            _set_status(conn, [e.regcode, e.url, e.segment, e.product, e.script],
                        [res.bank_name, res.status, len(res.rates), res.error or "", f"{started:%Y-%m-%d %H:%M}"])


# ---------- Excel lapas ----------

def read_sheets(conn: sqlite3.Connection) -> list[SheetDef]:
    rows = conn.execute("SELECT lapa, veids, termini FROM excel_lapas ORDER BY id").fetchall()
    return [SheetDef(r["lapa"], r["veids"], tuple(int(t) for t in r["termini"].split(";") if t)) for r in rows]


def sheets_text(conn: sqlite3.Connection) -> str:
    return sheets_csv(read_sheets(conn))


def sheets_checksum(conn: sqlite3.Connection) -> str:
    return _sha(sheets_text(conn))


def _write_sheets(conn: sqlite3.Connection, sheets: list[SheetDef]) -> None:
    """Aizvieto lapu sarakstu atvērtā transakcijā (secība = ievietošanas secība)."""
    conn.execute("DELETE FROM excel_lapas")
    conn.executemany("INSERT INTO excel_lapas (lapa, veids, termini) VALUES (?, ?, ?)",
                     [(s.title, s.kind, ";".join(map(str, s.terms))) for s in sheets])


def write_sheets(conn: sqlite3.Connection, text: str) -> None:
    _write_sheets(conn, parse_sheets(text))


def check_refs(conn: sqlite3.Connection) -> None:
    """Katrai rindas lapai jābūt lapu sarakstā un tā paša veida kā rindas produkts (ValueError)."""
    kinds = {s.title: s.kind for s in read_sheets(conn)}
    for n, row in enumerate(_rows(conn), start=2):  # 1. rinda ir galvene
        for title in (t.strip() for t in row["lapas"].split(";") if t.strip()):
            if title not in kinds:
                raise ValueError(f"banks.csv {n}. rinda: lapas „{title}” nav Excel lapu sarakstā")
            if kinds[title] != row["produkts"]:
                raise ValueError(f"banks.csv {n}. rinda: lapa „{title}” ir {kinds[title]} lapa, "
                                 f"bet rindas produkts ir {row['produkts']}")


def export_csv(conn: sqlite3.Connection, base: Path) -> None:
    """Git kopijas; newline="\\n": tas pats saturs (un Git vēsture) arī Windows datorā."""
    (Path(base) / BANKS_FILE).write_text(banks_csv(conn), encoding="utf-8", newline="\n")
    (Path(base) / SHEETS_PATH).write_text(sheets_text(conn), encoding="utf-8", newline="\n")
