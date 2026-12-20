"""Skripti, banku saraksts un Excel lapas VM: nolasīšana, nosūtīšana ar commit un rezerves kopiju.

Funkcijas 11, 14, 19, 27, 30. Pirms rakstīšanas salīdzina kontrolsummu, lai nepārrakstītu
cita lietotāja izmaiņas, kas VM notikušas kopš faila nolasīšanas.
"""
import ast
import hashlib
import io
import json
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import pandas as pd

from runner.manual import MANUAL_FILE, Groups, parse_manual
from runner.sheets import LEGACY_TERMS_FILE, SHEETS_FILE, SheetDef, parse_sheets
from scrapers import models
from scrapers.base import BANKS_COLUMNS
from sync.backup import BackupResult, push_snapshot
from sync.vm import VMError
import vm_locks
from vm_locks import list_locks

COMMON_MODULES = ("__init__.py", "base.py", "models.py", "_veidne.py")  # atjaunina „Atjaunināt VM kodu”
ROOT = Path(__file__).resolve().parents[1]
SHEETS_PATH = f"config/{SHEETS_FILE}"

last_backup: BackupResult | None = None  # rāda sadaļā „Iestatījumi”


class BlockedError(VMError):
    """Objektu pašlaik labo cits lietotājs (bloķēšanas atzīme VM)."""

    def __init__(self, who: str, what: str = "Šo failu") -> None:
        super().__init__(f"{what} pašlaik labo {who} — saglabāt nevar. Mēģini vēlāk vai sazinies ar {who}.")
        self.who = who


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


def _with_checksum(result, what: str) -> tuple[str, str]:
    """likmes-cmd izvade „KONTROLSUMMA: …\n<CSV>” → (CSV, kontrolsumma)."""
    first, _, body = result.out.partition("\n")
    if not result.ok or not first.startswith("KONTROLSUMMA:"):
        raise vm_locks.cmd_error(f"Neizdevās nolasīt {what} no VM", result)
    return body, first.removeprefix("KONTROLSUMMA:").strip()


def read_sheets(vm) -> tuple[list[SheetDef], str]:
    """Excel lapu saraksts no VM DB un kontrolsumma (pārbaudei pirms nosūtīšanas)."""
    text, sheets_checksum = _with_checksum(vm.likmes_cmd("sheets", timeout=60), "rezultātu tabulu sarakstu")
    return parse_sheets(text), sheets_checksum


def bank_scripts(vm) -> list[str]:
    """Banku skripti scrapers/ mapē (bez .py), bez kopīgajiem moduļiem."""
    return [n[:-3] for n in vm.listdir("scrapers") if n.endswith(".py") and n not in COMMON_MODULES]


def script_product(source: str) -> str | None:
    """Skripta konstante PRODUCT, nolasīta no teksta (skripts netiek izpildīts)."""
    return script_constant(source, "PRODUCT")


def script_variants(vm, names: list[str]) -> dict[str, str]:
    """Katra skripta pašreizējais PAVEIDS (no VM faila, vienā komandā) — redzams uzreiz pēc skripta labošanas."""
    found = vm.read_many([f"scrapers/{n}.py" for n in names])
    out = {}
    for rel, data in found.items():
        value = script_constant(data.decode("utf-8", errors="replace"), "PAVEIDS")
        if value:
            out[rel.removeprefix("scrapers/").removesuffix(".py")] = value
    return out


def script_constant(source: str, name: str) -> str | None:
    """Skripta teksta konstante (piem., PRODUCT, PAVEIDS), nolasīta bez skripta izpildes."""
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return None
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == name for t in node.targets):
            if isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
                return node.value.value
            if isinstance(node.value, ast.Name):  # piem., PRODUCT = PRODUCT_SAVINGS
                value = getattr(models, node.value.id, None)
                return value if isinstance(value, str) else None
    return None


def read_manual(vm) -> tuple[Groups, str | None]:
    """Manuāli ievadītās likmes (config/manualas_likmes.csv) un kontrolsumma (None — faila VM vēl nav)."""
    try:
        text, file_checksum = read_file(vm, MANUAL_FILE)
    except FileNotFoundError:
        return {}, None
    try:
        return parse_manual(text), file_checksum
    except ValueError as e:  # bojāts fails — paziņojums, nevis lietotnes kļūda
        raise VMError(str(e)) from e


