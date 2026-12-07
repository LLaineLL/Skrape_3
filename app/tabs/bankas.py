"""Cilne „Skriptu pārvaldība”: config/banks.csv kā rediģējama tabula, nosūtīšana uz VM ar commit (14.).

Šūnas labo tieši tabulā (dubultklikšķis); katru vērtību pārbauda uzreiz, visu failu — pirms nosūtīšanas.
"""
import io
import re

import pandas as pd
from shiny import module, reactive, render, ui

import vm_files
from scrapers.base import BALTIC_VALUES, BANKS_COLUMNS, load_banks
from scrapers.models import PRODUCTS, SEGMENTS
from .common import Ctx, call, need_vm, show_backup

FILE = "config/banks.csv"
EMPTY_ROW = {c: "" for c in BANKS_COLUMNS} | {"valsts": "LV"}


@module.ui
def tab_ui():
    hint = ui.tags.ul(
        ui.tags.li(ui.strong("Labot: "), "dubultklikšķis uz šūnas, ieraksti vērtību, Enter. Nepareiza vērtība "
                   "netiek pieņemta — šūna kļūst sarkana, un paziņojumā redzams, kas atļauts."),
        ui.tags.li(ui.strong("Pievienot: "), "„Pievienot rindu” — tabulas beigās tukša rinda, ko aizpildi."),
        ui.tags.li(ui.strong("Dzēst: "), "izvēlies rindas (klikšķis; vairākas — ar Ctrl) un spied „Dzēst izvēlētās rindas”."),
        ui.tags.li(ui.strong("segments: "), " vai ".join(SEGMENTS), "; ", ui.strong("produkts: "), " vai ".join(PRODUCTS),
                   "; ", ui.strong("baltija: "), "jā / nē / tukšs (tukšs — ārpus LV iekļauj lapā „Baltija majsaimn”)."),
        ui.tags.li(ui.output_ui("script_names")),
        class_="small")
    return ui.div(
        ui.card(ui.card_header("Banku saraksts (config/banks.csv VM)"), ui.output_ui("no_vm"), hint,
                ui.div(ui.input_action_button("add_row", "Pievienot rindu", class_="btn-outline-primary btn-sm"),
                       ui.input_action_button("delete_rows", "Dzēst izvēlētās rindas",
                                              class_="btn-outline-danger btn-sm"),
                       class_="d-flex gap-2"),
                ui.output_data_frame("table")),
        ui.card(ui.card_header("Nosūtīt uz VM"), ui.output_ui("pending"),
                ui.input_text("message", "Izmaiņu apraksts (commit)", width="100%",
                              placeholder="piem., pievienota Luminor krājkonta saite"),
                ui.div(ui.input_action_button("send", "Nosūtīt uz VM", class_="btn-primary"),
                       ui.input_action_button("reload", "Atcelt izmaiņas un pārlādēt", class_="btn-outline-secondary"),
                       class_="d-flex gap-2")),
    )


def check_cell(column: str, value: str, scripts: list[str]) -> str:
    """Vienas šūnas pārbaude; atgriež normalizētu vērtību vai izraisa ValueError ar paskaidrojumu."""
    value = value.strip()
    if column == "segments" and value not in SEGMENTS:
        raise ValueError(f"atļauts: {' vai '.join(SEGMENTS)}")
    if column == "produkts" and value not in PRODUCTS:
        raise ValueError(f"atļauts: {' vai '.join(PRODUCTS)}")
    if column == "valsts":
        value = value.upper()
        if not re.fullmatch(r"[A-Z]{2}", value):
            raise ValueError("divi burti, piem., LV, LT, EE")
    if column == "url" and not value.startswith(("http://", "https://")):
        raise ValueError("saitei jāsākas ar https://")
    if column == "skripts" and value not in scripts:
        raise ValueError(f"VM nav skripta „{value}”; ir: {', '.join(scripts)}")
    if column == "baltija" and value not in BALTIC_VALUES:
        raise ValueError("atļauts: jā, nē vai tukšs")
    if column == "regcode" and not value:
        raise ValueError("LV bankām reģ. nr., ārzemju — valsts kods")
    return value


