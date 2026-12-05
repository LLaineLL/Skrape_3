"""Skripta labošanas palīgfunkcijas: jauns skripts no veidnes, testa rindas (28., 29. funkcija)."""
import io
import json
import re
import unicodedata
from pathlib import Path

import pandas as pd

from scrapers.base import BANKS_COLUMNS
from scrapers.models import PRODUCT_DEPOSIT, PRODUCT_SAVINGS

ROOT = Path(__file__).resolve().parents[1]
TEMPLATE = ROOT / "scrapers" / "_veidne.py"
SUFFIX = {PRODUCT_DEPOSIT: "noguldijums", PRODUCT_SAVINGS: "krajkonts"}  # faila nosaukumā bez garumzīmēm


def script_name(bank: str, product: str) -> str:
    """Faila nosaukums <banka>_<produkts>, piem., „Lūminor Bank” → luminor_bank_noguldijums."""
    plain = unicodedata.normalize("NFKD", bank).encode("ascii", "ignore").decode().lower()
    slug = re.sub(r"[^a-z0-9]+", "_", plain).strip("_")
    if not slug:
        raise ValueError("Ievadi bankas īso nosaukumu (latīņu burti vai cipari), piem., luminor")
    return f"{slug}_{SUFFIX[product]}"


def new_script_text(bank: str, product: str, paveids: str, template: str | None = None) -> str:
    """Veidnes teksts ar aizpildītu aprakstu, PRODUCT un PAVEIDS."""
    if not paveids.strip():
        raise ValueError("Ievadi paveida nosaukumu, piem., Termiņnoguldījums")
    lines = (template or TEMPLATE.read_text(encoding="utf-8")).splitlines(keepends=True)
    lines[0] = f'"""{bank.replace(chr(34), "")} — {product} (izveidots no veidnes scrapers/_veidne.py).\n'
    for i, line in enumerate(lines):
        if line.startswith("PRODUCT = "):
            lines[i] = f"PRODUCT = {json.dumps(product, ensure_ascii=False)}\n"
        elif line.startswith("PAVEIDS = "):
            lines[i] = f"PAVEIDS = {json.dumps(paveids.strip(), ensure_ascii=False)}\n"
    return "".join(lines)


def read_banks(text: str) -> pd.DataFrame:
    return pd.read_csv(io.StringIO(text.lstrip("﻿")), dtype=str, keep_default_na=False)


def banks_text(df: pd.DataFrame) -> str:
    return df.reindex(columns=BANKS_COLUMNS).to_csv(index=False, lineterminator="\n")


def test_rows(banks: pd.DataFrame, name: str) -> pd.DataFrame:
    """Rindas, ar kurām skriptu var testēt; palīgfailam <banka>_common — visas šīs bankas skriptu rindas."""
    if name.endswith("_common"):
        return banks[banks["skripts"].str.startswith(name.removesuffix("common"))]
    return banks[banks["skripts"] == name]


def row_label(row: pd.Series) -> str:
    return f"{row['regcode']} · {row['segments']} · {row['produkts']} · {row['skripts']}"


def entry_from_row(row: pd.Series) -> dict:
    """banks.csv rinda → BankEntry lauki testa procesam."""
    return {"regcode": row["regcode"], "url": row["url"], "segment": row["segments"],
            "country": row["valsts"], "product": row["produkts"], "script": row["skripts"]}
