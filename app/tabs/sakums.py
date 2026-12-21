"""Sadaļa „Sākums”: īss lietotnes apraksts, plūsmas shēma un lietotāja ceļvedis (LIETOTAJA_PAMACIBA.md).

Statisks saturs bez servera daļas — redzams pirmais pēc vārda un paroles ievadīšanas.
"""
import re
from pathlib import Path

from markdown_it import MarkdownIt
from mdit_py_plugins.anchors import anchors_plugin
from shiny import ui

TAB_ID = "sakums"
GUIDE_FILE = Path(__file__).resolve().parents[2] / "LIETOTAJA_PAMACIBA.md"
# Mājiņas ikona (SVG lapā, bez ārējiem pakalpojumiem)
HOME_ICON = ui.HTML('<svg class="home-icon" viewBox="0 0 16 16" width="16" height="16" aria-hidden="true">'
                    '<path d="M8 1.5 1 7.6h2v6.9h4v-4.5h2v4.5h4V7.6h2z" fill="currentColor"/></svg>')

INTRO = [
    "Iknedēļas banku termiņnoguldījumu un krājkontu likmju skrāpēšanu veic virtuālā mašīna (VM), nevis šī "
    "lietotne: VM pēc grafika palaiž katras bankas skriptu, saglabā likmju vēsturi, izveido Excel failu ar "
    "rezultātu tabulām un e-pastā paziņo, kas izdevās un kas ne.",
    "Šī lietotne galvenokārt paredzēta skrāpēšanas skriptu pārvaldīšanai, nevis to regulārai izpildei: tajā var "
    "pievienot jaunas bankas un jaunus produktus (ar savu skriptu), mainīt, kurās rezultātu tabulās likmes "
    "nonāk, un labot pašas rezultātu tabulas.",
    "To lieto problēmgadījumos: ja skripts vairs nedarbojas, to var izlabot kopā ar MI asistentu (izmaiņas "
    "nonāk VM tikai pēc testa lietotnē un tava apstiprinājuma), bet, ja bankas lapā traucē robotu pārbaude, "
    "likmes var ievadīt manuāli vai iedot MI asistentam likmju tabulas ekrānšāviņu.",
    "Lietotne noder arī analītikai: tajā var apskatīt rezultātu tabulas, salīdzināt likmju izmaiņas un "
    "lejupielādēt Excel failus.",
]


def _box(title: str, text: str, kind: str = ""):
    return ui.div(ui.div(title, class_="flow-title"), ui.div(text, class_="flow-text"), class_=f"flow-box {kind}")


def _arrow(label: str, both: bool = False, down: bool = False, sign: str = ""):
    sign = sign or (("⇅" if both else "↓") if down else ("⟷" if both else "⟶"))
    return ui.div(ui.div(sign, class_="flow-arrow"), ui.div(label, class_="flow-label"),
                  class_="flow-link flow-down" if down else "flow-link")


def _at(item, row: int, col: int):
    """Elements shēmas režģī (rinda, kolonna) — lai blakus sistēmas atrodas zem tās, ar ko tās saistītas."""
    return ui.div(item, style=f"grid-row: {row}; grid-column: {col};")


def flow():
    """Shēma: lietotājs → lietotne ⟷ VM → bankas; zem lietotnes MI, pa kreisi zem tās rezerves kopija, zem VM e-pasts."""
    return ui.div(
        _at(_box("Lietotājs", "pārlūkā: vārds un parole", "flow-user"), 1, 1),
        _at(_arrow("darbības"), 1, 2),
        _at(_box("Shiny lietotne", "Posit Connect: izmaiņas, tests, analītika", "flow-app"), 1, 3),
        _at(_arrow("SSH / SFTP", both=True), 1, 4),
        _at(_box("Linux VM", "cron reizi nedēļā: skripti, vēsture, Excel", "flow-vm"), 1, 5),
        _at(_arrow("skrāpēšana"), 1, 6),
        _at(_box("Banku mājaslapas", "likmju tabulas", "flow-bank"), 1, 7),
        _at(_arrow("jautājumi un rīki", both=True, down=True), 2, 3),
        _at(_box("MI asistents", "Claude / Open WebUI: palīdz labot skriptus un analizēt", "flow-side"), 3, 3),
        _at(_arrow("kopija pēc katras izmaiņas", down=True, sign="↙"), 2, 2),
        _at(_box("Rezerves repozitorijs", "GitHub / GitLab: skriptu un sarakstu kopija", "flow-side"), 3, 1),
        _at(_arrow("kopsavilkums", down=True), 2, 5),
        _at(_box("E-pasts", "lietotājam: kas izdevās un kas ne", "flow-side"), 3, 5),
        class_="flow")


