"""Lietotnes parole: bez tās lietotne nesazinās ar VM un MI (Posit Connect Cloud saturs ir publisks).

Iestatījumi (Posit Vars / lokāli .env):
  APP_PASSWORD_HASH      — paroles jaucējvērtība (pati parole netiek glabāta); izveido:  python app/auth.py
  APP_PASSWORD_DISABLED=1 — paroli neprasa (tikai lokālai izstrādei vai serverim ar Posit pieteikšanos).
Ja neviens nav iestatīts, lietotni lietot nevar — aizmirsts iestatījums neatstāj to atvērtu visiem.

Pēc MAX_FAILS nepareizām parolēm pēc kārtas paroli stundu nevar ievadīt neviens (kopīgi visām sesijām).
Skaitītājs ir lietotnes atmiņā: Posit lietotni pārstartējot, tas atiestatās.
"""
import hashlib
import hmac
import os
import secrets
import threading
import time
from datetime import datetime

MAX_FAILS = 3
LOCK_SECONDS = 3600
ITERATIONS = 600_000
PREFIX = "pbkdf2_sha256"

_lock = threading.Lock()
_state = {"fails": 0, "until": 0.0}  # nepareizās paroles pēc kārtas; līdz kuram brīdim bloķēts (time.time)


def disabled() -> bool:
    return os.environ.get("APP_PASSWORD_DISABLED", "").strip() == "1"


def make_hash(password: str, iterations: int = ITERATIONS) -> str:
    """Vērtība mainīgajam APP_PASSWORD_HASH: pbkdf2_sha256$<iterācijas>$<sāls>$<jaucējvērtība>."""
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), bytes.fromhex(salt), iterations).hex()
    return f"{PREFIX}${iterations}${salt}${digest}"


def _parse(value: str) -> tuple[int, bytes, bytes] | None:
    parts = value.strip().split("$")
    if len(parts) != 4 or parts[0] != PREFIX:
        return None
    try:
        return int(parts[1]), bytes.fromhex(parts[2]), bytes.fromhex(parts[3])
    except ValueError:
        return None


def setup_problem() -> str:
    """Kāpēc lietotni nevar lietot ("" — viss kārtībā)."""
    if disabled():
        return ""
    value = os.environ.get("APP_PASSWORD_HASH", "").strip()
    if not value:
        return ("Parole nav iestatīta — lietotni nevar lietot. Administratoram: iestati vides mainīgo "
                "APP_PASSWORD_HASH (to izveido komanda python app/auth.py) un palaid lietotni no jauna.")
    if _parse(value) is None:
        return "APP_PASSWORD_HASH nav pareizā formātā — izveido to no jauna ar komandu python app/auth.py."
    return ""


def _matches(password: str) -> bool:
    iterations, salt, expected = _parse(os.environ.get("APP_PASSWORD_HASH", ""))
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    return hmac.compare_digest(digest, expected)  # salīdzina vienādā laikā — neatklāj, cik zīmes sakrīt


def _locked_text(until: float) -> str:
    try:
        from zoneinfo import ZoneInfo
        when = datetime.fromtimestamp(until, ZoneInfo("Europe/Riga"))
    except Exception:  # nav laika joslu datu — servera laiks
        when = datetime.fromtimestamp(until)
    return f"Ievadītas {MAX_FAILS} nepareizas paroles. Paroli varēs ievadīt pēc {when:%H:%M}."


def check(password: str, now: float | None = None) -> str:
    """Pārbauda paroli. Atgriež "" (pareiza) vai paskaidrojumu lietotājam."""
    problem = setup_problem()
    if problem or disabled():
        return problem
    now = time.time() if now is None else now
    with _lock:
        if _state["until"] > now:
            return _locked_text(_state["until"])
        if _matches(password):
            _state["fails"] = 0
            return ""
        _state["fails"] += 1
        if _state["fails"] >= MAX_FAILS:
            _state["fails"], _state["until"] = 0, now + LOCK_SECONDS
            return _locked_text(_state["until"])
        left = MAX_FAILS - _state["fails"]
        return f"Nepareiza parole. Atlikuši mēģinājumi: {left}."


if __name__ == "__main__":  # paroles jaucējvērtības izveide
    import getpass
    first = getpass.getpass("Jaunā parole: ")
    if len(first) < 12:
        raise SystemExit("Parolei jābūt vismaz 12 zīmes garai.")
    if getpass.getpass("Atkārto paroli: ") != first:
        raise SystemExit("Paroles nesakrīt.")
    print("\nIeliec šo vērtību vides mainīgajā APP_PASSWORD_HASH (Posit Vars kā secret vai .env):\n")
    print(make_hash(first))
