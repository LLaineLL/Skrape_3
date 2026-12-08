"""Bloķēšanas atzīmes (26. funkcija): kurš lietotājs pašlaik labo skriptu, banku sarakstu vai Excel lapas.

Atzīmes ir DB tabulā bloki (data/likmes.db), lai „ieņemt, ja brīvs” notiek vienā transakcijā —
divi lietotāji nevar ieņemt vienu objektu vienlaikus. Atzīme beidzas pēc 60 min neaktivitātes;
katra darbība (labošanas sākums, tests, saglabāšana) to atjauno.
"""
import re
import sqlite3
from datetime import datetime, timedelta

SCHEMA = """CREATE TABLE IF NOT EXISTS bloki (
    objekts TEXT PRIMARY KEY,
    lietotajs TEXT NOT NULL,
    laiks TEXT NOT NULL)"""
TIMEOUT = timedelta(minutes=60)
OBJECT_RE = re.compile(r"scrapers/[a-z0-9_]+\.py|config/(banks|excel_lapas)\.csv")
BANKS_OBJECT = "config/banks.csv"
SHEETS_OBJECT = "config/excel_lapas.csv"


def _stamp(moment: datetime) -> str:
    return moment.isoformat(sep=" ", timespec="seconds")


def check_object(obj: str) -> str:
    if not OBJECT_RE.fullmatch(obj):
        raise ValueError(f"nederīgs objekts: {obj}")
    return obj


def holder(conn: sqlite3.Connection, obj: str, user: str, now: datetime | None = None) -> str:
    """Cits lietotājs, kuram ir aktīva atzīme ("" — nav). Neatver transakciju (der saglabāšanas iekšienē)."""
    since = _stamp((now or datetime.now()) - TIMEOUT)
    row = conn.execute("SELECT lietotajs FROM bloki WHERE objekts = ? AND laiks >= ?", (obj, since)).fetchone()
    return row[0] if row and row[0] != user else ""


def take(conn: sqlite3.Connection, obj: str, user: str, now: datetime | None = None) -> str:
    """Ieņem vai atjauno atzīmi. Atgriež tā lietotāja vārdu, kuram tā jau ir ("" — izdevās)."""
    now = now or datetime.now()
    with conn:
        conn.execute("BEGIN IMMEDIATE")
        other = holder(conn, check_object(obj), user, now)
        if other:
            return other
        conn.execute("INSERT OR REPLACE INTO bloki (objekts, lietotajs, laiks) VALUES (?, ?, ?)",
                     (obj, user, _stamp(now)))
    return ""


def release(conn: sqlite3.Connection, obj: str, user: str) -> None:
    """Noņem tikai paša lietotāja atzīmi."""
    with conn:
        conn.execute("DELETE FROM bloki WHERE objekts = ? AND lietotajs = ?", (obj, user))


def active(conn: sqlite3.Connection, now: datetime | None = None) -> list[tuple[str, str, str]]:
    """Aktīvās atzīmes: (objekts, lietotājs, laiks); beigušās tiek izdzēstas."""
    since = _stamp((now or datetime.now()) - TIMEOUT)
    with conn:
        conn.execute("DELETE FROM bloki WHERE laiks < ?", (since,))
    return [tuple(r) for r in conn.execute("SELECT objekts, lietotajs, laiks FROM bloki ORDER BY objekts")]
