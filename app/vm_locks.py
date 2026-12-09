"""Bloķēšanas atzīmes VM DB (26. funkcija): kurš pašlaik labo skriptu, banku sarakstu vai Excel lapas.

Atzīmes glabā VM (runner/locks.py); šeit — tikai likmes-cmd izsaukumi.
"""
import csv
import io

from runner.locks import BANKS_OBJECT, SHEETS_OBJECT
from sync.vm import VMError

LABELS = {BANKS_OBJECT: "Banku sarakstu", SHEETS_OBJECT: "Rezultātu tabulu sarakstu"}
OLD_VM = ("VM kods ir vecāks par lietotni. Atjaunini VM: iekopē runner/, scrapers/, vm/ "
          "un palaid sudo bash vm/setup.sh")


def cmd_error(what: str, result) -> VMError:
    """likmes-cmd kļūda; vecā likmes-cmd uz nezināmu komandu atbild ar „Lietošana: …”."""
    text = "\n".join(t for t in (result.out.strip(), (result.err or "").strip()) if t)
    return VMError(f"{what}: {OLD_VM}" if "Lietošana:" in text else f"{what}: {text}")


def label(obj: str) -> str:
    """Kā objektu nosaukt paziņojumā: „Skriptu x.py”, „Banku sarakstu”…"""
    return LABELS.get(obj, f"Skriptu {obj.removeprefix('scrapers/')}")


def take_lock(vm, user: str, obj: str) -> str:
    """Ieņem vai atjauno atzīmi. Atgriež tā lietotāja vārdu, kuram tā jau ir ("" — izdevās)."""
    result = vm.likmes_cmd("lock", user, obj)
    out = result.out.strip()
    if not result.ok or not (out == "OK" or out.startswith("AIZŅEMTS:")):
        raise cmd_error("Neizdevās izveidot bloķēšanas atzīmi", result)
    return "" if out == "OK" else out.removeprefix("AIZŅEMTS:").strip()


def release_lock(vm, user: str, obj: str) -> None:
    result = vm.likmes_cmd("unlock", user, obj)
    if not result.ok:
        raise cmd_error("Neizdevās noņemt bloķēšanas atzīmi", result)


def list_locks(vm) -> dict[str, tuple[str, str]]:
    """Aktīvās atzīmes: {objekts: (lietotājs, laiks)}."""
    result = vm.likmes_cmd("locks", timeout=60)
    if not result.ok:
        raise cmd_error("Neizdevās nolasīt bloķēšanas atzīmes", result)
    return {r["objekts"]: (r["lietotajs"], r["laiks"]) for r in csv.DictReader(io.StringIO(result.out))}


def other_holder(locks: dict, obj: str, user: str) -> str:
    """Teksts „labo <vārds> (kopš hh:mm)”, ja objektu tur cits lietotājs; citādi ""."""
    if obj not in locks or locks[obj][0] == user:
        return ""
    who, since = locks[obj]
    return f"{label(obj)} pašlaik labo {who} (kopš {since[11:16]})"
