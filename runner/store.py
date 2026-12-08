"""VM komandas lietotnei (izsauc likmes-cmd): banku saraksts, Excel lapas, saglabāšana ar commit, atzīmes.

    python -m runner.store banks                    # 1. rinda KONTROLSUMMA: ..., tālāk saraksts ar statusu
    python -m runner.store sheets                   # 1. rinda KONTROLSUMMA: ..., tālāk Excel lapas
    python -m runner.store save AUTORS APRAKSTS KS_BANKS KS_LAPAS < {"banks": csv, "lapas": csv}
    python -m runner.store lock|unlock AUTORS OBJEKTS
    python -m runner.store locks                    # aktīvās atzīmes CSV

save: saraksts un lapas vienā transakcijā (KS — kontrolsumma nolasīšanas brīdī vai "-", ja nesūta).
"""
import csv
import io
import json
import sys
from pathlib import Path

from . import db, locks

COMMANDS = ("banks", "sheets", "save", "lock", "unlock", "locks")


def _current(conn, obj: str) -> str:
    return db.banks_csv(conn) if obj == db.BANKS_FILE else db.sheets_text(conn)


def save(base: Path, files: dict[str, tuple[str, str]], author: str, message: str) -> str:
    """files — {db.BANKS_FILE / db.SHEETS_PATH: (jaunais CSV teksts, kontrolsumma)}. Atgriež izvades tekstu."""
    from .git_sync import GitError, commit

    conn = db.connect(base)
    try:
        with conn:
            conn.execute("BEGIN IMMEDIATE")  # pārbaude un ierakstīšana — viena transakcija
            sums = {db.BANKS_FILE: db.checksum(conn), db.SHEETS_PATH: db.sheets_checksum(conn)}
            for obj, (_, expected) in files.items():
                if sums[obj] != expected:  # cits lietotājs mainījis kopš nolasīšanas
                    return f"KONFLIKTS {obj}\n{_current(conn, obj)}"
                other = locks.holder(conn, obj, author)
                if other:
                    return f"BLOĶĒTS: {other}"
            try:
                if db.SHEETS_PATH in files:
                    db.write_sheets(conn, files[db.SHEETS_PATH][0])
                if db.BANKS_FILE in files:
                    db.write_banks(conn, db.parse_banks(files[db.BANKS_FILE][0]))
                db.check_refs(conn)
            except (ValueError, KeyError) as e:
                conn.rollback()
                return f"KĻŪDA: {e}"
        db.export_csv(conn, base)
    finally:
        conn.close()
    try:
        commit_id = commit(Path(base), author, message)
    except GitError as e:
        return f"KĻŪDA: commit neizdevās: {e}"
    return f"COMMIT: {commit_id}" if commit_id else "COMMIT: nav izmaiņu"


def _locks_csv(rows: list[tuple]) -> str:
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(["objekts", "lietotajs", "laiks"])
    writer.writerows(rows)
    return out.getvalue()


def run_command(base: Path, argv: list[str], stdin: str = "") -> tuple[int, str]:
    """Izpilda komandu; (izejas kods, izvade). To pašu izmanto testu VM atdarinājums."""
    cmd, args = argv[0], argv[1:]
    conn = None
    try:
        if cmd in ("banks", "sheets", "locks") and not args:
            conn = db.connect(base)
            if cmd == "banks":
                return 0, f"KONTROLSUMMA: {db.checksum(conn)}\n{db.table_csv(conn)}"
            if cmd == "sheets":
                return 0, f"KONTROLSUMMA: {db.sheets_checksum(conn)}\n{db.sheets_text(conn)}"
            return 0, _locks_csv(locks.active(conn))
        if cmd in ("lock", "unlock") and len(args) == 2 and args[0].strip():
            conn = db.connect(base)
            obj = locks.check_object(args[1])
            if cmd == "unlock":
                locks.release(conn, obj, args[0])
                return 0, "OK"
            other = locks.take(conn, obj, args[0])
            return 0, f"AIZŅEMTS: {other}" if other else "OK"
        if cmd == "save" and len(args) == 4 and args[0].strip():
            data = json.loads(stdin or "{}")
            files = {obj: (data[key], expected) for key, obj, expected in
                     (("banks", db.BANKS_FILE, args[2]), ("lapas", db.SHEETS_PATH, args[3])) if expected != "-"}
            if not files or any(not isinstance(text, str) for text, _ in files.values()):
                return 2, "KĻŪDA: nav ko saglabāt"
            out = save(base, files, args[0], args[1])
            return (0 if out.startswith(("COMMIT", "KONFLIKTS", "BLOĶĒTS")) else 1), out
    except (ValueError, KeyError) as e:
        return 1, f"KĻŪDA: {e}"
    finally:
        if conn is not None:
            conn.close()
    return 2, f"Nederīga komanda: {' '.join(argv)}"


def main() -> None:
    from .run_all import app_dir

    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    stdin = sys.stdin.buffer.read().decode("utf-8-sig") if sys.argv[1:2] == ["save"] else ""
    code, out = run_command(app_dir(), sys.argv[1:] or ["?"], stdin)
    print(out, end="" if out.endswith("\n") else "\n")
    sys.exit(code)


if __name__ == "__main__":
    main()
