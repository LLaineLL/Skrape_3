"""Lietotnes parole: iestatījumi, pārbaude un bloķēšana pēc 3 nepareizām parolēm."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
import auth  # noqa: E402


@pytest.fixture
def password(monkeypatch):
    monkeypatch.delenv("APP_PASSWORD_DISABLED", raising=False)
    monkeypatch.setenv("APP_PASSWORD_HASH", auth.make_hash("pareiza-parole-123", iterations=1000))
    monkeypatch.setattr(auth, "_state", {"fails": 0, "until": 0.0})
    return "pareiza-parole-123"


def test_missing_password_blocks_app(monkeypatch):
    monkeypatch.delenv("APP_PASSWORD_HASH", raising=False)
    monkeypatch.delenv("APP_PASSWORD_DISABLED", raising=False)
    assert "Parole nav iestatīta" in auth.setup_problem()
    assert "Parole nav iestatīta" in auth.check("jebkas")


def test_disabled_needs_no_password(monkeypatch):
    monkeypatch.delenv("APP_PASSWORD_HASH", raising=False)
    monkeypatch.setenv("APP_PASSWORD_DISABLED", "1")
    assert auth.setup_problem() == "" and auth.check("") == ""


def test_bad_hash_format(monkeypatch):
    monkeypatch.delenv("APP_PASSWORD_DISABLED", raising=False)
    monkeypatch.setenv("APP_PASSWORD_HASH", "parole")
    assert "formātā" in auth.setup_problem()


def test_hash_does_not_contain_password(password):
    assert password not in auth.make_hash(password, iterations=1000)


def test_correct_password_resets_failures(password):
    assert "Atlikuši mēģinājumi: 2" in auth.check("nepareiza", now=0)
    assert auth.check(password, now=1) == ""
    assert "Atlikuši mēģinājumi: 2" in auth.check("nepareiza", now=2)


def test_three_failures_lock_for_one_hour_for_everyone(password):
    auth.check("a", now=0)
    auth.check("b", now=1)
    assert "Paroli varēs ievadīt pēc" in auth.check("c", now=2)
    assert "Paroli varēs ievadīt pēc" in auth.check(password, now=2 + 3599)  # arī pareizā parole atteikta
    assert auth.check(password, now=2 + 3601) == ""
