"""Sadaļa „Sākums”: īss lietotnes apraksts un plūsmas shēma (iesaistītās sistēmas un to saistība).

Statisks saturs bez servera daļas — redzams pirmais pēc vārda un paroles ievadīšanas.
"""
from shiny import ui

TAB_ID = "sakums"
# Mājiņas ikona (SVG lapā, bez ārējiem pakalpojumiem)
HOME_ICON = ui.HTML('<svg class="home-icon" viewBox="0 0 16 16" width="16" height="16" aria-hidden="true">'
                    '<path d="M8 1.5 1 7.6h2v6.9h4v-4.5h2v4.5h4V7.6h2z" fill="currentColor"/></svg>')

INTRO = [
    "Šī lietotne apkopo banku termiņnoguldījumu un krājkontu likmes no banku mājaslapām un sagatavo tās Excel "
    "failā ar rezultātu tabulām.",
    "Skrāpēšanu reizi nedēļā veic virtuālā mašīna (VM): tā palaiž katras bankas skriptu, saglabā likmju vēsturi "
    "un e-pastā paziņo, kas izdevās un kas ne.",
    "Lietotnē var pārvaldīt skriptus, banku produktus un rezultātu tabulas, palaist skrāpēšanu VM un analizēt "
    "likmju izmaiņas.",
    "Ja skripts vairs nedarbojas, to var izlabot kopā ar MI asistentu — izmaiņas nonāk VM tikai pēc testa "
    "lietotnē un tava apstiprinājuma.",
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


def tab_ui():
    return ui.card(
        ui.card_header("Banku likmes — sākums"),
        ui.div(*(ui.p(s, class_="mb-1") for s in INTRO), class_="intro-text"),
        ui.h6("Kā sistēmas ir saistītas", class_="mt-3"),
        flow(),
        ui.p("Sāc ar izvēlni kreisajā pusē: „Veikt izmaiņas” — skripti, banku produkti un rezultātu tabulas; "
             "„Skriptu iedarbināšana virtuālajā mašīnā (VM)” — skrāpēšana un tās statuss; „Analītika” un „Faili” — "
             "rezultāti.", class_="status-muted small mt-3"),
    )
