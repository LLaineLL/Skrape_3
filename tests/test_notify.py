"""E-pasta kopsavilkuma testi (bez īsta SMTP servera)."""
import json
from datetime import datetime

import pytest

from runner import notify
from scrapers.models import BankEntry, EntryResult

ENTRY = BankEntry("1", "https://a.lv", "Mājsaimniecība", "LV", "krājkonts", "a_krajkonts")
STARTED = datetime(2026, 11, 23, 6, 0)


@pytest.fixture
def results():
    return [EntryResult(ENTRY, "Banka A"), EntryResult(ENTRY, "Banka B", error="ScrapeError: nav tabulas")]


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    for name in ("SMTP_HOST", "SMTP_PORT", "SMTP_USER", "SMTP_PASSWORD", "SMTP_FROM", "EMAIL_TO"):
        monkeypatch.delenv(name, raising=False)


def read_summary(tmp_path) -> dict:
    return json.loads((tmp_path / notify.SUMMARY_FILE).read_text(encoding="utf-8"))


def test_texts(results):
    assert notify.subject_text(results, STARTED) == "Likmes 2026-11-23: neizdevās 1 no 2"
    # Visu banku skrāpēšanā temats pasaka, vai Excel izveidots
    assert notify.subject_text(results, STARTED, full_run=True) == \
        "Likmes 2026-11-23: neizdevās 1 no 2, Excel nav izveidots"
    assert notify.subject_text(results, STARTED, excel_name="likmes_2026-11-23.xlsx", full_run=True) == \
        "Likmes 2026-11-23: neizdevās 1 no 2, Excel izveidots"
    body = notify.body_text(results, STARTED, None)
    assert "Banka B" in body and "nav tabulas" in body and "netika izveidots" in body


def test_excel_error_in_subject_and_body():
    ok = [EntryResult(ENTRY, "Banka A")]
    assert notify.subject_text(ok, STARTED, "kļūda") == "Likmes 2026-11-23: visas 1 izdevās, bet Excel nav izveidots"
    body = notify.body_text(ok, STARTED, None, ["termiņi [2] nav kolonnās"], "excel_termini.csv: trūkst lapu")
    assert "Excel fails netika izveidots: excel_termini.csv" in body and "termiņi [2]" in body


def test_manual_rates_saved_message():
    manual = EntryResult(ENTRY, "Banka M", manual=True, manual_note="ievadītas manuāli 2026-11-23 05:50 (Anna)")
    assert notify.subject_text([manual], STARTED) == "Likmes 2026-11-23: manuāli ievadītās likmes veiksmīgi saglabātas VM"
    both = [EntryResult(ENTRY, "Banka A"), manual]
    assert notify.subject_text(both, STARTED) == "Likmes 2026-11-23: visas 2 izdevās (manuāli ievadītas: 1)"
    body = notify.body_text(both, STARTED, None)
    assert "Manuāli ievadītās likmes veiksmīgi saglabātas VM" in body and "  ✓ Banka M — krājkonts" in body
    assert "saglabātas VM" not in notify.body_text([EntryResult(ENTRY, "Banka A")], STARTED, None)


def test_not_configured_saves_summary(tmp_path, results):
    assert notify.notify(results, STARTED, tmp_path) == notify.EMAIL_NOT_SET
    assert read_summary(tmp_path)["epasts"] == "nav iestatīts"


def test_send_failure_is_recorded(tmp_path, results, monkeypatch):
    monkeypatch.setenv("SMTP_HOST", "smtp.example.invalid")
    monkeypatch.setenv("EMAIL_TO", "a@example.invalid")

    def broken(subject, body):
        raise ConnectionRefusedError("nav savienojuma")

    monkeypatch.setattr(notify, "send_email", broken)
    assert notify.notify(results, STARTED, tmp_path) == notify.EMAIL_FAILED
    assert "nav savienojuma" in read_summary(tmp_path)["epasta_kļūda"]


def test_send_message(monkeypatch):
    sent = {}

    class FakeSMTP:
        def __init__(self, host, port, timeout):
            sent["server"] = (host, port)

        def starttls(self, context):
            sent["tls"] = True

        def login(self, user, password):
            sent["login"] = user

        def send_message(self, msg):
            sent["msg"] = msg

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    monkeypatch.setattr(notify.smtplib, "SMTP", FakeSMTP)
    monkeypatch.setenv("SMTP_HOST", "smtp.example.invalid")
    monkeypatch.setenv("SMTP_USER", "robots@example.invalid")
    monkeypatch.setenv("EMAIL_TO", "a@example.invalid, b@example.invalid")
    notify.send_email("Likmes: kļūda", "Teksts ar garumzīmēm: ā ē ī ū")

    assert sent["server"] == ("smtp.example.invalid", 587) and sent["tls"]
    assert sent["msg"]["To"] == "a@example.invalid, b@example.invalid"
    assert "garumzīmēm" in sent["msg"].get_content()