# Ceļš līdz rezultāta failam: (solis, paskaidrojums, bultas uz nākamo soli teksts, kad neizdodas — virsraksts, teksts)
RESULT_STEPS = [
    ("1. Skrāpēšana sākas", "VM pēc grafika (cron reizi nedēļā) vai ar pogu „Palaist visas bankas”", "sākta",
     "Nesākas", "VM izslēgta vai grafiks nav iestatīts — nav ne faila, ne e-pasta"),
    ("2. Skripti nolasa likmes", "katram produktam, kas ir kādā rezultātu tabulā, skripts nolasa bankas lapu",
     "skripti izdevās", "Kaut vienam skriptam kļūda", "bankas lapa mainījusies, traucē robotu pārbaude, nav "
     "nevienas likmes vai tās neatbilst formātam"),
    ("3. Manuāli ievadītās likmes", "produktiem „Traucē robots” skriptu nepalaiž — ņem likmes, ko ievadīja "
     "lietotājs („Veikt izmaiņas” → „Skripti” → „Ievadīt likmes”)", "likmes svaigas",
     "Likmes nav ievadītas no jauna", "tām jābūt ievadītām pēc iepriekšējās visu banku skrāpēšanas vai šīs "
     "skrāpēšanas dienā; citādi produktam kļūda „ievadi likmes no jauna”, e-pastā — atgādinājums"),
    ("4. Rezultātu tabulas", "likmes saliek tabulās to secībā, ar to termiņu kolonnām; pēdējā — „Info”",
     "tabulas pareizas", "Kļūda rezultātu tabulās", "rezultātu tabulu saraksts ir kļūdains vai viens skripts "
     "vienā tabulā ir divreiz"),
]


def result_flow():
    """Shēma: soļi līdz Excel failam; zem katra — kad tas neizdodas (tad Excel netiek veidots)."""
    items = []
    for n, (title, text, link, fail_title, fail_text) in enumerate(RESULT_STEPS):
        col = 2 * n + 1
        items += [_at(_box(title, text, "flow-step"), 1, col), _at(_arrow(link), 1, col + 1),
                  _at(_arrow("neizdodas", down=True), 2, col),
                  _at(_box(fail_title, fail_text, "flow-fail"), 3, col)]
    last = 2 * len(RESULT_STEPS) + 1
    items += [_at(_box("Rezultāta fails", "likmes_GGGG-MM-DD.xlsx; e-pastā „visas izdevās”; lejupielāde — „Faili”",
                       "flow-ok"), 1, last),
              _at(_arrow("tomēr ievēro", down=True), 2, last),
              _at(_box("Brīdinājums", "termiņš, kuram rezultātu tabulā nav kolonnas, failā netiek iekļauts "
                       "(paliek vēsturē); e-pastā ieteikums pievienot kolonnu", "flow-warn"), 3, last)]
    return ui.div(
        ui.div(*items, class_="flow result-flow"),
        ui.div(ui.strong("Ja neizdevās: "), "Excel fails netiek veidots, bet veiksmīgo produktu likmes paliek vēsturē, "
               "un lietotnē pieejams pēdējais veiksmīgais fails. E-pastā un cilnē „Skriptu iedarbināšana virtuālajā "
               "mašīnā (VM)” redzams, kuram produktam kļūda → izlabo skriptu („Veikt izmaiņas” → „Skripti”, var ar MI) "
               "vai ievadi likmes manuāli → spied „Palaist visas bankas” vēlreiz.", ui.br(),
               ui.strong("Manuālās likmes: "), "pirms katras visu banku skrāpēšanas (arī pirms nedēļas grafika) "
               "produktiem „Traucē robots” likmes jāievada no jauna, citādi rezultāta fails netiks izveidots.",
               class_="flow-fix"))


