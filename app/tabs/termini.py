"""Cilne „Excel termiņi”: lapu 2–4 termiņu kolonnas (config/excel_termini.csv), nosūtīšana uz VM (30.)."""
import csv
import io

from shiny import module, reactive, render, ui

import vm_files
from runner.export import TERM_SHEETS, TERMS_FILE, load_excel_terms
from .common import Ctx, call, need_vm, show_backup

FILE = f"config/{TERMS_FILE}"


def _input_id(n: int) -> str:
    return f"terms_{n}"


@module.ui
def tab_ui():
    fields = [ui.input_text(_input_id(n), title, width="100%") for n, title in enumerate(TERM_SHEETS)]
    return ui.card(
        ui.card_header("Excel lapu 2–4 termiņu kolonnas"),
        ui.output_ui("no_vm"),
        ui.p("Termiņi mēnešos, atdalīti ar semikolu (piem., 1;3;6;12). Lai pievienotu kolonnu, "
             "ieraksti termiņu; lai noņemtu — izdzēs to. Secība nav svarīga — Excel tos sakārto.",
             class_="status-muted"),
        *fields,
        ui.output_ui("check"),
        ui.input_text("message", "Izmaiņu apraksts (commit)", width="100%",
                      placeholder="piem., pievienots 2 mēnešu termiņš"),
        ui.div(ui.input_action_button("send", "Nosūtīt uz VM", class_="btn-primary"),
               ui.input_action_button("reload", "Atcelt izmaiņas un pārlādēt", class_="btn-outline-secondary"),
               class_="d-flex gap-2"),
    )


@module.server
def tab_server(input, output, session, ctx: Ctx):
    loaded = reactive.Value(("", ""))

    @reactive.effect
    def _load():
        ctx.refresh()
        input.reload()
        if not ctx.vm:
            return
        result = call(vm_files.read_file, ctx.vm, FILE)
        if not result:
            return
        loaded.set(result)
        rows = {r["lapa"]: r["termini"] for r in csv.DictReader(io.StringIO(result[0]))}
        for n, title in enumerate(TERM_SHEETS):
            ui.update_text(_input_id(n), value=rows.get(title, ""))

    def as_text() -> str:
        out = io.StringIO()
        writer = csv.writer(out, lineterminator="\n")
        writer.writerow(["lapa", "termini"])
        for n, title in enumerate(TERM_SHEETS):
            parts = [p.strip() for p in input[_input_id(n)]().replace(",", ";").split(";") if p.strip()]
            # Sakārto, lai failā būtu pārskatāmi (Excel tos sakārto jebkurā gadījumā)
            parts.sort(key=lambda p: (not p.isdigit(), int(p) if p.isdigit() else 0, p))
            writer.writerow([title, ";".join(parts)])
        return out.getvalue()

    @render.ui
    def no_vm():
        return need_vm(ctx)

    @render.ui
    def check():
        error = vm_files.validate_text(load_excel_terms, as_text())
        if error:
            return ui.div(error, class_="error-box mb-3")
        return ui.p("Saraksts ir pareizs.", class_="status-ok")

    @reactive.effect
    @reactive.event(input.send)
    def _send():
        text, message = as_text(), input.message().strip()
        error = vm_files.validate_text(load_excel_terms, text)
        if error or not message:
            ui.notification_show(error or "Ievadi izmaiņu aprakstu", type="error")
            return
        result = call(vm_files.save_files, ctx.vm, {FILE: (text, loaded()[1])}, ctx.user(),
                      f"excel_termini.csv: {message}")
        if result:
            ui.notification_show("Excel termiņi nosūtīti uz VM" + (f" (commit {result.commit})" if result.commit
                                                                   else " (izmaiņu nebija)"), type="message")
            show_backup(result.backup)
            ui.update_text("message", value="")
            ctx.bump()
