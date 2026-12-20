"""MI rīki kā parastas Python funkcijas (21. funkcija un analītika — 16.; vēlāk tās pašas var atklāt caur MCP — 25.).

Rīki tikai lasa (VM, bankas lapu) vai sagatavo tekstu. Nosūtīt uz VM var tikai lietotājs
ar pogu „Apstiprināt”. Rezultāti ir īss teksts, lai ar tiem tiktu galā arī mazāks modelis.
"""
import re

from bs4 import BeautifulSoup, Comment

import analytics
import anomalies
import excel_data
import vm_data
import vm_files
from scrapers.base import make_session, render_page

PAGE_LIMIT = 30_000  # zīmes; garāku lapu saīsina, lai tā ietilptu modeļa kontekstā
SCRIPT_NAME = re.compile(r"[a-z0-9_]+")
DROP_TAGS = ("script", "style", "noscript", "svg", "nav", "footer", "header", "iframe", "form", "img",
             "link", "meta", "button")
KEEP_ATTRS = ("id", "class", "data-id", "colspan", "rowspan")


def list_banks(vm) -> str:
    """Banku produkti (banks.csv) ar pēdējā skrāpēšanas notikuma statusu."""
    df = vm_data.latest_status(vm)
    return df[["banka", "regcode", "saite", "segments", "valsts", "produkts", "skripts", "statuss"]].to_csv(index=False)


def vm_errors(vm) -> str:
    """Produkti, kuriem pēdējā VM skrāpēšanas notikumā bija kļūda, ar kļūdas tekstu."""
    df = vm_data.latest_status(vm)
    df = df[df["statuss"] == "kļūda"]
    if df.empty:
        return "Pēdējā skrāpēšanas notikumā kļūdu nav."
    return "\n".join(f"- {r.banka} ({r.produkts}, {r.segments}), skripts {r.skripts}.py, saite {r.saite}: {r['kļūda']}"
                     for _, r in df.iterrows())


def list_scripts(vm) -> str:
    return ", ".join(f"{n}.py" for n in sorted(vm_files.bank_scripts(vm)))


def check_name(name: str) -> str:
    """Skripta nosaukums bez .py; aizsargā pret ceļiem ārpus scrapers/."""
    name = name.strip().removesuffix(".py").removeprefix("scrapers/")
    if not SCRIPT_NAME.fullmatch(name):
        raise ValueError(f"Nepareizs skripta nosaukums: {name!r}")
    return name


def read_script(vm, name: str) -> str:
    return vm.read_text(f"scrapers/{check_name(name)}.py")


def shorten_html(html: str, limit: int = PAGE_LIMIT) -> str:
    """Atstāj tabulas un tekstu (ar id/class, lai MI varētu uzrakstīt selektorus); izņem skriptus,
    stilus, navigāciju. Ja vēl par garu — paņem fragmentus ap „%” zīmēm."""
    soup = BeautifulSoup(html, "lxml")
    for tag in soup(DROP_TAGS):
        tag.decompose()
    for comment in soup.find_all(string=lambda s: isinstance(s, Comment)):
        comment.extract()
    for tag in soup.find_all(True):
        tag.attrs = {k: v for k, v in tag.attrs.items() if k in KEEP_ATTRS}
    body = soup.body or soup
    text = re.sub(r"\s+", " ", str(body))
    text = re.sub(r"<(div|span)>\s*</\1>", "", text)
    if len(text) <= limit:
        return text
    pieces, end = [], -1
    for m in re.finditer("%", text):  # fragmenti ap likmēm
        if m.start() < end:
            continue
        start, end = max(m.start() - 1500, end + 1), m.start() + 1500
        pieces.append(text[start:end])
        if sum(map(len, pieces)) > limit:
            break
    shown = " … ".join(pieces) if pieces else text[:limit]
    return f"[Lapa saīsināta: {len(text)} zīmes, rādīti fragmenti ap „%”]\n{shown[:limit]}"


