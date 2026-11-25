"""Atjauno testu paraugus: lejupielādē bankas lapas un saglabā sagaidāmās likmes.

Palaišana no projekta mapes (ieteicams reizi ceturksnī):
    python tests/atjaunot_paraugus.py                       # visas banks.csv rindas
    python tests/atjaunot_paraugus.py --skripts citadele_krajkonts

Pēc palaišanas salīdzini izdrukātās likmes ar bankas lapu. Ja tās atbilst — paraugi derīgi.
Paraugs tiek pārrakstīts tikai tad, ja skripts to nolasa bez kļūdas; citādi vecais paliek,
un skripts jālabo parastajā kārtībā.
"""
import argparse
import json
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scrapers.base import load_banks, load_script, make_session, validate_rates  # noqa: E402
from scrapers.models import SEGMENT_HOUSEHOLDS  # noqa: E402

SAMPLES = ROOT / "tests" / "paraugi"
EXPECTED_FILE = "sagaidamais.json"


def sample_dir(script: str, segment: str) -> Path:
    return SAMPLES / script / ("majsaimnieciba" if segment == SEGMENT_HOUSEHOLDS else "uznemums")


def expected_rows(rates) -> list[dict]:
    return [{"termiņš_mēn": r.term_months, "likme": r.rate, "min_summa": r.min_amount,
             "maks_summa": r.max_amount, "spēkā_no": r.valid_from} for r in rates]


def refresh(scripts: list[str] | None) -> int:
    entries = load_banks(ROOT / "config" / "banks.csv")
    if scripts:
        entries = [e for e in entries if e.script in scripts]
    failed = 0
    with make_session() as session:
        for entry in entries:
            folder = sample_dir(entry.script, entry.segment)
            name = f"{entry.script} ({entry.segment})"
            try:
                module = load_script(entry.script)
                raw = module.fetch(entry, session)
                rates = module.parse(raw, entry)
                validate_rates(rates, entry, module.PAVEIDS)
            except Exception as e:
                failed += 1
                print(f"✗ {name}: {type(e).__name__}: {e} — paraugs netika mainīts")
                continue
            folder.mkdir(parents=True, exist_ok=True)
            for old in folder.iterdir():  # vecie faili var nesakrist ar jaunajiem nosaukumiem
                old.unlink()
            for file_name, text in raw.items():
                (folder / file_name).write_text(text, encoding="utf-8")
            expected = {"lejupielādēts": date.today().isoformat(), "saite": entry.url,
                        "likmes": expected_rows(rates)}
            (folder / EXPECTED_FILE).write_text(
                json.dumps(expected, ensure_ascii=False, indent=1), encoding="utf-8")
            print(f"✓ {name}: {entry.url}")
            for r in rates:
                term = f"{r.term_months} mēn." if r.term_months else "—"
                print(f"    {term:>8}  {r.rate:5.2f} %  min {r.min_amount}  maks {r.max_amount}"
                      f"  spēkā no {r.valid_from}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # Windows konsolei garumzīmes
    parser = argparse.ArgumentParser(description="Testu paraugu atjaunošana")
    parser.add_argument("--skripts", nargs="*", help="atjaunot tikai šo skriptu paraugus")
    sys.exit(refresh(parser.parse_args().skripts))
