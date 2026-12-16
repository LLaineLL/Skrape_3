"""Skrāpē visas (vai izvēlētās) bankas no data/likmes.db, saglabā statusu, vēsturi un Excel.

Palaišana no projekta mapes:
    python -m runner.run_all                      # visas rindas, kas ir Excel lapās (arī cron)
    python -m runner.run_all --regcode 40003074764 # viena banka (Excel netiek veidots)
    python -m runner.run_all --skripts citadele_krajkonts

Mapes: APP_DIR vides mainīgais (VM, piem., /opt/likmes); ja nav — projekta mape.
"""
import argparse
import logging
import os
import sys
from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv

from scrapers.base import make_session, scrape_entry
from scrapers.models import BankEntry, EntryResult

from . import db
from .export import build_excel
from .history import rates_frame, save_run
from .manual import Groups, entry_key, last_full_run, manual_result, read_manual, save_full_run
from .notify import notify, summary_text
from .registry import Registry
from .sheets import SheetDef, parse_lapas

log = logging.getLogger("run_all")


def app_dir() -> Path:
    return Path(os.getenv("APP_DIR") or Path(__file__).resolve().parents[1])


def setup_logging(logs_dir: Path) -> None:
    logs_dir.mkdir(parents=True, exist_ok=True)
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")  # Windows konsolei garumzīmes
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        handlers=[logging.StreamHandler(),
                  logging.FileHandler(logs_dir / "run_all.log", encoding="utf-8")],
    )
    logging.getLogger("httpx").setLevel(logging.WARNING)  # katrs pieprasījums žurnālā nav vajadzīgs


def scrape_all(entries: list[BankEntry], registry: Registry, manual: Groups | None = None,
               since: datetime | None = None) -> list[EntryResult]:
    """Skrāpē katru rindu; vienas bankas kļūda neaptur pārējās.

    manual — manuāli ievadītās likmes: šīm rindām skripts netiek palaists (statuss „Traucē robots”).
    """
    results = []
    manual = manual or {}
    with make_session() as session:
        for entry in entries:
            result = EntryResult(entry, registry.bank_name(entry))
            lines = manual.get(entry_key(entry))
            if lines:
                result.manual = True
                result.rates, result.error = manual_result(entry, lines, since)
                log.info("Traucē robots: %s %s (%s) — %s", result.bank_name, entry.product, entry.segment,
                         result.error or f"{len(result.rates)} manuāli ievadītas likmes")
                results.append(result)
                continue
            try:
                result.rates = scrape_entry(entry, session)
                log.info("Izdevās: %s %s (%s) — %d likmes", result.bank_name, entry.product,
                         entry.segment, len(result.rates))
            except Exception as e:  # jebkura kļūda tiek ierakstīta statusā, nevis aptur palaidienu
                result.error = f"{type(e).__name__}: {e}"
                log.error("Kļūda: %s %s (%s) — %s", result.bank_name, entry.product,
                          entry.segment, result.error)
            results.append(result)
    return results


def affects_excel(entry: BankEntry, sheets: list[SheetDef]) -> bool:
    """Vai rindas likmes nonāk kādā Excel lapā (lapa ir sarakstā un ir rindas produkta veida)."""
    kinds = {s.title: s.kind for s in sheets}
    return any(kinds.get(title) == entry.product for title in parse_lapas(";".join(entry.sheets)))


def run(regcodes: list[str] | None = None, scripts: list[str] | None = None) -> int:
    base = app_dir()
    load_dotenv(base / ".env")
    setup_logging(base / "logs")
    started = datetime.now()

    conn = db.connect(base)
    entries = db.read_entries(conn)
    sheets = db.read_sheets(conn)  # Excel lapas — palaidiena sākumā (tāpat kā saraksts)
    conn.close()  # skrāpēšana var ilgt; statusu ieraksta ar jaunu savienojumu
    full_run = not regcodes and not scripts
    if full_run:  # visu banku palaidiens (arī cron) — tikai rindas, kuru likmes nonāk Excel lapās
        skipped = [e for e in entries if not affects_excel(e, sheets)]
        entries = [e for e in entries if affects_excel(e, sheets)]
        if skipped:
            log.info("Izlaistas %d rindas, kas nav nevienā Excel lapā: %s", len(skipped),
                     ", ".join(e.script for e in skipped))
    if regcodes:
        entries = [e for e in entries if e.regcode in regcodes]
    if scripts:
        entries = [e for e in entries if e.script in scripts]
    if not entries:
        log.error("Neviena banku saraksta rinda neatbilst filtram")
        return 2

    try:
        manual = read_manual(base)
    except ValueError as e:  # bojāts fails — manuālās rindas tad būs ar kļūdu (skripts tām nestrādā)
        log.error("%s", e)
        manual = {}
    # Visu banku skrāpēšanā manuālajām likmēm jābūt ievadītām pēc iepriekšējās visu banku skrāpēšanas
    since = last_full_run(base) if full_run else None
    results = scrape_all(entries, Registry(base / "data" / "registry_cache.json"), manual, since)
    if full_run:
        save_full_run(base, started)
    conn = db.connect(base)
    db.update_status(conn, results, started)
    conn.close()
    rates_path, status_path = save_run(results, started, base / "data" / "vesture")
    log.info("Vēsture saglabāta: %s, %s", rates_path.name, status_path.name)

    all_ok = all(r.ok for r in results)
    # Excel kavē tikai to rindu kļūdas, kuru likmes nonāk Excel lapās
    excel_ok = all(r.ok for r in results if affects_excel(r.entry, sheets))
    outside = [r for r in results if not r.ok and not affects_excel(r.entry, sheets)]
    if outside:
        log.info("Kļūdas rindās, kas Excel neietekmē (Excel tās nekavē): %s",
                 ", ".join(f"{r.bank_name} ({r.entry.script})" for r in outside))
    excel_name, warnings, excel_error = None, [], ""
    if excel_ok and full_run:
        xlsx = base / "output" / f"likmes_{started:%Y-%m-%d}.xlsx"
        try:
            warnings = build_excel(rates_frame(results), xlsx, sheets)
            excel_name = xlsx.name
            log.info("Excel izveidots: %s", xlsx)
        except (OSError, ValueError) as e:  # dati vēsturē jau saglabāti; trūkst tikai Excel
            excel_error = str(e)
            log.error("Excel netika izveidots: %s", excel_error)
        for warning in warnings:
            log.warning(warning)
    elif not excel_ok:
        log.warning("Excel netiek veidots — ne visām Excel lapu bankām izdevās")
    else:
        log.info("Excel netiek veidots — palaistas tikai izvēlētās bankas")

    log.info("Kopsavilkums:\n%s", summary_text(results))
    notify(results, started, base / "data", excel_name, warnings, excel_error)
    return 0 if all_ok and not excel_error else 1


def main() -> None:
    parser = argparse.ArgumentParser(description="Banku likmju skrāpēšana")
    parser.add_argument("--regcode", nargs="*", help="skrāpēt tikai šīs bankas (regcode)")
    parser.add_argument("--skripts", nargs="*", help="skrāpēt tikai rindas ar šiem skriptiem")
    args = parser.parse_args()
    sys.exit(run(args.regcode, args.skripts))


if __name__ == "__main__":
    main()
