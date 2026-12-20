"""Skripta labošanas palīgfunkcijas: jauns skripts, testa rindas (28., 29. funkcija)."""
import io
import json
import re
import unicodedata
from pathlib import Path

import pandas as pd

from scrapers.base import BANKS_COLUMNS
from scrapers.models import PRODUCT_DEPOSIT, PRODUCT_SAVINGS

ROOT = Path(__file__).resolve().parents[1]
TEMPLATE = ROOT / "scrapers" / "_veidne.py"  # skripta uzbūves paraugs MI asistentam
NEW_SCRIPT_TEXT = "# Lūdzu ieraksti Python skriptu šeit!\n"  # jauna skripta sākuma saturs redaktorā


def form_values(bank: str, row: dict, paveids: str) -> dict:
    """Loga „Pievienot skriptu” lauku vērtības — lai pogu „Atpakaļ uz formu” atvērtu logu ar tām."""
    sheets = [t.partition(":")[0].strip() for t in str(row.get("lapas", "")).split(";") if t.strip()]
    return {"bank": bank.strip(), "product": row.get("produkts", ""), "segment": row.get("segments", ""),
            "regcode": row.get("regcode", ""), "url": row.get("url", ""), "paveids": paveids.strip(), "sheets": sheets}


def new_script_text(paveids: str = "") -> str:
    """Jauna skripta sākuma saturs: komentārs un (ja ievadīts logā „Pievienot skriptu”) PAVEIDS."""
    if not paveids.strip():
        return NEW_SCRIPT_TEXT
    return f"{NEW_SCRIPT_TEXT}PAVEIDS = {json.dumps(paveids.strip(), ensure_ascii=False)}\n"
SUFFIX = {PRODUCT_DEPOSIT: "noguldijums", PRODUCT_SAVINGS: "krajkonts"}  # faila nosaukumā bez garumzīmēm


def script_name(bank: str, product: str) -> str:
    """Faila nosaukums <banka>_<produkts>, piem., „Lūminor Bank” → luminor_bank_noguldijums."""
    plain = unicodedata.normalize("NFKD", bank).encode("ascii", "ignore").decode().lower()
    slug = re.sub(r"[^a-z0-9]+", "_", plain).strip("_")
    if not slug:
        raise ValueError("Ievadi bankas īso nosaukumu (latīņu burti vai cipari), piem., luminor")
    return f"{slug}_{SUFFIX[product]}"


def template_text() -> str:
    return TEMPLATE.read_text(encoding="utf-8")


def ai_request(name: str, product: str, paveids: str, row: dict) -> str:
    """Ziņa MI čatam: jaunā skripta informācija no loga „Jauns skripts”."""
    return (f"Izveidoju jaunu tukšu skriptu {name}.py (tas jau atvērts redaktorā, produkts pievienots banku sarakstā). "
            f"Produkta veids: {product}; paveids (PAVEIDS): {paveids}; segments: {row['segments']}; "
            f"valsts: {row['valsts']}; regcode: {row['regcode']}; saite: {row['url']}. "
            f"Lūdzu, atver lapu, uzraksti pilnu skriptu ar write_script (name={name}) un notestē to.")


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
