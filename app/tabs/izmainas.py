"""Sadaļa „Veikt izmaiņas”: trīs cilnes vienā izvēlnes punktā, bultas formā (likmju ceļš no kreisās uz labo).

- „Skripti” (tabs/skripti_pivot.py) — KĀ likmes nolasa: apskatīt, labot, testēt;
- „Banku produkti” (tabs/skripti.py) — banku saraksta rindas: KURU lapu skrāpēt un kurās Excel lapās likmes nonāk;
- „Rezultātu tabulas” (tabs/lapas.py) — pašas rezultātu tabulas (Excel faila lapas): nosaukums, veids, termiņi.

Cilnes paliek Shiny moduļi ar iepriekšējiem id ("skripti", "lapas"), tāpēc to ievades un JS nemainās;
„Skripti” un skripta logs ir moduļa "skripti" daļas (tās pašas pogas un skripta logs).
"""
from shiny import ui

from tabs import lapas, skripti

TAB_ID = "izmainas_tab"   # iekšējo cilņu id (ui.update_navset(TAB_ID, selected=...))
SCRIPTS, SHEETS = "skripti", "lapas"
PIVOT, PIVOT_TITLE = "parvaldiba", "Skripti"
SCRIPTS_TITLE = "Banku produkti"
SHEETS_TITLE = "Rezultātu tabulas"


def _label(title: str, first: str, rest: str):
    """Cilnes virsraksts ar īsu paskaidrojumu zem tā (pirmais vārds trekns) — lai redzams, kas cilnē ir."""
    return ui.span(ui.span(title, class_="change-tab-title"),
                   ui.span(ui.strong(first), " ", rest, class_="change-tab-hint"))


def tab_ui(tab_id: str):
    return ui.div(
        ui.navset_tab(
            ui.nav_panel(_label(PIVOT_TITLE, "kā", "likmes nolasa: apskatīt, labot, testēt"),
                         skripti.pivot_ui(SCRIPTS), value=PIVOT),
            ui.nav_panel(_label(SCRIPTS_TITLE, "kurās", "Excel lapās nonāk likmes"),
                         skripti.tab_ui(SCRIPTS), value=SCRIPTS),
            ui.nav_panel(_label(SHEETS_TITLE, "Excel", "faila lapas: veids, termiņi, secība"),
                         lapas.tab_ui(SHEETS), value=SHEETS),
            id=TAB_ID,
        ),
        skripti.dialog_ui(SCRIPTS),  # skripta un MI logs — ārpus cilnēm, lai atveras no abām
        class_="change-tabs steps",
    )


def tab_server(tab_id: str, ctx) -> None:
    skripti.tab_server(SCRIPTS, ctx=ctx)
    lapas.tab_server(SHEETS, ctx=ctx)
