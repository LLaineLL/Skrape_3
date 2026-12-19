"""Palaidiena vēsture: data/vesture/likmes_<laiks>.csv un statuss_<laiks>.csv.

CSV: UTF-8 ar BOM (lai Excel pareizi rāda garumzīmes), atdalītājs komats, decimālais punkts.
"""
from datetime import datetime
from pathlib import Path

import pandas as pd

from scrapers.models import EntryResult

RATE_COLUMNS = ["banka", "regcode", "valsts", "segments", "produkts", "paveids", "nosaukums", "valūta",
                "termiņš_mēn", "likme", "min_summa", "maks_summa", "spēkā_no", "saite", "lapas", "skripts"]
STATUS_COLUMNS = ["banka", "regcode", "valsts", "segments", "produkts", "skripts", "saite",
                  "statuss", "likmju_skaits", "kļūda"]
TIME_FORMAT = "%Y-%m-%d_%H-%M-%S"


def rates_frame(results: list[EntryResult]) -> pd.DataFrame:
    """Visas noskrāpētās likmes vienā tabulā (arī tad, ja kādai bankai neizdevās)."""
    rows = [
        {
            "banka": res.bank_name, "regcode": r.regcode, "valsts": r.country,
            "segments": r.segment, "produkts": r.product, "paveids": r.variant,
            "nosaukums": res.entry.product_name or r.variant,  # kā rezultātu tabulā
            "valūta": r.currency, "termiņš_mēn": r.term_months, "likme": r.rate,
            "min_summa": r.min_amount, "maks_summa": r.max_amount,
            "spēkā_no": r.valid_from, "saite": r.url,
            "lapas": ";".join(res.entry.sheets),  # Excel lapas — lai Excel var izveidot arī no vēstures
            "skripts": res.entry.script,  # vienai bankai lapā var būt vairākas rindas ar dažādiem skriptiem
        }
        for res in results for r in res.rates
    ]
    df = pd.DataFrame(rows, columns=RATE_COLUMNS)
    df["termiņš_mēn"] = df["termiņš_mēn"].astype("Int64")  # vesels skaitlis, krājkontiem tukšs
    return df


def status_frame(results: list[EntryResult]) -> pd.DataFrame:
    rows = [
        {
            "banka": res.bank_name, "regcode": res.entry.regcode, "valsts": res.entry.country,
            "segments": res.entry.segment, "produkts": res.entry.product,
            "skripts": res.entry.script, "saite": res.entry.url, "statuss": res.status,
            "likmju_skaits": len(res.rates), "kļūda": res.error or "",
        }
        for res in results
    ]
    return pd.DataFrame(rows, columns=STATUS_COLUMNS)


def save_run(results: list[EntryResult], started: datetime, history_dir: Path) -> tuple[Path, Path]:
    """Saglabā abus vēstures failus un atgriež to ceļus."""
    history_dir = Path(history_dir)
    history_dir.mkdir(parents=True, exist_ok=True)
    stamp = started.strftime(TIME_FORMAT)
    rates_path = history_dir / f"likmes_{stamp}.csv"
    status_path = history_dir / f"statuss_{stamp}.csv"
    rates_frame(results).to_csv(rates_path, index=False, encoding="utf-8-sig")
    status_frame(results).to_csv(status_path, index=False, encoding="utf-8-sig")
    return rates_path, status_path
