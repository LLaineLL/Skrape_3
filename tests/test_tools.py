"""MI rīku un MI iestatījumu pārbaudes (bez tīkla un bez MI)."""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))

import llm  # noqa: E402
import tools  # noqa: E402
from tests.fake_vm import FakeVM  # noqa: E402

PAGE = """<html><head><style>.x{}</style><script>var a=1;</script></head><body>
<nav><a href="/">Sākums</a></nav>
<table class="rates" style="color:red" onclick="x()"><tr><td>3 mēn.</td><td>2,10 %</td></tr></table>
<!-- komentārs --><footer>Kontakti</footer></body></html>"""


def test_shorten_html_keeps_tables_and_drops_noise():
    text = tools.shorten_html(PAGE)
    assert '<table class="rates">' in text and "2,10 %" in text
    for noise in ("var a", ".x{}", "Sākums", "Kontakti", "komentārs", "onclick", "style="):
        assert noise not in text


def test_shorten_html_long_page_shows_fragments_around_percent():
    page = "<p>" + "teksts " * 20000 + "likme 3,5 % gadā" + " teksts" * 20000 + "</p>"
    text = tools.shorten_html(page, limit=5000)
    assert text.startswith("[Lapa saīsināta") and "3,5 %" in text and len(text) < 5200


def test_check_name_blocks_paths():
    assert tools.check_name("scrapers/citadele_krajkonts.py") == "citadele_krajkonts"
    for bad in ("../runner/run_all", "a/b", "Ā"):
        with pytest.raises(ValueError):
            tools.check_name(bad)


def test_read_script_and_errors(tmp_path):
    (tmp_path / "scrapers").mkdir()
    (tmp_path / "scrapers" / "x_noguldijums.py").write_bytes(b"PRODUCT = 1\n")
    assert tools.read_script(FakeVM(tmp_path), "x_noguldijums") == "PRODUCT = 1\n"


def test_llm_settings(monkeypatch):
    for name in ("LLM_PROVIDER", "LLM_API_KEY", "LLM_URL", "LLM_MODEL"):
        monkeypatch.delenv(name, raising=False)
    assert "LLM_PROVIDER" in llm.settings_problem()
    monkeypatch.setenv("LLM_PROVIDER", "openwebui")
    assert llm.settings_problem() == "Nav iestatīts: LLM_API_KEY, LLM_URL, LLM_MODEL"
    monkeypatch.setenv("LLM_PROVIDER", "anthropic")
    monkeypatch.setenv("LLM_API_KEY", "x")
    assert llm.settings_problem() == ""
    with pytest.raises(llm.LLMConfigError):
        monkeypatch.setenv("LLM_PROVIDER", "cits")
        llm.make_client("x")
