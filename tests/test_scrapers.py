"""Banku skriptu testi ar saglabātiem paraugiem (tests/paraugi/<skripts>/<segments>/).

Sagaidāmās likmes ir paraugu mapes failā sagaidamais.json. Paraugus atjauno ar
tests/atjaunot_paraugus.py (ieteicams reizi ceturksnī).
"""
import json
import warnings
from datetime import date
from pathlib import Path

import pytest

from scrapers.base import load_banks, load_script, validate_rates

from tests.atjaunot_paraugus import EXPECTED_FILE, expected_rows, sample_dir

ROOT = Path(__file__).resolve().parents[1]
MAX_AGE_DAYS = 90
ENTRIES = load_banks(ROOT / "config" / "banks.csv")


def load_sample(entry) -> tuple[dict[str, str], dict]:
    folder = sample_dir(entry.script, entry.segment)
    if not (folder / EXPECTED_FILE).exists():
        pytest.fail(f"Nav parauga {folder} — palaid tests/atjaunot_paraugus.py --skripts {entry.script}")
    raw = {p.name: p.read_text(encoding="utf-8") for p in folder.iterdir() if p.name != EXPECTED_FILE}
    expected = json.loads((folder / EXPECTED_FILE).read_text(encoding="utf-8"))
    return raw, expected


@pytest.mark.parametrize("entry", ENTRIES, ids=lambda e: f"{e.script}-{sample_dir(e.script, e.segment).name}")
def test_parse_sample(entry):
    raw, expected = load_sample(entry)
    module = load_script(entry.script)
    rates = module.parse(raw, entry)
    validate_rates(rates, entry, module.PAVEIDS)
    assert expected_rows(rates) == expected["likmes"]

    age = (date.today() - date.fromisoformat(expected["lejupielādēts"])).days
    if age > MAX_AGE_DAYS:
        warnings.warn(f"{entry.script}: paraugs ir {age} dienas vecs — ieteicams atjaunot")
