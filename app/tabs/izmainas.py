"""Sadaļa „Veikt izmaiņas”: trīs cilnes vienā izvēlnes punktā.

- „Skriptu pārvaldība” (tabs/skripti_pivot.py) — skripti pa bankām un rezultātu tabulām: apskatīt, labot, testēt;
- „Skripti un banku saraksts” (tabs/skripti.py) — KURAS bankas lapas skrāpēt, KĀ (skripts) un kurās rezultātu tabulās
  likmes nonāk;
- „Rezultātu tabulu saraksts” (tabs/lapas.py) — pašas rezultātu tabulas (Excel faila lapas): nosaukums, veids, termiņi.

Cilnes paliek Shiny moduļi ar iepriekšējiem id ("skripti", "lapas"), tāpēc to ievades un JS nemainās;
„Skriptu pārvaldība” un skripta logs ir moduļa "skripti" daļas (tās pašas pogas un skripta logs).
"""
from shiny import ui

from tabs import lapas, skripti

TAB_ID = "izmainas_tab"   # iekšējo cilņu id (ui.update_navset(TAB_ID, selected=...))
SCRIPTS, SHEETS = "skripti", "lapas"
PIVOT, PIVOT_TITLE = "parvaldiba", "Skriptu pārvaldība"
SCRIPTS_TITLE = "Skripti un banku saraksts"
SHEETS_TITLE = "Rezultātu tabulu saraksts"


def _label(title: str, hint: str):
    """Cilnes virsraksts ar īsu paskaidrojumu zem tā — lai bez atvēršanas redzams, kas cilnē ir."""
    return ui.span(ui.span(title, class_="change-tab-title"), ui.span(hint, class_="change-tab-hint"))


def tab_ui(tab_id: str):
    return ui.div(
        ui.navset_tab(
            ui.nav_panel(_label(PIVOT_TITLE, "skripti pa bankām un rezultātu tabulām: apskatīt, labot, testēt"),
                         skripti.pivot_ui(SCRIPTS), value=PIVOT),
            ui.nav_panel(_label(SCRIPTS_TITLE, "kuras bankas lapas skrāpēt, ar kādu skriptu un uz kurām tabulām"),
                         skripti.tab_ui(SCRIPTS), value=SCRIPTS),
            ui.nav_panel(_label(SHEETS_TITLE, "Excel faila lapas: nosaukums, veids, termiņu kolonnas, secība"),
                         lapas.tab_ui(SHEETS), value=SHEETS),
            id=TAB_ID,
        ),
        skripti.dialog_ui(SCRIPTS),  # skripta un MI logs — ārpus cilnēm, lai atveras no abām
        class_="change-tabs",
    )


def tab_server(tab_id: str, ctx) -> None:
    skripti.tab_server(SCRIPTS, ctx=ctx)
    lapas.tab_server(SHEETS, ctx=ctx)
