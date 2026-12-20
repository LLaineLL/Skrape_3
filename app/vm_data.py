"""Rezultātu, vēstures un skrāpēšanas notikumu nolasīšana no VM (4. sadaļas 12., 13., 15., 18. funkcija).

Vēstures faili pēc izveides nemainās, tāpēc tie tiek kešoti atmiņā (Posit diskā neko neglabājam).
"""
import io
import json
from datetime import datetime

import pandas as pd

import vm_files
from runner.db import NOT_RUN
from runner.history import RATE_COLUMNS, TIME_FORMAT
from scrapers.base import BANKS_COLUMNS
from sync.vm import LIKMES_CMD

HISTORY_DIR = "data/vesture"
SUMMARY_FILE = "data/pedejais_kopsavilkums.json"
LOG_FILE = "logs/run_all.log"
ROW_KEY = ["regcode", "segments", "produkts", "skripts", "saite"]  # viena banku saraksta rinda

_cache: dict[str, pd.DataFrame] = {}


def _csv(data: bytes) -> pd.DataFrame:
    # regcode un valsts kā teksts, lai nepazūd sākuma nulles un "NA" netiek uzskatīts par tukšu
    return pd.read_csv(io.BytesIO(data), encoding="utf-8-sig", keep_default_na=False,
                       na_values=[""], dtype={"regcode": str, "valsts": str, "kļūda": str})


def history_file(vm, name: str) -> pd.DataFrame:
    if name not in _cache:
        _cache[name] = _csv(vm.read_bytes(f"{HISTORY_DIR}/{name}"))
    return _cache[name]


def run_stamps(vm, prefix: str = "statuss_") -> list[str]:
    """Skrāpēšanas notikumu laika zīmogi (GGGG-MM-DD_HH-MM-SS), vecākais pirmais."""
    return sorted(n[len(prefix):-4] for n in vm.listdir(HISTORY_DIR)
                  if n.startswith(prefix) and n.endswith(".csv"))


def stamp_label(stamp: str) -> str:
    return datetime.strptime(stamp, TIME_FORMAT).strftime("%Y-%m-%d %H:%M")


def read_banks(vm) -> pd.DataFrame:
    df, _ = vm_files.banks_table(vm)
    return df.reindex(columns=BANKS_COLUMNS).fillna("")


def latest_status(vm) -> pd.DataFrame:
    """Katrai saraksta rindai — pēdējais statuss (VM DB tabulā bankas, arī vienas bankas skrāpēšanas notikumā)."""
    df, _ = vm_files.banks_table(vm)
    df = df.rename(columns={"url": "saite"})
    df["banka"] = df["banka"].where(df["banka"] != "", df["regcode"])  # vēl nav palaista
    df["likmju_skaits"] = pd.to_numeric(df["likmju_skaits"], errors="coerce").fillna(0).astype(int)
    return df[["banka", *ROW_KEY, "valsts", "statuss", "likmju_skaits", "kļūda", "laiks", "lapas"]]


def all_rates(vm) -> pd.DataFrame:
    """Visu skrāpēšanas notikumu likmes vienā tabulā ar kolonnu "laiks" (datetime)."""
    frames = []
    stamps = run_stamps(vm, "likmes_")
    new = [f"{HISTORY_DIR}/likmes_{s}.csv" for s in stamps if f"likmes_{s}.csv" not in _cache]
    for rel, data in vm.read_many(new).items():  # jaunos failus — vienā komandā
        _cache[rel.rsplit("/", 1)[1]] = _csv(data)
    for stamp in stamps:
        df = history_file(vm, f"likmes_{stamp}.csv").copy()
        df["laiks"] = datetime.strptime(stamp, TIME_FORMAT)
        frames.append(df)
    if not frames:
        return pd.DataFrame(columns=RATE_COLUMNS + ["laiks"])
    rates = pd.concat(frames, ignore_index=True)
    rates["termiņš_mēn"] = rates["termiņš_mēn"].astype("Int64")
    return rates


def summary(vm) -> dict | None:
    try:
        return json.loads(vm.read_text(SUMMARY_FILE))
    except FileNotFoundError:
        return None


def excel_files(vm) -> list[str]:
    """Excel faili (jaunākais pirmais). Tie tiek veidoti tikai veiksmīgos pilnos skrāpēšanas notikumos."""
    return sorted((n for n in vm.listdir("output") if n.startswith("likmes_") and n.endswith(".xlsx")),
                  reverse=True)


def is_running(vm) -> bool:
    return vm.run(["pgrep", "-f", "runner.run_all"], timeout=20).ok


def log_size(vm) -> int:
    """Žurnāla garums baitos (0, ja faila nav) — lai vēlāk rādītu tikai šīs skrāpēšanas rindas."""
    result = vm.run(["stat", "-c", "%s", LOG_FILE], timeout=20)
    return int(result.out.strip()) if result.ok and result.out.strip().isdigit() else 0


def log_tail(vm, lines: int = 12, since: int | None = None) -> str:
    """Žurnāla pēdējās rindas; ar since — tikai tās, kas pierakstītas pēc šī baita (šī skrāpēšana)."""
    if since is None:
        return vm.run(["tail", "-n", str(lines), LOG_FILE], timeout=20).out
    if log_size(vm) < since:  # žurnāls pa to laiku pagriezts (logrotate) — viss jaunais fails ir šīs skrāpēšanas
        since = 0
    text = vm.run(["tail", "-c", f"+{since + 1}", LOG_FILE], timeout=20).out
    return "\n".join(text.splitlines()[-lines:])


def start_run(vm, regcode: str = "", script: str = "") -> bool:
    """Palaiž skrāpēšanu VM fonā: visām bankām vai vienai bankai (regcode + skripts)."""
    args = ["run"]
    if regcode:
        args += ["--regcode", regcode]
    if script:
        args += ["--skripts", script]
    vm.start([*LIKMES_CMD, *args])
    return True
