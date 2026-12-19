"""Palaidiena kopsavilkums: e-pasts lietotājiem un fails data/pedejais_kopsavilkums.json.

Fails tiek rakstīts vienmēr, lai lietotne kopsavilkumu parādītu arī tad, ja e-pasts nav
iestatīts vai nosūtīt neizdevās. SMTP iestatījumi — VM .env failā.
"""
import json
import logging
import os
import smtplib
import ssl
from datetime import datetime
from email.message import EmailMessage
from pathlib import Path

from scrapers.models import EntryResult

log = logging.getLogger(__name__)

SUMMARY_FILE = "pedejais_kopsavilkums.json"
EMAIL_SENT, EMAIL_NOT_SET, EMAIL_FAILED = "nosūtīts", "nav iestatīts", "kļūda"


def summary_text(results: list[EntryResult]) -> str:
    ok = [r for r in results if r.ok]
    failed = [r for r in results if not r.ok]
    lines = [f"Izdevās: {len(ok)} no {len(results)}"]
    lines += [f"  ✓ {r.bank_name} — {r.entry.product}, {r.entry.segment} ({len(r.rates)} likmes"
              + (f", {r.manual_note or 'ievadītas manuāli'} — traucē robots)" if r.manual else ")") for r in ok]
    if failed:
        lines.append(f"Neizdevās: {len(failed)}")
        lines += [f"  ✗ {r.bank_name} — {r.entry.product}, {r.entry.segment}: {r.error}" for r in failed]
    return "\n".join(lines)


def subject_text(results: list[EntryResult], started: datetime, excel_error: str = "",
                 excel_name: str | None = None, full_run: bool = False) -> str:
    failed = sum(not r.ok for r in results)
    day = f"{started:%Y-%m-%d}"
    if failed:  # visu banku skrāpēšanā uzreiz redzams, vai Excel ir (to kavē tikai Excel lapu rindu kļūdas)
        excel = (", Excel izveidots" if excel_name else ", Excel nav izveidots") if full_run else ""
        return f"Likmes {day}: neizdevās {failed} no {len(results)}{excel}"
    manual = sum(r.manual for r in results)
    if excel_error:
        return f"Likmes {day}: visas {len(results)} izdevās, bet Excel nav izveidots"
    if manual and manual == len(results):  # piem., pēc manuālas ievades VM ierakstīja tikai šo rindu
        return f"Likmes {day}: manuāli ievadītās likmes veiksmīgi saglabātas VM"
    return f"Likmes {day}: visas {len(results)} izdevās" + (f" (manuāli ievadītas: {manual})" if manual else "")


def body_text(results: list[EntryResult], started: datetime, excel_name: str | None,
              warnings: list[str] | None = None, excel_error: str = "") -> str:
    parts = [f"Skrāpēšana sākta {started:%Y-%m-%d %H:%M}.", "", summary_text(results), ""]
    saved = [r for r in results if r.manual and r.ok]
    if saved:  # lietotājam jāredz, ka viņa ievadītās likmes VM ir saglabātas
        parts += ["Manuāli ievadītās likmes veiksmīgi saglabātas VM:",
                  *(f"  ✓ {r.bank_name} — {r.entry.product}, {r.entry.segment}: {len(r.rates)} likmes" for r in saved),
                  ""]
    if excel_name:
        parts.append(f"Excel fails izveidots: {excel_name}")
        if any(not r.ok for r in results):  # Excel kavē tikai Excel lapu rindu kļūdas
            parts.append("Neizdevušās rindas nav nevienā Excel lapā, tāpēc Excel failu neietekmē.")
    elif excel_error:
        parts.append(f"Excel fails netika izveidots: {excel_error}")
    elif any(not r.ok for r in results):
        parts.append("Excel fails netika izveidots, jo ne visām bankām izdevās. "
                     "Lietotnē pieejams pēdējais veiksmīgais fails; kļūdas var labot sadaļā „Veikt izmaiņas” → „Skripti un banku saraksts”.")
    if any(r.manual and not r.ok for r in results):  # atgādinājums: likmes jāievada cilvēkam
        parts += ["", "Bankām, kuru lapā traucē robotu pārbaude, likmes jāievada manuāli lietotnē: "
                      "„Veikt izmaiņas” → „Skripti un banku saraksts” → rindas poga „Ievadīt likmes”. Pēc tam palaid visas bankas vēlreiz."]
    if warnings:
        parts += ["", "Brīdinājumi:", *(f"  ! {w}" for w in warnings)]
    return "\n".join(parts)


def send_email(subject: str, body: str) -> None:
    """Nosūta e-pastu. Ports 465 — SSL, citādi STARTTLS. Kļūdas gadījumā — izņēmums."""
    host = os.getenv("SMTP_HOST", "")
    recipients = [a.strip() for a in os.getenv("EMAIL_TO", "").split(",") if a.strip()]
    port = int(os.getenv("SMTP_PORT") or 587)
    user, password = os.getenv("SMTP_USER", ""), os.getenv("SMTP_PASSWORD", "")

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = os.getenv("SMTP_FROM") or user
    msg["To"] = ", ".join(recipients)
    msg.set_content(body)  # UTF-8 — garumzīmes saglabājas

    context = ssl.create_default_context()
    if port == 465:
        server = smtplib.SMTP_SSL(host, port, context=context, timeout=30)
    else:
        server = smtplib.SMTP(host, port, timeout=30)
        server.starttls(context=context)
    with server:
        if user:
            server.login(user, password)
        server.send_message(msg)


def notify(results: list[EntryResult], started: datetime, data_dir: Path,
           excel_name: str | None = None, warnings: list[str] | None = None,
           excel_error: str = "", full_run: bool = False) -> str:
    """Nosūta kopsavilkumu un saglabā to failā. Atgriež e-pasta statusu."""
    subject = subject_text(results, started, excel_error, excel_name, full_run)
    body = body_text(results, started, excel_name, warnings, excel_error)
    error = ""
    if not os.getenv("SMTP_HOST") or not os.getenv("EMAIL_TO"):
        status = EMAIL_NOT_SET
        log.warning("E-pasts nav iestatīts (SMTP_HOST, EMAIL_TO) — kopsavilkums tikai žurnālā")
    else:
        try:
            send_email(subject, body)
            status = EMAIL_SENT
            log.info("E-pasts nosūtīts")
        except Exception as e:  # e-pasta kļūme nedrīkst apturēt palaidienu
            status, error = EMAIL_FAILED, f"{type(e).__name__}: {e}"
            log.error("E-pastu neizdevās nosūtīt: %s", error)

    data_dir = Path(data_dir)
    data_dir.mkdir(parents=True, exist_ok=True)
    (data_dir / SUMMARY_FILE).write_text(json.dumps({
        "laiks": started.isoformat(timespec="seconds"), "temats": subject, "teksts": body,
        "epasts": status, "epasta_kļūda": error,
    }, ensure_ascii=False, indent=1), encoding="utf-8")
    return status
