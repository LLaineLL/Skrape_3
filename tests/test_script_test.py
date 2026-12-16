"""Skripta testa (atsevišķā procesā) pārbaudes — bez tīkla: skripti atgriež gatavu HTML."""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))

import script_test  # noqa: E402
from scrapers import _veidne  # noqa: E402
from scrapers.base import ScrapeError  # noqa: E402
from scrapers.models import BankEntry  # noqa: E402
from tests.fake_vm import FakeVM  # noqa: E402

ENTRY = {"regcode": "40103200513", "url": "https://www.bigbank.lv/x", "segment": "Mājsaimniecība",
         "country": "LV", "product": "noguldījums", "script": "bigbank_noguldijums"}

GOOD = '''
from .base import parse_percent, parse_term_months
from .models import CURRENCY, Rate
from .bigbank_common import HTML
PRODUCT = "noguldījums"
PAVEIDS = "Termiņnoguldījums"

def fetch(entry, session):
    print("lejupielādē lapu")
    return {"page.html": HTML}

def parse(raw, entry):
    return [Rate(entry.regcode, entry.country, entry.segment, PRODUCT, PAVEIDS, CURRENCY,
                 parse_term_months(t), parse_percent(r), entry.url) for t, r in (("3 mēn.", "2,1 %"), ("1 gads", "2,5 %"))]
'''
HELPER = 'HTML = "<table><tr><td>3 mēn.</td><td>2,1 %</td></tr></table>"\n'


def run(text: str, **kwargs):
    return script_test.run_test({"bigbank_noguldijums": text, "bigbank_common": HELPER},
                                "bigbank_noguldijums", ENTRY, **kwargs)


def test_successful_script():
    res = run(GOOD)
    assert res.ok, res.error
    assert list(res.rates["termiņš_mēn"]) == [3, 12] and list(res.rates["likme"]) == [2.1, 2.5]
    assert "lejupielādē lapu" in res.output


def test_validation_error_is_reported():
    res = run(GOOD.replace('PAVEIDS = "Termiņnoguldījums"', 'PAVEIDS = "X"').replace("PAVEIDS, CURRENCY", '"Cits", CURRENCY'))
    assert not res.ok and "paveids 'Cits', gaidīts 'X'" in res.error


def test_exception_shows_script_line():
    res = run(GOOD.replace("return [Rate", "raise ValueError('tabula nav atrasta')\n    return [Rate"))
    assert not res.ok and res.error == "ValueError: tabula nav atrasta"
    assert "bigbank_noguldijums.py" in res.trace and "likmes_tests_" not in res.trace


def test_secrets_are_not_passed(monkeypatch):
    # otrais aizsardzības slānis: arī ja koda pārbaude ko palaistu garām, atslēgas procesā nenonāk
    monkeypatch.setattr(script_test.code_guard, "check", lambda files: "")
    monkeypatch.setenv("VM_SSH_KEY", "slepens")
    monkeypatch.setenv("LLM_API_KEY", "slepens")
    spy = GOOD.replace("def fetch(entry, session):",
                       "import os\nassert not any(k.startswith(('VM_', 'LLM_', 'BACKUP_')) for k in os.environ)\n"
                       "def fetch(entry, session):")
    assert run(spy).ok


@pytest.mark.parametrize("code, reason", [
    ("import os", "imports os"),
    ("import subprocess", "imports subprocess"),
    ("from pathlib import Path", "imports pathlib"),
    ("x = open('/etc/passwd')", "funkcija open"),
    ("x = eval('1')", "funkcija eval"),
    ("x = getattr(object, 'a')", "funkcija getattr"),
    ("from . import base\nx = base.os", "atribūts .os"),
    ("x = ().__class__", "atribūts .__class__"),
    ("x = __builtins__", "nosaukums __builtins__"),
    ("x = '/proc/1/environ'", "/proc"),
    ("x = 'file:///etc'", "file://"),
])
def test_guard_blocks_dangerous_code(code, reason):
    res = run(GOOD.replace("def fetch(entry, session):", code + "\ndef fetch(entry, session):"))
    assert not res.ok and reason in res.error and "tests netiek palaists" in res.error


def test_guard_allows_existing_scripts():
    files = {p.stem: p.read_text(encoding="utf-8") for p in (ROOT / "scrapers").glob("*.py")
             if p.name not in ("base.py", "models.py", "__init__.py")}
    assert script_test.code_guard.check(files) == ""


def test_timeout():
    res = run(GOOD.replace('print("lejupielādē lapu")', "import time; time.sleep(30)"), timeout=3)
    assert not res.ok and "laika limitu" in res.error


def test_syntax_error_line():
    assert script_test.syntax_error("x = 1\ndef f(:\n", "a") == (2, "a.py 2. rinda: invalid syntax")
    assert script_test.syntax_error(GOOD, "a") is None


def test_collect_files_loads_helpers_from_vm(tmp_path):
    (tmp_path / "scrapers").mkdir()
    (tmp_path / "scrapers" / "bigbank_common.py").write_text(HELPER, encoding="utf-8")
    files = script_test.collect_files(FakeVM(tmp_path), "bigbank_noguldijums", {"bigbank_noguldijums": GOOD})
    assert set(files) == {"bigbank_noguldijums", "bigbank_common"}


def test_template_is_complete_but_empty():
    entry = BankEntry("1", "https://x", "Mājsaimniecība", "LV", "noguldījums", "x")
    assert {"PRODUCT", "PAVEIDS", "fetch", "parse"} <= set(dir(_veidne))
    with pytest.raises(ScrapeError, match="nav aizpildīts"):
        _veidne.parse({"page.html": "<html></html>"}, entry)