def product_problems(vm, banks: pd.DataFrame, overrides: dict[str, str] | None = None,
                     manual_keys: set | None = None) -> str:
    """Pārbauda, vai katras banks.csv rindas skripts paredzēts tieši šīs rindas produktam.

    overrides — {skripts: teksts} vēl nenosūtītiem skriptiem (labotiem vai jauniem).
    manual_keys — rindas, kuru likmes ievada manuāli (tām skripta VM vēl var nebūt); None — nolasa no VM.
    """
    problems = []
    products = {name: script_product(text) for name, text in (overrides or {}).items()}
    if manual_keys is None:
        manual_keys = set(read_manual(vm)[0])
    for n, row in enumerate(banks.itertuples(index=False), start=2):  # 1. rinda ir galvene
        if row.skripts not in products:
            try:
                products[row.skripts] = script_product(vm.read_text(f"scrapers/{row.skripts}.py"))
            except FileNotFoundError:
                products[row.skripts] = FileNotFoundError
        product = products[row.skripts]
        if product is FileNotFoundError and (row.regcode, row.url, row.segments, row.produkts,
                                             row.skripts) in manual_keys:
            continue  # likmes ievada manuāli; skriptu var uzrakstīt vēlāk
        if product is FileNotFoundError:
            problems.append(f"banks.csv {n}. rinda: skripts {row.skripts}.py VM nav atrasts")
        elif product is None:
            problems.append(f"banks.csv {n}. rinda: skriptā {row.skripts}.py nav konstantes PRODUCT — tas nav bankas skripts")
        elif product != row.produkts:
            problems.append(f"banks.csv {n}. rinda: skripts {row.skripts}.py paredzēts produkta veidam „{product}”, "
                            f"bet produkta veids ir „{row.produkts}”")
    return "; ".join(problems)


def _imports(source: str) -> set[str]:
    """Bankas palīgfaili, ko skripts importē (`from .<nosaukums> import ...`)."""
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return set()
    return {n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.level == 1 and n.module}


BANKS_FILE = "config/banks.csv"  # Git kopija; galvenā kopija ir VM data/likmes.db


def banks_table(vm) -> tuple[pd.DataFrame, str]:
    """Banku saraksts ar pēdējo statusu no VM DB un saraksta kontrolsumma (pārbaudei pirms nosūtīšanas)."""
    body, banks_checksum = _with_checksum(vm.likmes_cmd("banks", timeout=60), "banku sarakstu")
    df = pd.read_csv(io.StringIO(body), dtype=str, keep_default_na=False)
    missing = [c for c in BANKS_COLUMNS if c not in df.columns]
    if missing:  # VM vēl ir vecā koda versija — skaidrs paziņojums, nevis lietotnes kļūda
        raise VMError(f"Banku sarakstā nav kolonnas {', '.join(missing)}. {vm_locks.OLD_VM}")
    return df, banks_checksum


def read_banks_file(vm) -> tuple[str, str]:
    """Banku saraksts kā CSV teksts (tikai saraksta kolonnas) un kontrolsumma."""
    df, banks_checksum = banks_table(vm)
    return df.reindex(columns=BANKS_COLUMNS).to_csv(index=False, lineterminator="\n"), banks_checksum


def _commit_id(result) -> str | None:
    if not result.ok or "KĻŪDA" in result.out:
        raise vm_locks.cmd_error("Commit VM neizdevās", result)
    line = result.out.strip().splitlines()[-1] if result.out.strip() else ""
    return None if "nav izmaiņu" in line else line.removeprefix("COMMIT:").strip()


CONFIG_FILES = {BANKS_FILE: "banks", SHEETS_PATH: "lapas"}  # glabājas VM DB, nevis kā faili


def save_config(vm, files: dict[str, tuple[str, str]], author: str, message: str) -> str | None:
    """Nosūta banku sarakstu un/vai Excel lapas uz VM DB vienā transakcijā ar commit.

    VM pārbauda kontrolsummas un bloķēšanas atzīmes, rindu un lapu atbilstību un pārraksta config/ kopijas.
    """
    payload = json.dumps({CONFIG_FILES[rel]: text for rel, (text, _) in files.items()}, ensure_ascii=False)
    sums = [files[rel][1] if rel in files else "-" for rel in (BANKS_FILE, SHEETS_PATH)]
    result = vm.likmes_cmd("save", author, message, *sums, input=payload)
    first, _, rest = result.out.partition("\n")
    if first.startswith("KONFLIKTS"):
        raise ConflictError(first.removeprefix("KONFLIKTS").strip() or BANKS_FILE, rest)
    if first.startswith("BLOĶĒTS:"):
        raise BlockedError(first.removeprefix("BLOĶĒTS:").strip(), "Banku sarakstu vai rezultātu tabulas")
    return _commit_id(result)


def delete_problem(vm, name: str) -> str:
    """Kāpēc skriptu nedrīkst dzēst ("" — drīkst): kopīgais modulis vai cits skripts to importē."""
    if f"{name}.py" in COMMON_MODULES or name not in bank_scripts(vm):
        return f"{name}.py nav bankas skripts — to dzēst nevar"
    users = [s for s in bank_scripts(vm) if s != name and name in _imports(vm.read_text(f"scrapers/{s}.py"))]
    if users:
        return f"{name}.py importē {', '.join(u + '.py' for u in users)} — to dzēst nevar"
    return ""


