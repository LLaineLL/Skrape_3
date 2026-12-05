"""Cilne „Bankas”: config/banks.csv apskate un labošana, nosūtīšana uz VM ar commit (14.)."""
import io

import pandas as pd
from shiny import module, reactive, render, ui

import vm_files
from scrapers.base import BANKS_COLUMNS, load_banks
from scrapers.models import PRODUCTS, SEGMENTS
from .common import Ctx, call, need_vm, show_backup

FILE = "config/banks.csv"


@module.ui
def tab_ui():
    form = [
        ui.input_text("regcode", "regcode (LV bankām reģ. nr., ārzemju — valsts kods)", width="100%"),
        ui.input_text("url", "Saite uz likmju lapu", width="100%"),
        ui.layout_columns(
            ui.input_select("segments", "Segments", choices=list(SEGMENTS)),
            ui.input_select("produkts", "Produkts", choices=list(PRODUCTS)),
            ui.input_text("valsts", "Valsts (LV, LT, EE…)", value="LV"),
            col_widths=[4, 4, 4]),
        ui.input_selectize("skripts", "Skripts (no VM mapes scrapers/)", choices=[], width="100%"),
        ui.div(ui.input_action_button("save_row", "Saglabāt izvēlētajā rindā", class_="btn-outline-primary"),
               ui.input_action_button("add_row", "Pievienot kā jaunu rindu", class_="btn-outline-primary"),
               ui.input_action_button("delete_row", "Dzēst izvēlēto rindu", class_="btn-outline-danger"),
               class_="d-flex flex-wrap gap-2"),
    ]
    return ui.layout_columns(
        ui.card(ui.card_header("Banku saraksts (config/banks.csv VM)"), ui.output_ui("no_vm"),
                ui.output_data_frame("table")),
        ui.card(ui.card_header("Rinda"), *form),
        ui.card(ui.card_header("Nosūtīt uz VM"), ui.output_ui("pending"),
                ui.input_text("message", "Izmaiņu apraksts (commit)", width="100%",
                              placeholder="piem., pievienota Luminor krājkonta saite"),
                ui.div(ui.input_action_button("send", "Nosūtīt uz VM", class_="btn-primary"),
                       ui.input_action_button("reload", "Atcelt izmaiņas un pārlādēt", class_="btn-outline-secondary"),
                       class_="d-flex gap-2")),
        col_widths=[12, 7, 5],
    )


@module.server
def tab_server(input, output, session, ctx: Ctx):
    work = reactive.Value(None)      # darba kopija (DataFrame)
    loaded = reactive.Value(("", ""))  # (teksts, kontrolsumma) nolasīšanas brīdī

    @reactive.effect
    def _load():
        ctx.refresh()
        input.reload()
        if not ctx.vm:
            return
        result = call(vm_files.read_file, ctx.vm, FILE)
        if result:
            loaded.set(result)
            work.set(pd.read_csv(io.StringIO(result[0]), dtype=str, keep_default_na=False))
        scripts = [s for s in call(vm_files.bank_scripts, ctx.vm) or [] if not s.endswith("_common")]
        ui.update_selectize("skripts", choices=scripts)

    def as_text(df: pd.DataFrame) -> str:
        return df.reindex(columns=BANKS_COLUMNS).to_csv(index=False, lineterminator="\n")

    def form_row() -> dict:
        return {"regcode": input.regcode().strip(), "url": input.url().strip(), "segments": input.segments(),
                "valsts": input.valsts().strip().upper(), "produkts": input.produkts(),
                "skripts": input.skripts()}

    def check(df: pd.DataFrame) -> str:
        """Faila formāts (kā skrāpētājam) un vai skripts paredzēts rindas produktam."""
        error = vm_files.validate_text(load_banks, as_text(df))
        if not error and ctx.vm:
            error = call(vm_files.product_problems, ctx.vm, df) or ""
        return error

    def set_work(df: pd.DataFrame) -> None:
        error = check(df)
        if error:
            ui.notification_show(f"Rinda netika saglabāta: {error}", type="error", duration=10)
        else:
            work.set(df.reset_index(drop=True))

    def selected_index() -> int | None:
        selection = table.cell_selection()
        return selection["rows"][0] if selection and selection["rows"] else None

    @render.ui
    def no_vm():
        return need_vm(ctx)

    @render.data_frame
    def table():
        df = work()
        return None if df is None else render.DataGrid(df, selection_mode="row", width="100%")

    @reactive.effect
    def _fill_form():
        i, df = selected_index(), work()
        if i is None or df is None or i >= len(df):
            return
        row = df.iloc[i]
        ui.update_text("regcode", value=row["regcode"])
        ui.update_text("url", value=row["url"])
        ui.update_select("segments", selected=row["segments"])
        ui.update_select("produkts", selected=row["produkts"])
        ui.update_text("valsts", value=row["valsts"])
        ui.update_selectize("skripts", selected=row["skripts"])

    @reactive.effect
    @reactive.event(input.save_row)
    def _save_row():
        i, df = selected_index(), work()
        if i is None:
            ui.notification_show("Vispirms izvēlies rindu tabulā", type="warning")
            return
        df = df.copy()
        df.loc[i, BANKS_COLUMNS] = [form_row()[c] for c in BANKS_COLUMNS]
        set_work(df)

    @reactive.effect
    @reactive.event(input.add_row)
    def _add_row():
        set_work(pd.concat([work(), pd.DataFrame([form_row()])], ignore_index=True))

    @reactive.effect
    @reactive.event(input.delete_row)
    def _delete_row():
        i = selected_index()
        if i is None:
            ui.notification_show("Vispirms izvēlies rindu tabulā", type="warning")
            return
        work.set(work().drop(index=i).reset_index(drop=True))

    @render.ui
    def pending():
        df = work()
        if df is None:
            return None
        if as_text(df) == loaded()[0].replace("\r\n", "\n").lstrip("﻿"):
            return ui.p("Nenosūtītu izmaiņu nav.", class_="status-muted")
        return ui.p("Ir nenosūtītas izmaiņas — tās vēl nav VM.", class_="status-error")

    @reactive.effect
    @reactive.event(input.send)
    def _send():
        text, message = as_text(work()), input.message().strip()
        error = check(work())
        if error or not message:
            ui.notification_show(error or "Ievadi izmaiņu aprakstu", type="error", duration=12)
            return
        result = call(vm_files.save_files, ctx.vm, {FILE: (text, loaded()[1])}, ctx.user(),
                      f"banks.csv: {message}")
        if result:
            ui.notification_show("banks.csv nosūtīts uz VM" + (f" (commit {result.commit})" if result.commit
                                                               else " (izmaiņu nebija)"), type="message")
            show_backup(result.backup)
            ui.update_text("message", value="")
            ctx.bump()
