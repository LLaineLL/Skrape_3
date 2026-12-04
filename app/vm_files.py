"""Skripti un config/ faili VM: nolasīšana, Git vēsture, nosūtīšana ar commit un rezerves kopiju.

Funkcijas 11, 14, 19, 27, 30. Pirms rakstīšanas salīdzina kontrolsummu, lai nepārrakstītu
cita lietotāja izmaiņas, kas VM notikušas kopš faila nolasīšanas.
"""
import difflib
import hashlib
import html
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import pandas as pd

from sync.backup import BackupResult, push_snapshot
from sync.vm import VMError

COMMON_MODULES = ("__init__.py", "base.py", "models.py", "_veidne.py")  # atjaunina „Atjaunināt VM kodu”
ROOT = Path(__file__).resolve().parents[1]
GIT_SEP = "\x1f"

last_backup: BackupResult | None = None  # rāda sadaļā „Iestatījumi”


class ConflictError(Exception):
    """Fails VM mainījies kopš nolasīšanas — nosūtīšana atteikta."""

    def __init__(self, rel: str, vm_text: str) -> None:
        super().__init__(f"Fails {rel} VM ir mainījies kopš tā nolasīšanas (to labojis cits lietotājs). "
                         "Nosūtīšana atteikta — pārlādē failu un salīdzini versijas.")
        self.rel, self.vm_text = rel, vm_text


@dataclass
class SaveResult:
    commit: str | None
    backup: BackupResult | None


def checksum(data: bytes | None) -> str:
    return "" if data is None else hashlib.sha256(data).hexdigest()


def read_file(vm, rel: str) -> tuple[str, str]:
    """Faila teksts un kontrolsumma (vēlākai pārbaudei pirms nosūtīšanas)."""
    data = vm.read_bytes(rel)
    return data.decode("utf-8-sig"), checksum(data)


def bank_scripts(vm) -> list[str]:
    """Banku skripti scrapers/ mapē (bez .py), bez kopīgajiem moduļiem."""
    return [n[:-3] for n in vm.listdir("scrapers") if n.endswith(".py") and n not in COMMON_MODULES]


def scripts_overview(scripts: list[str], status: pd.DataFrame) -> pd.DataFrame:
    """Katram skriptam — banks.csv rindas, kas to izmanto, un pēdējā palaidiena statuss."""
    rows = []
    for name in scripts:
        used = status[status["skripts"] == name]
        if name.endswith("_common"):
            state = "palīgfails"
        elif used.empty:
            state = "netiek izmantots"
        elif (used["statuss"] == "kļūda").any():
            state = "kļūda"
        elif (used["statuss"] == "izdevās").all():
            state = "izdevās"
        else:
            state = "nav palaists"
        uses = "; ".join(f"{b} ({p}, {s})" for b, p, s in zip(used["banka"], used["produkts"], used["segments"]))
        rows.append({"skripts": f"{name}.py", "statuss": state, "banks.csv rindas": uses})
    return pd.DataFrame(rows, columns=["skripts", "statuss", "banks.csv rindas"])


def validate_text(loader: Callable[[Path], object], text: str) -> str:
    """Pārbauda CSV saturu ar to pašu funkciju, ko izmanto skrāpētājs. Atgriež kļūdu vai ""."""
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "fails.csv"
        path.write_text(text, encoding="utf-8")
        try:
            loader(path)
        except (ValueError, KeyError) as e:
            return str(e)
    return ""


def tracked_snapshot(vm) -> dict[str, bytes]:
    """Visi VM Git sekotie faili (scrapers/, config/, .gitignore) — rezerves kopijai."""
    result = vm.run(["git", "ls-files", "-z"], timeout=60)
    if not result.ok:
        raise VMError(f"Neizdevās nolasīt VM Git failu sarakstu: {result.err}")
    return {rel: vm.read_bytes(rel) for rel in result.out.split("\0") if rel}


def backup_now(vm, author: str, message: str) -> BackupResult:
    global last_backup
    try:
        last_backup = push_snapshot(tracked_snapshot(vm), author, message)
    except (VMError, FileNotFoundError) as e:
        last_backup = BackupResult(False, f"Rezerves kopija neizdevās: {e}")
    return last_backup


