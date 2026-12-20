"""Sadaļas „Veikt izmaiņas” cilne „Skriptu pārvaldība”: skripti grupēti Banka → Lapa → Paveids → Skripts, Statuss.

Mērķis — lai lietotājs jūt, ka labo skriptu (KĀ likmes nolasa), nevis banku saraksta rindu. Rindas pogas ir tikai
skripta pogas („Apskatīt/labot skriptu”, „Ar MI testēt vietni”, „Ievadīt likmes”); tās apstrādā tas pats modulis
"skripti" (tabs/skripti.py), un skripts atveras tajā pašā logā.
"""
import json

from shiny import module, reactive, render, ui

import bank_rows
import excel_grid
import vm_files
from .common import call


def _proxy(target: str, label: str, cls: str, title: str = ""):
    """Poga, kas nospiež cilnes „Skripti un banku saraksts” pogu (viens apstrādātājs abām cilnēm)."""
    js = f"document.getElementById({json.dumps(module.resolve_id(target))}).click()"
    return ui.tags.button(label, type="button", class_=f"btn btn-sm {cls}", onclick=js, title=title or None)


def pivot_card():
    toolbar = ui.div(
        _proxy("new_script", "+ Pievienot skriptu", "btn-outline-primary"),
        _proxy("new_manual", "+ Pievienot likmes manuāli", "btn-outline-warning",
               "Bankām, kuru lapā traucē robotu pārbaude („Vai esi robots?”)"),
        _proxy("reload", "Pārlādēt", "btn-outline-secondary",
               "Nolasīt no VM no jauna visas „Veikt izmaiņas” cilnes"),  # smilšu pulkstenis — no oriģinālās pogas
        class_="d-flex gap-2 align-items-center flex-wrap mb-2 toolbar")
    note = ui.p("Katrs skripts nosaka, KĀ no bankas lapas tiek nolasītas likmes. Rinda redzama katrā rezultātu "
                "tabulā, kurā skripta likmes nonāk. Lai mainītu, KURU lapu skrāpēt vai kurās tabulās likmes nonāk, "
                "izmanto cilni „Skripti un banku saraksts”.", class_="info-note")
    return ui.card(note, toolbar, ui.div(ui.output_ui("pivot_table"), class_="excel-grid"))


def pivot_server(input, ctx, overview, buttons_for, run_action, action_id: str) -> None:
    @reactive.calc
    def pivot():
        data = overview()
        if data is None:
            return None
        variants = call(vm_files.script_variants, ctx.vm, data["scripts"]) or {}
        return bank_rows.pivot_view(data["table"], data["scripts"], data["latest"], data["sheets"], variants)

    @render.ui
    def pivot_table():
        found = pivot()
        if found is None:
            return None
        df, refs = found
        actions = [buttons_for(n, idx, script, row_buttons=False, target=action_id)
                   for n, (idx, script) in enumerate(refs)]
        return excel_grid.table(df, key="Skriptu pārvaldība", actions=actions, actions_last=True,
                                merged=["Banka"], colors={"Statuss": bank_rows.STATUS_COLORS})

    @reactive.effect
    @reactive.event(input.pivot_action)
    def _pivot_action():
        action, _, n = input.pivot_action().partition(":")
        found = pivot()
        if found is None or not n.isdigit() or int(n) >= len(found[1]):
            return
        run_action(action, *found[1][int(n)])
