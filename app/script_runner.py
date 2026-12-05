"""Viena skripta tests atsevišķā procesā. To palaiž script_test.py (lietotne no šejienes ņem tikai MARK).

Lietošana: python -I script_runner.py <pagaidu mape ar scrapers/>
Ievade (stdin): JSON {"script": "bigbank_noguldijums", "entry": {...BankEntry lauki...}}
Izvade: pēdējā rinda ar prefiksu MARK un JSON rezultātu.
"""
import json
import sys
import time
import traceback
from dataclasses import asdict

MARK = "@@REZULTATS@@"


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # skripts drīkst drukāt garumzīmes
    sys.path.insert(0, sys.argv[1])
    request = json.loads(sys.stdin.read())
    result = {"ok": False, "rates": [], "error": "", "trace": "", "seconds": 0.0}
    started = time.monotonic()
    try:
        from scrapers.base import make_session, scrape_entry
        from scrapers.models import BankEntry

        entry = BankEntry(**request["entry"])
        with make_session() as session:
            rates = scrape_entry(entry, session)  # tā pati pārbaude kā VM (DATU_FORMATS.md)
        result.update(ok=True, rates=[asdict(r) for r in rates])
    except Exception as e:  # jebkura skripta kļūda ir testa rezultāts, nevis avārija
        result["error"] = f"{type(e).__name__}: {e}"
        frames = [f for f in traceback.extract_tb(e.__traceback__) if "scrapers" in f.filename]
        result["trace"] = "".join(traceback.format_list(frames[-4:]))
    result["seconds"] = round(time.monotonic() - started, 1)
    print(MARK + json.dumps(result, ensure_ascii=True))


if __name__ == "__main__":
    main()