@module.server
def tab_server(input, output, session, ctx: Ctx):
    work = reactive.Value(None)        # tabulā ielādētie dati; šūnu labojumi — table.data_patched()
    loaded = reactive.Value(("", ""))  # (teksts, kontrolsumma) nolasīšanas brīdī
    baseline = reactive.Value("")      # nolasītais saturs pēc as_text — izmaiņu noteikšanai
    scripts = reactive.Value([])       # VM banku skripti (bez _common)

    @reactive.effect
    def _load():
        ctx.refresh()
        input.reload()
        if not ctx.vm:
            return
        result = call(vm_files.read_file, ctx.vm, FILE)
        if result:
            loaded.set(result)
            # Vecajā failā kolonnas "baltija" var nebūt — pievieno tukšu (noklusējums)
            df = pd.read_csv(io.StringIO(result[0]), dtype=str, keep_default_na=False)
            df = df.reindex(columns=BANKS_COLUMNS, fill_value="")
            baseline.set(as_text(df))
            work.set(df)
        scripts.set([s for s in call(vm_files.bank_scripts, ctx.vm) or [] if not s.endswith("_common")])

    def as_text(df: pd.DataFrame) -> str:
        return df.reindex(columns=BANKS_COLUMNS).to_csv(index=False, lineterminator="\n")

    def current() -> pd.DataFrame | None:
        """Tabulas pašreizējais saturs ar šūnu labojumiem."""
        return None if work() is None else table.data_patched().reset_index(drop=True)

    def check(df: pd.DataFrame) -> str:
        """Faila formāts (kā skrāpētājam) un vai skripts paredzēts rindas produktam."""
        error = vm_files.validate_text(load_banks, as_text(df))
        if not error and ctx.vm:
            error = call(vm_files.product_problems, ctx.vm, df) or ""
        return error

    @render.ui
    def no_vm():
        return need_vm(ctx)

    @render.ui
    def script_names():
        return ui.TagList(ui.strong("skripts: "), ", ".join(scripts()) or "—")

    @render.data_frame
    def table():
        df = work()
        return None if df is None else render.DataGrid(df, editable=True, selection_mode="rows", width="100%")

    @table.set_patch_fn
    def _patch(*, patch: render.CellPatch) -> str:
        column = BANKS_COLUMNS[patch["column_index"]]
        with reactive.isolate():
            names = scripts()
        try:
            return check_cell(column, str(patch["value"]), names)
        except ValueError as e:  # šūna paliek sarkana; paskaidrojums — paziņojumā
            ui.notification_show(f"{patch['row_index'] + 1}. rinda, kolonna „{column}”: vērtība netika "
                                 f"pieņemta — {e}. Labo vēlreiz vai spied Esc.", type="error", duration=10)
            raise

    @reactive.effect
    @reactive.event(input.add_row)
    def _add_row():
        df = current()
        if df is not None:
            work.set(pd.concat([df, pd.DataFrame([EMPTY_ROW])], ignore_index=True))

    @reactive.effect
    @reactive.event(input.delete_rows)
    def _delete_rows():
        df = current()
        selected = table.cell_selection()
        rows = sorted(selected["rows"]) if selected and selected["rows"] else []
        if df is None or not rows:
            ui.notification_show("Vispirms izvēlies rindas tabulā (klikšķis uz rindas)", type="warning")
            return
        names = ", ".join(df.iloc[i]["skripts"] or "(tukša)" for i in rows)
        work.set(df.drop(index=rows).reset_index(drop=True))
        ui.notification_show(f"Dzēstas rindas: {names}. Lai izmaiņa nonāktu VM, nospied „Nosūtīt uz VM”.",
                             type="message")

    @render.ui
    def pending():
        df = current()
        if df is None:
            return None
        if as_text(df) == baseline():
            return ui.p("Nenosūtītu izmaiņu nav.", class_="status-muted")
        return ui.p("Ir nenosūtītas izmaiņas — tās vēl nav VM.", class_="status-error")

    @reactive.effect
    @reactive.event(input.send)
    def _send():
        df = current()
        if df is None:
            return
        text, message = as_text(df), input.message().strip()
        if text == baseline():
            ui.notification_show("Nav izmaiņu, ko nosūtīt — VM jau ir šis saraksts.", type="warning")
            return
        error = check(df)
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
