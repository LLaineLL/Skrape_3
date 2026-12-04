"""Cilne „Pārskats”: katras bankas pēdējais statuss, kļūdas un skrāpēšanas palaišana VM (12., 13., 18.)."""
from shiny import module, reactive, render, ui

import vm_data
from .common import Ctx, call, need_vm, status_class

COLUMNS = ["banka", "produkts", "segments", "valsts", "skripts", "statuss", "likmju_skaits", "laiks"]


@module.ui
def tab_ui():
    return ui.layout_columns(
        ui.card(
            ui.card_header("Skrāpēšana VM"),
            ui.output_ui("run_state"),
            ui.div(ui.input_action_button("reload", "Pārlādēt", class_="btn-outline-secondary"),
                   ui.input_action_button("run_all", "Palaist visas bankas", class_="btn-primary"),
                   class_="d-flex gap-2"),
        ),
        ui.card(ui.card_header("Pēdējā palaidiena kopsavilkums"), ui.output_ui("summary")),
        ui.card(
            ui.card_header("Banku statuss — pēdējais rezultāts katrai banks.csv rindai"),
            ui.output_ui("no_vm"),
            ui.output_data_frame("status_table"),
            ui.output_ui("details"),
        ),
        col_widths=[5, 7, 12],
    )


@module.server
def tab_server(input, output, session, ctx: Ctx):
    running = reactive.Value(False)

    @reactive.calc
    def status():
        ctx.refresh()
        input.reload()
        return call(vm_data.latest_status, ctx.vm) if ctx.vm else None

    @reactive.effect
    def _check_running():  # sākumā un pēc „Pārlādēt” — varbūt palaidiens jau notiek (piem., cron)
        input.reload()
        if ctx.vm:
            running.set(bool(call(vm_data.is_running, ctx.vm)))

    @reactive.effect
    def _poll():
        if not running():
            return
        reactive.invalidate_later(5)
        if not call(vm_data.is_running, ctx.vm):
            running.set(False)
            ctx.bump()
            ui.notification_show("Skrāpēšana VM pabeigta — statuss atjaunots", type="message")

    def start(regcode: str = "", script: str = "") -> None:
        if not ctx.vm:
            return
        if call(vm_data.is_running, ctx.vm):
            ui.notification_show("Skrāpēšana VM jau notiek — pagaidi, līdz tā beidzas", type="warning")
        elif call(vm_data.start_run, ctx.vm, regcode, script):
            running.set(True)
            ui.notification_show("Skrāpēšana VM palaista", type="message")

    @reactive.effect
    @reactive.event(input.run_all)
    def _run_all():
        start()

    @reactive.effect
    @reactive.event(input.run_row)
    def _run_row():
        row = selected_row()
        if row is not None:
            start(row["regcode"], row["skripts"])

    @render.ui
    def run_state():
        if need_vm(ctx):
            return ui.p("VM nav pieslēgta.", class_="status-muted")
        if not running():
            return ui.p("Šobrīd skrāpēšana nenotiek.", class_="status-muted")
        reactive.invalidate_later(5)
        tail = call(vm_data.log_tail, ctx.vm) or ""
        return ui.div(ui.p(ui.span("Notiek skrāpēšana… ", class_="spinner-border spinner-border-sm"),
                           " (žurnāla pēdējās rindas)"), ui.div(tail, class_="log-box"))

    @render.ui
    def summary():
        ctx.refresh()
        input.reload()
        if not ctx.vm:
            return None
        data = call(vm_data.summary, ctx.vm)
        if not data:
            return ui.p("Kopsavilkuma vēl nav — VM vēl nav palaista.", class_="status-muted")
        email = data.get("epasts", "")
        email_text = f"E-pasts: {email}" + (f" — {data['epasta_kļūda']}" if data.get("epasta_kļūda") else "")
        return ui.div(ui.strong(data.get("temats", "")),
                      ui.div(data.get("teksts", ""), class_="summary-box mt-2"),
                      ui.p(email_text, class_="status-ok mt-2" if email == "nosūtīts" else "status-muted mt-2"))

    @render.ui
    def no_vm():
        return need_vm(ctx)

    @render.data_frame
    def status_table():
        df = status()
        if df is None:
            return None
        errors = [i for i, s in enumerate(df["statuss"]) if s == "kļūda"]
        styles = [{"rows": errors, "style": {"background-color": "#fdecea"}}] if errors else None
        return render.DataGrid(df[COLUMNS], selection_mode="row", width="100%", styles=styles)

    def selected_row():
        df = status()
        selection = status_table.cell_selection()
        if df is None or not selection or not selection["rows"]:
            return None
        return df.iloc[selection["rows"][0]]

    @render.ui
    def details():
        row = selected_row()
        if row is None:
            return ui.p("Izvēlies rindu tabulā, lai redzētu kļūdas tekstu un palaistu skrāpēšanu tikai šai bankai.",
                        class_="status-muted mt-2")
        parts = [
            ui.h6(f"{row['banka']} — {row['produkts']}, {row['segments']}"),
            ui.p("Statuss: ", ui.span(row["statuss"], class_=status_class(row["statuss"])),
                 f" · {row['laiks']}" if row["laiks"] else "", " · skripts ", ui.code(f"{row['skripts']}.py"),
                 " · ", ui.a("bankas lapa", href=row["saite"], target="_blank")),
        ]
        if row["kļūda"]:
            parts.append(ui.div(row["kļūda"], class_="error-box"))
        parts.append(ui.input_action_button("run_row", "Palaist šo banku VM", class_="btn-outline-primary mt-2"))
        return ui.div(*parts, class_="mt-3")
