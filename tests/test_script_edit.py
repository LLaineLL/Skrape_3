"""Jauna skripta veidošana no veidnes un testa rindu izvēle (28., 29. funkcija)."""
import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))

import script_edit  # noqa: E402
import script_test  # noqa: E402
import vm_files  # noqa: E402
from tests.fake_vm import FakeVM  # noqa: E402

BANKS = pd.DataFrame([
    {"regcode": "1", "url": "https://a.lv", "segments": "Mājsaimniecība", "valsts": "LV",
     "produkts": "noguldījums", "skripts": "swedbank_noguldijums"},
    {"regcode": "1", "url": "https://b.lv", "segments": "Mājsaimniecība", "valsts": "LV",
     "produkts": "krājkonts", "skripts": "swedbank_krajkonts"},
    {"regcode": "2", "url": "https://c.lv", "segments": "Uzņēmums", "valsts": "LV",
     "produkts": "noguldījums", "skripts": "citadele_noguldijums"},
])


def test_script_name():
    assert script_edit.script_name("Lūminor Bank", "noguldījums") == "luminor_bank_noguldijums"
    assert script_edit.script_name("ŠEB", "krājkonts") == "seb_krajkonts"
    with pytest.raises(ValueError):
        script_edit.script_name("  ", "krājkonts")


def test_new_script_is_empty_comment():
    text = script_edit.NEW_SCRIPT_TEXT
    assert text.strip() == "# Lūdzu ieraksti Python skriptu šeit!"
    assert script_test.syntax_error(text, "x") is None
    assert vm_files.script_product(script_edit.template_text()) == "noguldījums"  # paraugs MI


def test_ai_request_has_form_data():
    row = {"regcode": "LT", "url": "https://www.b.lt", "segments": "Mājsaimniecība", "valsts": "LT"}
    text = script_edit.ai_request("b_noguldijums", "noguldījums", "Termiņnoguldījums", row)
    for part in ("b_noguldijums.py", "noguldījums", "Termiņnoguldījums", "Mājsaimniecība", "LT",
                 "https://www.b.lt", "write_script"):
        assert part in text


def test_test_rows_for_script_and_helper():
    assert list(script_edit.test_rows(BANKS, "citadele_noguldijums")["url"]) == ["https://c.lv"]
    assert len(script_edit.test_rows(BANKS, "swedbank_common")) == 2
    entry = script_edit.entry_from_row(BANKS.iloc[2])
    assert entry == {"regcode": "2", "url": "https://c.lv", "segment": "Uzņēmums", "country": "LV",
                     "product": "noguldījums", "script": "citadele_noguldijums"}


def test_product_check_uses_unsent_script(tmp_path):
    (tmp_path / "scrapers").mkdir()
    vm = FakeVM(tmp_path)
    df = BANKS.iloc[[2]]
    assert "nav atrasts" in vm_files.product_problems(vm, df)
    assert vm_files.product_problems(vm, df, {"citadele_noguldijums": 'PRODUCT = "noguldījums"'}) == ""
    assert "krājkonts" in vm_files.product_problems(vm, df, {"citadele_noguldijums": 'PRODUCT = "krājkonts"'})


def test_banks_text_roundtrip():
    text = script_edit.banks_text(BANKS)
    assert text.splitlines()[0] == "regcode,url,segments,valsts,produkts,skripts,lapas,nosaukums"
    # Rindām bez "lapas" vērtības (piem., MI jaunais skripts) kolonna paliek tukša — nevienā Excel lapā
    assert script_edit.read_banks("﻿" + text).equals(BANKS.assign(lapas="", nosaukums=""))
