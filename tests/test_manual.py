"""Manuāli ievadīto likmju testi lietotnes pusē (app/manual_rates.py, vm_files) — bez Shiny un bez īstas VM."""
import sys
from datetime import datetime
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))

import manual_rates  # noqa: E402
import tools  # noqa: E402
import vm_files  # noqa: E402
from runner.manual import MANUAL_FILE, manual_csv  # noqa: E402
from runner.sheets import SheetDef  # noqa: E402
from tests.fake_vm import FakeVM  # noqa: E402

ROW = {"regcode": "40003000000", "url": "https://banka.lv/likmes", "segments": "Mājsaimniecība", "valsts": "LV",
       "produkts": "noguldījums", "skripts": "banka_noguldijums", "lapas": "Termiņi:2", "nosaukums": ""}
SHEETS = [SheetDef("Termiņi", "noguldījums", (3, 12)), SheetDef("Citi", "noguldījums", (24,))]


def test_numbers_and_terms():
    assert manual_rates.parse_number(" 2,75 %") == 2.75 and manual_rates.parse_number("1 000 EUR") == 1000
    assert manual_rates.parse_number("") is None
    with pytest.raises(ValueError):
        manual_rates.parse_number("abc")
    assert manual_rates.terms_for(ROW, SHEETS) == [3, 12]
    assert manual_rates.terms_for(ROW | {"lapas": ""}, SHEETS) == list(manual_rates.DEFAULT_TERMS)
    assert manual_rates.parse_rates_text("1: 2,1; 12: 2.75\n3:", "noguldījums") == {1: 2.1, 12: 2.75}
    assert manual_rates.parse_rates_text("2.5", "krājkonts") == {None: 2.5}
    with pytest.raises(ValueError):
        manual_rates.parse_rates_text("12 2.75", "noguldījums")


def test_build_rates_and_lines():
    found = manual_rates.build_rates(ROW, "Termiņnoguldījums", {12: 2.75, 3: 2.0}, 100.0)
    assert [(r.term_months, r.rate, r.min_amount) for r in found] == [(3, 2.0, 100.0), (12, 2.75, 100.0)]
    with pytest.raises(ValueError, match="paveidu"):
        manual_rates.build_rates(ROW, " ", {12: 2.75}, None)
    with pytest.raises(ValueError, match="Neviena likme"):
        manual_rates.build_rates(ROW, "T", {}, None)
    with pytest.raises(ValueError, match="neticama"):  # tās pašas pārbaudes kā skriptam
        manual_rates.build_rates(ROW, "T", {12: 75}, None)
    lines = manual_rates.to_lines(ROW, found, "Anna", datetime(2026, 12, 8, 9, 30))
    assert lines[0] | {} == {"regcode": ROW["regcode"], "url": ROW["url"], "segments": ROW["segments"],
                             "produkts": ROW["produkts"], "skripts": ROW["skripts"], "paveids": "Termiņnoguldījums",
                             "termins_men": "3", "likme": "2", "min_summa": "100", "ievadits": "2026-12-08 09:30",
                             "ievadija": "Anna"}
    assert manual_rates.start_values(lines) == ("Termiņnoguldījums", {3: 2.0, 12: 2.75}, 100.0)


def test_replace_follows_row():
    key = manual_rates.row_key(ROW)
    lines = manual_rates.to_lines(ROW, manual_rates.build_rates(ROW, "T", {12: 2.5}, None), "A", datetime.now())
    groups = manual_rates.replace({}, key, lines=lines)
    new_key = manual_rates.row_key(ROW | {"url": "https://banka.lv/jauna"})
    moved = manual_rates.replace(groups, key, new_key)
    assert list(moved) == [new_key] and moved[new_key][0]["url"] == "https://banka.lv/jauna"
    assert manual_rates.replace(moved, new_key) == {}  # rinda dzēsta


def test_latest_values():
    latest = pd.DataFrame([{"regcode": ROW["regcode"], "segments": ROW["segments"], "produkts": ROW["produkts"],
                            "saite": ROW["url"], "termiņš_mēn": 12, "likme": 2.5, "min_summa": 50.0, "paveids": "T"}])
    assert manual_rates.latest_values(latest, ROW) == ("T", {12: 2.5}, 50.0)
    assert manual_rates.latest_values(latest.iloc[0:0], ROW) == ("", {}, None)


def test_vm_manual_file_and_product_check(tmp_path):
    vm = FakeVM(tmp_path)
    assert vm_files.read_manual(vm) == ({}, None)
    banks = pd.DataFrame([ROW])
    assert "VM nav atrasts" in vm_files.product_problems(vm, banks)
    key = manual_rates.row_key(ROW)
    # Manuālai rindai skripta VM vēl var nebūt
    assert vm_files.product_problems(vm, banks, manual_keys={key}) == ""
    lines = manual_rates.to_lines(ROW, manual_rates.build_rates(ROW, "T", {12: 2.5}, None), "A", datetime.now())
    (tmp_path / "config").mkdir(exist_ok=True)
    (tmp_path / MANUAL_FILE).write_text(manual_csv({key: lines}), encoding="utf-8")
    groups, checksum = vm_files.read_manual(vm)
    assert list(groups) == [key] and checksum
    assert vm_files.product_problems(vm, banks) == ""


def test_robot_check():
    assert tools.robot_check("<div class='g-recaptcha'>Verify you are human</div>")
    assert not tools.robot_check("<table><tr><td>12 mēn.</td><td>2,5 %</td></tr></table>")
