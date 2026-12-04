"""Rezultātu, vēstures un palaidienu nolasīšana no VM (4. sadaļas 12., 13., 15., 18. funkcija).

Vēstures faili pēc izveides nemainās, tāpēc tie tiek kešoti atmiņā (Posit diskā neko neglabājam).
"""
import io
import json
from datetime import datetime

import pandas as pd

from runner.history import RATE_COLUMNS, STATUS_COLUMNS, TIME_FORMAT
from scrapers.base import BANKS_COLUMNS
from sync.vm import LIKMES_CMD

HISTORY_DIR = "data/vesture"
SUMMARY_FILE = "data/pedejais_kopsavilkums.json"
LOG_FILE = "logs/run_all.log"
NOT_RUN = "nav palaists"
ROW_KEY = ["regcode", "segments", "produkts", "skripts", "saite"]  # viena banks.csv rinda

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
    """Palaidienu laika zīmogi (GGGG-MM-DD_HH-MM-SS), vecākais pirmais."""
    return sorted(n[len(prefix):-4] for n in vm.listdir(HISTORY_DIR)
                  if n.startswith(prefix) and n.endswith(".csv"))


def stamp_label(stamp: str) -> str:
    return datetime.strptime(stamp, TIME_FORMAT).strftime("%Y-%m-%d %H:%M")


def read_banks(vm) -> pd.DataFrame:
    df = _csv(vm.read_bytes("config/banks.csv"))
    return df.reindex(columns=BANKS_COLUMNS).fillna("")


def latest_status(vm) -> pd.DataFrame:
    """Katrai banks.csv rindai — pēdējais statuss jebkurā palaidienā (arī vienas bankas palaidienā)."""
    banks = read_banks(vm).rename(columns={"url": "saite"})
    frames = []
    for stamp in run_stamps(vm):
        df = history_file(vm, f"statuss_{stamp}.csv").copy()
        df["laiks"] = stamp_label(stamp)
        frames.append(df)
    columns = ["banka", *ROW_KEY, "valsts", "statuss", "likmju_skaits", "kļūda", "laiks"]
    if frames:
        history = pd.concat(frames).reindex(columns=STATUS_COLUMNS + ["laiks"])
        last = history.drop_duplicates(ROW_KEY, keep="last")[
            ROW_KEY + ["banka", "statuss", "likmju_skaits", "kļūda", "laiks"]]
    else:
        last = pd.DataFrame(columns=ROW_KEY + ["banka", "statuss", "likmju_skaits", "kļūda", "laiks"])
    merged = banks.merge(last, on=ROW_KEY, how="left")
    merged["banka"] = merged["banka"].fillna(merged["regcode"])
    merged["statuss"] = merged["statuss"].fillna(NOT_RUN)
    merged["kļūda"] = merged["kļūda"].fillna("")
    merged["laiks"] = merged["laiks"].fillna("")
    merged["likmju_skaits"] = merged["likmju_skaits"].fillna(0).astype(int)
    return merged[columns]


def all_rates(vm) -> pd.DataFrame:
    """Visu palaidienu likmes vienā tabulā ar kolonnu "laiks" (datetime)."""
    frames = []
    for stamp in run_stamps(vm, "likmes_"):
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
    """Excel faili (jaunākais pirmais). Tie tiek veidoti tikai veiksmīgos pilnos palaidienos."""
    return sorted((n for n in vm.listdir("output") if n.startswith("likmes_") and n.endswith(".xlsx")),
                  reverse=True)


def is_running(vm) -> bool:
    return vm.run(["pgrep", "-f", "runner.run_all"], timeout=20).ok


def log_tail(vm, lines: int = 12) -> str:
    return vm.run(["tail", "-n", str(lines), LOG_FILE], timeout=20).out


def start_run(vm, regcode: str = "", script: str = "") -> bool:
    """Palaiž skrāpēšanu VM fonā: visām bankām vai vienai bankai (regcode + skripts)."""
    args = ["run"]
    if regcode:
        args += ["--regcode", regcode]
    if script:
        args += ["--skripts", script]
    vm.start([*LIKMES_CMD, *args])
    return True