def fetch_page(url: str, browser: bool = False) -> str:
    """Bankas lapas saīsināts HTML. browser=True — atver ar Chromium (ja likmes ielādē JavaScript)."""
    if not url.startswith(("http://", "https://")):
        raise ValueError("Saitei jāsākas ar http:// vai https://")
    if browser:
        html = render_page(url)
    else:
        with make_session() as session:
            response = session.get(url)
            if response.status_code in (403, 429, 503):  # parasti — aizsardzība pret robotiem
                raise ValueError(f"Lapa atteica (HTTP {response.status_code}) — iespējams, robotu aizsardzība; "
                                 "mēģini browser=true, citādi lūdz lietotājam nokopēt likmju tabulas HTML "
                                 "(soļi — noteikumos); manuālās ievades laikā — ekrānšāviņu")
            response.raise_for_status()
            html = response.text
    page = shorten_html(html)
    hint = "" if browser or "%" in page else "\n[Lapā nav „%” — iespējams, likmes ielādē JavaScript; mēģini browser=true]"
    if robot_check(html):
        hint += ("\n[Lietotnes piezīme: lapā, šķiet, ir robotu pārbaude (captcha) — skripts likmes no tās iegūt "
                 "nevarēs; lūdz lietotājam nokopēt likmju tabulas HTML (soļi — noteikumos), manuālās "
                 "ievades laikā — ekrānšāviņu]")
    return page + hint


ROBOT_MARKERS = ("captcha", "are you a robot", "are you human", "verify you are human", "cf-challenge",
                 "challenge-platform", "just a moment...", "esi robots", "neesat robots", "bot protection")


def robot_check(html: str) -> bool:
    """Vai lapā ir robotu pārbaude („Vai esi robots?”) — tad likmes ievada manuāli."""
    text = html.lower()
    return any(m in text for m in ROBOT_MARKERS)


def describe_test(result) -> str:
    """Testa rezultāts īsā tekstā modelim."""
    if result.ok:
        rows = result.rates.head(30).to_csv(index=False)
        return f"Tests izdevās: {len(result.rates)} likmes ({result.seconds} s).\n{rows}"
    parts = [f"Tests neizdevās: {result.error}"]
    if result.trace:
        parts.append(f"Vieta skriptā:\n{result.trace}")
    if result.output.strip():
        parts.append(f"Skripta izvade:\n{result.output[-1500:]}")
    return "\n".join(parts)


# ---------- Rezultātu analītika (tikai izveidotie Excel faili) ----------

def results_overview(vm) -> str:
    """Excel failu datumi un katras rezultātu tabulas veids, kolonnas un bankas (jaunākajā failā)."""
    data = excel_data.load_results(vm)
    names = excel_data.files(data)
    if not names:
        return "VM vēl nav neviena Excel faila."
    lines = [f"Excel faili (jaunākais pirmais): {', '.join(excel_data.file_date(n) for n in names)}"]
    for sheet in excel_data.sheets(data, names[0]):
        part = data[(data["fails"] == names[0]) & (data["lapa"] == sheet)]
        banks = sorted(b for b in part["banka"].unique() if b)
        lines.append(f"- „{sheet}” ({part['veids'].iloc[0]}); kolonnas: "
                     f"{'; '.join(excel_data.sheet_columns(data, names[0], sheet))}; bankas: {'; '.join(banks) or 'nav'}")
    return "\n".join(lines)


def result_table(vm, sheet: str, date: str = "", compare_to: str = "") -> dict:
    return analytics.result_table(excel_data.load_results(vm), sheet, date, compare_to)


def chart_history(vm, sheet: str, column: str, banks: str = "") -> dict:
    return analytics.chart_history(excel_data.load_results(vm), sheet, column, banks)


def chart_banks(vm, sheet: str, column: str, date: str = "") -> dict:
    return analytics.chart_banks(excel_data.load_results(vm), sheet, column, date)


def find_anomalies(vm) -> dict | str:
    return anomalies.report(excel_data.load_results(vm))


def chart_terms(vm, sheet: str, banks: str = "", date: str = "") -> dict:
    return analytics.chart_terms(excel_data.load_results(vm), sheet, banks, date)
