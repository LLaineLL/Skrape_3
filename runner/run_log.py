"""Visu banku skrāpēšanas ieraksti ārējai sistēmai: logs/visu_banku_skrapesana.jsonl.

Viena JSON rinda katrai visu banku skrāpēšanai (cron, „Palaist visas bankas”) — arī tad, ja tā avarēja.
Vienas bankas palaišana netiek ierakstīta. Ārējā sistēma ieraksta pēdējos ierakstus ar vm/likmes-export
(`pedejais`) un, ja Excel izveidots, paņem failu (`excel <nosaukums>`).

Lauki: sakts, beidzas, statuss (izdevās / kļūda / avārija), excel (faila nosaukums vai null),
excel_iemesls (kāpēc Excel nav), rindas {kopa, izdevas}, kludas [{banka, produkts, segments, skripts, kluda}],
bridinajumi.
"""
import json
import traceback
from datetime import datetime
from pathlib import Path

from scrapers.models import EntryResult

RECORD_FILE = "visu_banku_skrapesana.jsonl"
MAX_RECORDS = 200  # ~4 gadi, skrāpējot reizi nedēļā
OK, FAILED, CRASHED = "izdevās", "kļūda", "avārija"


def _time(moment: datetime) -> str:
    return moment.isoformat(timespec="seconds")


def result_record(started: datetime, results: list[EntryResult], excel_name: str | None,
                  excel_error: str = "", warnings: list[str] | None = None) -> dict:
    """Ieraksts pēc pabeigtas skrāpēšanas. Visu banku skrāpēšanā visas rindas ir Excel lapās."""
    failed = [r for r in results if not r.ok]
    if excel_name:
        reason = ""
    elif excel_error:
        reason = f"Excel netika izveidots: {excel_error}"
    elif failed:
        reason = f"neizdevās {len(failed)} no {len(results)} produktiem"
    else:
        reason = "Excel netika izveidots"
    return {
        "sakts": _time(started), "beidzas": _time(datetime.now()),
        "statuss": OK if excel_name else FAILED,
        "excel": excel_name, "excel_iemesls": reason,
        "rindas": {"kopa": len(results), "izdevas": len(results) - len(failed)},
        "kludas": [{"banka": r.bank_name, "produkts": r.entry.product, "segments": r.entry.segment,
                    "skripts": r.entry.script, "kluda": r.error} for r in failed],
        "bridinajumi": list(warnings or []),
    }


def problem_record(started: datetime, status: str, reason: str) -> dict:
    """Ieraksts, ja skrāpēšana nenotika līdz galam (avārija vai nav ko skrāpēt)."""
    return {"sakts": _time(started), "beidzas": _time(datetime.now()), "statuss": status, "excel": None,
            "excel_iemesls": reason, "rindas": {"kopa": 0, "izdevas": 0}, "kludas": [], "bridinajumi": []}


def crash_reason(error: BaseException) -> str:
    """Kļūdas teksts un izklāsta pēdējās rindas (pilns izklāsts — logs/run_all.log)."""
    trace = traceback.format_exception(type(error), error, error.__traceback__)
    tail = "".join(trace[-3:]).strip()
    return f"{type(error).__name__}: {error}\n{tail}"[-2000:]


def append(logs_dir: Path, record: dict, keep: int = MAX_RECORDS) -> None:
    """Pievieno ierakstu un atstāj pēdējos keep. Failu negroza logrotate, lai pēc rotācijas
    pēdējie ieraksti nepazustu; to pārraksta caur pagaidu failu, lai lasītājs neredz pusfailu."""
    logs_dir.mkdir(parents=True, exist_ok=True)
    path = logs_dir / RECORD_FILE
    lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    lines = [line for line in lines if line.strip()][-(keep - 1):] if keep > 1 else []
    lines.append(json.dumps(record, ensure_ascii=False))  # viena rinda — likmes-export to nolasa ar tail
    tmp = path.with_suffix(".tmp")
    tmp.write_text("\n".join(lines) + "\n", encoding="utf-8")
    tmp.replace(path)