def _slug(title: str) -> str:
    """Virsraksta enkurs kā GitHub (tāds ir pamācības satura rādītājā): mazie burti, bez pieturzīmēm, atstarpes → „-”."""
    return re.sub(r"\s", "-", re.sub(r"[^\w\s-]", "", title.strip().lower()))


def guide_html() -> str:
    """Pamācība HTML formā; HTML iekš markdown netiek atļauts (commonmark ar html=False)."""
    try:
        text = GUIDE_FILE.read_text(encoding="utf-8")
    except OSError:
        return "<p>Lietotāja pamācības fails nav atrasts.</p>"
    md = MarkdownIt("commonmark", {"html": False}).enable("table")
    md.use(anchors_plugin, min_level=2, max_level=3, slug_func=_slug)
    return md.render(text)


# Satura rādītāja saites ritina logu, nevis maina adresi: adreses „#…” ierakstu vēsturē pārlūka „Atpakaļ”
# (editor.js) uztvertu kā iziešanu no programmas. Ārējās saites atveras jaunā cilnē.
GUIDE_JS = """
document.addEventListener("click", (e) => {
  const a = e.target.closest("#guide_modal .guide a[href]");
  if (!a) return;
  const href = a.getAttribute("href");
  if (href.startsWith("#")) {
    e.preventDefault();
    const el = document.getElementById(decodeURIComponent(href.slice(1)));
    if (el) el.scrollIntoView({ behavior: "smooth", block: "start" });
  } else {
    a.target = "_blank"; a.rel = "noopener";
  }
});
"""


def guide_modal():
    """Lietotāja ceļvedis Bootstrap logā, ko atver poga bez servera. Saturu (output „guide_body”) serveris
    sūta tikai pēc pareizas paroles (app.py), jo Posit lapa ir publiska."""
    return ui.div(
        ui.div(ui.div(
            ui.div(ui.h5("Lietotāja ceļvedis", class_="modal-title"),
                   ui.tags.button(type="button", class_="btn-close", **{"data-bs-dismiss": "modal",
                                                                         "aria-label": "Aizvērt"}),
                   class_="modal-header"),
            ui.div(ui.output_ui("guide_body"), class_="modal-body guide"),
            ui.div(ui.tags.button("Aizvērt", type="button", class_="btn btn-secondary",
                                  **{"data-bs-dismiss": "modal"}), class_="modal-footer"),
            class_="modal-content"), class_="modal-dialog modal-xl modal-dialog-scrollable"),
        ui.tags.script(GUIDE_JS),
        id="guide_modal", class_="modal fade", tabindex="-1", **{"aria-hidden": "true"})


def tab_ui():
    return ui.card(
        ui.card_header("Banku likmes — sākums"),
        ui.div(*(ui.p(s, class_="mb-1") for s in INTRO), class_="intro-text"),
        ui.div(ui.tags.button("Atvērt lietotāja ceļvedi", type="button", class_="btn btn-primary",
                              **{"data-bs-toggle": "modal", "data-bs-target": "#guide_modal"}),
               ui.span("soli pa solim: rezultāti, skriptu labošana, manuālās likmes, ko darīt, ja…",
                       class_="status-muted small ms-2"), class_="mt-2"),  # logs — guide_modal() lapas līmenī (app.py)
        ui.h6("Kā rodas rezultāta fails un kad tas netiek izveidots", class_="mt-3"),
        result_flow(),
        ui.h6("Kā sistēmas ir saistītas", class_="mt-4"),
        flow(),
        ui.p("Sāc ar izvēlni kreisajā pusē: „Veikt izmaiņas” — skripti, banku produkti un rezultātu tabulas; "
             "„Skriptu iedarbināšana virtuālajā mašīnā (VM)” — skrāpēšana un tās statuss; „Analītika” un „Faili” — "
             "rezultāti.", class_="status-muted small mt-3"),
    )