def script_rows(vm, name: str) -> tuple[pd.DataFrame, str]:
    """Saraksta rindas, kas izmanto skriptu (indekss = rindas nr. banks.csv), un saraksta kontrolsumma."""
    banks, banks_checksum = banks_table(vm)
    banks.index = banks.index + 2  # 1. rinda ir galvene
    return banks[banks["skripts"] == name], banks_checksum


def delete_script(vm, rel: str, expected: str, banks_expected: str, author: str, message: str) -> SaveResult:
    """Dzēš skriptu un banks.csv rindas, kas to izmanto, — viens commit VM, pēc tam rezerves kopija.

    expected, banks_expected — skripta un banks.csv kontrolsummas brīdī, kad lietotājs redzēja apstiprinājumu.
    """
    if not author.strip():
        raise VMError("Ievadi savu vārdu (augšā labajā stūrī — „Mainīt”) — tas būs commit autors")
    name = rel.removeprefix("scrapers/").removesuffix(".py")
    problem = delete_problem(vm, name)
    if problem:
        raise VMError(problem)
    current = vm.read_bytes(rel)
    if checksum(current) != expected:
        raise ConflictError(rel, current.decode("utf-8-sig"))
    text, banks_checksum = read_banks_file(vm)
    if banks_checksum != banks_expected:
        raise ConflictError(BANKS_FILE, text)
    check_script_locks(vm, [rel], author)
    banks = pd.read_csv(io.StringIO(text), dtype=str, keep_default_na=False)
    keep = banks[banks["skripts"] != name].to_csv(index=False, lineterminator="\n")
    vm.remove(rel)
    try:  # saraksta saglabāšanas commit iekļauj arī skripta dzēšanu
        commit_id = save_config(vm, {BANKS_FILE: (keep, banks_expected)}, author, message)
    except Exception:
        vm.write_bytes(rel, current)  # saraksts netika mainīts — skripts atpakaļ
        raise
    return SaveResult(commit_id, backup_now(vm, author, message) if commit_id else None)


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
    return _commit_id(vm.likmes_cmd("commit", author, message))


def check_script_locks(vm, rels: list[str], author: str) -> None:
    """Skriptu, ko labo cits lietotājs, nedrīkst pārrakstīt (BlockedError)."""
    held = list_locks(vm)
    for rel in rels:
        if rel in held and held[rel][0] != author:
            raise BlockedError(held[rel][0], f"Skriptu {rel.removeprefix('scrapers/')}")


def save_files(vm, files: dict[str, tuple[str, str | None]], author: str, message: str) -> SaveResult:
    """files — {ceļš: (jaunais teksts, kontrolsumma nolasīšanas brīdī vai None jaunam failam)}.

    Banku saraksts un Excel lapas netiek rakstīti pa SFTP: tie nonāk VM DB ar save_config (tajā pašā commit).
    """
    if not author.strip():
        raise VMError("Ievadi savu vārdu (augšā labajā stūrī — „Mainīt”) — tas būs commit autors")
    config = {rel: v for rel, v in files.items() if rel in CONFIG_FILES}
    scripts = [rel for rel in files if rel not in CONFIG_FILES]
    if scripts:
        check_script_locks(vm, scripts, author)
    previous: dict[str, bytes | None] = {}
    for rel in scripts:  # vispirms pārbauda visus, tad raksta
        expected = files[rel][1]
        try:
            previous[rel] = vm.read_bytes(rel)
        except FileNotFoundError:
            previous[rel] = None
        if checksum(previous[rel]) != (expected or ""):
            raise ConflictError(rel, previous[rel].decode("utf-8-sig") if previous[rel] else "")
    for rel in previous:
        vm.write_text(rel, files[rel][0])
    if not config:
        commit_id = commit(vm, author, message)
    else:
        try:
            commit_id = save_config(vm, config, author, message)
        except Exception:  # saraksts netika saglabāts — atjauno arī pārējos failus
            for rel, data in previous.items():
                if data is None:
                    vm.remove(rel)
                else:
                    vm.write_bytes(rel, data)
            raise
    return SaveResult(commit_id, backup_now(vm, author, message) if commit_id else None)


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
    if LEGACY_TERMS_FILE in config_on_vm:  # lapu sarakstu no vecā termiņu faila izveido VM (runner/db.py)
        config_on_vm.add(SHEETS_FILE)
    for path in sorted((ROOT / "config").glob("*.csv")):
        if path.name not in config_on_vm:
            vm.write_bytes(f"config/{path.name}", path.read_bytes())
            sent.append(f"config/{path.name}")
    message = "Atjaunināts VM kods (kopīgie moduļi)"
    commit_id = commit(vm, author, message)  # runner/ Git neseko; commit tikai, ja mainījās scrapers/
    return sent, (backup_now(vm, author, message) if commit_id else None)
