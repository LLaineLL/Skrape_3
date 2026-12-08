"""Banku saraksts un katras rindas pēdējais statuss vienā SQLite tabulā data/likmes.db.

Galvenā kopija ir DB. Pēc katras saraksta izmaiņas config/banks.csv tiek pārrakstīts no DB
(tikai saraksta kolonnas), lai VM Git un rezerves kopijā paliek izmaiņu vēsture.

Palaišana (VM to dara likmes-cmd):
    python -m runner.db banks        # 1. rinda KONTROLSUMMA: ..., tālāk visa tabula CSV
    python -m runner.db save --autors "Vārds" --apraksts "..." --kontrolsumma <sha256>  < banks.csv
"""
import argparse
import csv
import hashlib
import io
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

from scrapers.base import BANKS_COLUMNS, parse_banks
from scrapers.models import BankEntry, EntryResult

from .sheets import ensure_sheets_file, legacy_sheets

DB_FILE = "data/likmes.db"
BANKS_FILE = "config/banks.csv"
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


def connect(base: Path) -> sqlite3.Connection:
    """Atver DB; ja tā ir tukša, pirmo reizi ielasa config/banks.csv un pēdējo statusu no vēstures."""
    path = Path(base) / DB_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=60)  # gaida, ja palaidiens vienlaikus raksta statusu
    conn.row_factory = sqlite3.Row
    conn.execute(SCHEMA)
    ensure_sheets_file(Path(base) / "config")  # pāreja: excel_termini.csv → excel_lapas.csv
    csv_path = Path(base) / BANKS_FILE
    if not conn.execute("SELECT 1 FROM bankas LIMIT 1").fetchone() and csv_path.exists():
        replace_banks(conn, upgrade_banks_text(csv_path.read_text(encoding="utf-8-sig")))
        _status_from_history(conn, Path(base) / HISTORY_DIR)
    elif _upgrade_table(conn):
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
    """Veca DB tabula (kolonna "baltija") → kolonna "lapas". True — tabula pārveidota."""
    columns = {r[1] for r in conn.execute("PRAGMA table_info(bankas)")}
    if "lapas" in columns:
        return False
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
    return hashlib.sha256(banks_csv(conn).encode("utf-8")).hexdigest()


def table_csv(conn: sqlite3.Connection) -> str:
    """Visa tabula (saraksts + pēdējais statuss) lietotnei."""
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(OUTPUT_COLUMNS)
    writer.writerows([row[c] for c in BANKS_COLUMNS + STATUS_COLUMNS] for row in _rows(conn))
    return out.getvalue()


def replace_banks(conn: sqlite3.Connection, text: str) -> None:
    """Aizvieto sarakstu (ValueError, ja tas nav derīgs); nemainītām rindām statuss saglabājas."""
    entries = parse_banks(text)
    with conn:
        # Slēdzene jau pirms statusu nolasīšanas: citādi palaidiens starplaikā var ierakstīt jaunu
        # statusu, ko šeit pārrakstītu ar veco
        conn.execute("BEGIN IMMEDIATE")
        old = {tuple(row[c] for c in KEY): [row[c] for c in STATUS_COLUMNS] for row in _rows(conn)}
        conn.execute("DELETE FROM bankas")
        for e in entries:
            values = [e.regcode, e.url, e.segment, e.country, e.product, e.script, ";".join(e.sheets)]
            status = old.get((e.regcode, e.url, e.segment, e.product, e.script), ["", NOT_RUN, 0, "", ""])
            conn.execute(f"INSERT INTO bankas ({', '.join(BANKS_COLUMNS + STATUS_COLUMNS)}) "
                         f"VALUES ({', '.join('?' * (len(BANKS_COLUMNS) + len(STATUS_COLUMNS)))})",
                         values + status)


def update_status(conn: sqlite3.Connection, results: list[EntryResult], started: datetime) -> None:
    """Ieraksta palaidiena statusu; rindas, kas netika palaistas, nemainās."""
    with conn:
        for res in results:
            e = res.entry
            _set_status(conn, [e.regcode, e.url, e.segment, e.product, e.script],
                        [res.bank_name, res.status, len(res.rates), res.error or "", f"{started:%Y-%m-%d %H:%M}"])


def export_csv(conn: sqlite3.Connection, base: Path) -> None:
    # newline="\n": tas pats saturs (un Git vēsture) arī Windows datorā
    (Path(base) / BANKS_FILE).write_text(banks_csv(conn), encoding="utf-8", newline="\n")


def save(base: Path, text: str, expected: str, author: str, message: str) -> str:
    """Saglabā lietotnes nosūtīto sarakstu un izveido commit. Atgriež izvades tekstu likmes-cmd."""
    from .git_sync import GitError, commit

    conn = connect(base)
    try:
        if checksum(conn) != expected:  # cits lietotājs mainījis sarakstu kopš nolasīšanas
            return "KONFLIKTS\n" + banks_csv(conn)
        try:
            replace_banks(conn, text)
        except (ValueError, KeyError) as e:
            return f"KĻŪDA: {e}"
        export_csv(conn, base)
    finally:
        conn.close()
    try:
        commit_id = commit(Path(base), author, message)
    except GitError as e:
        return f"KĻŪDA: commit neizdevās: {e}"
    return f"COMMIT: {commit_id}" if commit_id else "COMMIT: nav izmaiņu"


def main() -> None:
    from .run_all import app_dir

    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description="Banku saraksts SQLite tabulā")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("banks")
    s = sub.add_parser("save")
    s.add_argument("--autors", required=True)
    s.add_argument("--apraksts", required=True)
    s.add_argument("--kontrolsumma", required=True)
    args = parser.parse_args()

    if args.command == "banks":
        conn = connect(app_dir())
        print(f"KONTROLSUMMA: {checksum(conn)}\n{table_csv(conn)}", end="")
        conn.close()
        return
    text = sys.stdin.buffer.read().decode("utf-8-sig")
    out = save(app_dir(), text, args.kontrolsumma, args.autors, args.apraksts)
    print(out)
    sys.exit(0 if out.startswith(("COMMIT", "KONFLIKTS")) else 1)


if __name__ == "__main__":
    main()