def commit(vm, author: str, message: str) -> str | None:
    result = vm.likmes_cmd("commit", author, message)
    if not result.ok or "KĻŪDA" in result.out:
        raise VMError(f"Commit VM neizdevās: {result.out or result.err}")
    line = result.out.strip().splitlines()[-1] if result.out.strip() else ""
    return None if "nav izmaiņu" in line else line.removeprefix("COMMIT:").strip()


def save_files(vm, files: dict[str, tuple[str, str | None]], author: str, message: str) -> SaveResult:
    """files — {ceļš: (jaunais teksts, kontrolsumma nolasīšanas brīdī vai None jaunam failam)}."""
    if not author.strip():
        raise VMError("Ievadi savu vārdu (augšā labajā stūrī) — tas būs commit autors")
    for rel, (_, expected) in files.items():  # vispirms pārbauda visus, tad raksta
        try:
            current = vm.read_bytes(rel)
        except FileNotFoundError:
            current = None
        if checksum(current) != (expected or ""):
            raise ConflictError(rel, current.decode("utf-8-sig") if current else "")
    for rel, (text, _) in files.items():
        vm.write_text(rel, text)
    commit_id = commit(vm, author, message)
    return SaveResult(commit_id, backup_now(vm, author, message) if commit_id else None)


def git_log(vm, rel: str) -> pd.DataFrame:
    result = vm.run(["git", "log", "--date=format:%Y-%m-%d %H:%M",
                     f"--format=%h{GIT_SEP}%ad{GIT_SEP}%an{GIT_SEP}%s", "--", rel], timeout=60)
    rows = [line.split(GIT_SEP) for line in result.out.splitlines() if line.count(GIT_SEP) == 3]
    return pd.DataFrame(rows, columns=["versija", "laiks", "autors", "apraksts"])


def git_show(vm, rev: str, rel: str) -> str:
    result = vm.run(["git", "show", f"{rev}:{rel}"], timeout=60)
    if not result.ok:
        raise VMError(f"Versiju {rev} nevar nolasīt: {result.err}")
    return result.out


def diff_html(old: str, new: str, old_label: str, new_label: str) -> str:
    """Divu versiju salīdzinājums blakus (tikai mainītās vietas ar 3 rindu kontekstu)."""
    if old == new:
        return "<p>Versijas ir vienādas.</p>"
    table = difflib.HtmlDiff(tabsize=4).make_table(  # garās rindas lauž pārlūks (styles.css)
        old.splitlines(), new.splitlines(), html.escape(old_label), html.escape(new_label),
        context=True, numlines=3)
    return f'<div class="diff-wrap">{table}</div>'


def update_vm_code(vm, author: str) -> tuple[list[str], BackupResult | None]:
    """Nosūta kopīgos moduļus un runner/; banku skriptus un config/ — tikai, ja VM to vēl nav."""
    sent = []
    on_vm = set(vm.listdir("scrapers"))
    for path in sorted((ROOT / "scrapers").glob("*.py")):
        if path.name in COMMON_MODULES or path.name not in on_vm:
            vm.write_bytes(f"scrapers/{path.name}", path.read_bytes())
            sent.append(f"scrapers/{path.name}")
    for path in sorted((ROOT / "runner").glob("*.py")):
        vm.write_bytes(f"runner/{path.name}", path.read_bytes())
        sent.append(f"runner/{path.name}")
    config_on_vm = set(vm.listdir("config"))
    for path in sorted((ROOT / "config").glob("*.csv")):
        if path.name not in config_on_vm:
            vm.write_bytes(f"config/{path.name}", path.read_bytes())
            sent.append(f"config/{path.name}")
    message = "Atjaunināts VM kods (kopīgie moduļi)"
    commit_id = commit(vm, author, message)  # runner/ Git neseko; commit tikai, ja mainījās scrapers/
    return sent, (backup_now(vm, author, message) if commit_id else None)
