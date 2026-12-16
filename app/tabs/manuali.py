"""Cilnes „Veikt izmaiņas skriptos” daļa „Likmes manuāli”: bankām, kuru lapā traucē robotu pārbaude.

Poga „+ Pievienot likmes manuāli” atver logu ar tiem pašiem laukiem kā „Jauna banka ar jaunu skriptu”
(pogas „Ievadīt manuāli”, „Ievadīt ar MI”, „Ar MI testēt vietni”); esošai rindai — rindas poga
„Ievadīt likmes” vai poga rindas logā. Likmes ievada lietotājs vai MI (no ekrānšāviņa); lietotājs tās
apskata un nosūta uz VM ar commit (config/manualas_likmes.csv, jaunai bankai — arī banku saraksta rinda).
Pēc tam VM šai rindai ieraksta likmes vēsturē, un rinda tabulā ir ar statusu „Traucē robots”.
"""
import time
from dataclasses import dataclass
from datetime import datetime
from typing import Callable

import pandas as pd
from shiny import module, reactive, render, ui
from shiny.types import SilentException

import bank_rows
import manual_rates
import script_edit
import vm_data
import vm_files
from runner.export import term_label
from runner.manual import MANUAL_FILE, manual_csv
from scrapers.base import BANKS_COLUMNS, load_banks
from scrapers.models import PRODUCT_DEPOSIT
from .common import Ctx, call, show_backup
from .skripti_labot import BANKS, new_script_modal


@dataclass
class ManualApi:
    state: reactive.Value                   # None vai {row, new_row, label, terms, values}
    open_row: Callable[[int], bool]         # esoša saraksta rinda (indekss tabulā)
    from_form: Callable[[], bool]           # logs „Pievienot likmes manuāli” → jauna banka
    fill: Callable[[str, dict, float | None], str]  # MI aizpilda laukus; atgriež pārbaudes kļūdu vai ""


def _fmt(value) -> str:
    return "" if value is None else f"{value:g}"


def _term_input(term) -> str:
    return f"man_t{term}"


def rates_table(columns: list[tuple]):
    """Likmju ievade kā Excel tabula: virsrakstu rinda un viena šūnu rinda.

    columns — (virsraksts, ievades id, vērtība, termiņš mēnešos vai None). Šūnas ir parasti Shiny teksta
    lauki; ielīmēšanu no Excel (vairākas šūnas) sadala pa šūnām editor.js (data-term — termiņš).
    """
    head = [ui.tags.th(title, class_="mg-extra" if term is None and len(columns) > 1 else None)
            for title, _, _, term in columns]
    cells = [ui.tags.td(ui.tags.input(type="text", id=module.resolve_id(input_id), value=_fmt(value),
                                      class_="mg-cell", autocomplete="off", inputmode="decimal",
                                      **{"data-term": term, "aria-label": title}),
                        class_="mg-extra" if term is None and len(columns) > 1 else None)
             for title, input_id, value, term in columns]
    return ui.div(ui.tags.table(ui.tags.thead(ui.tags.tr(*head)), ui.tags.tbody(ui.tags.tr(*cells)),
                                class_="mg-table" + (" mg-single" if len(columns) == 1 else "")), class_="mg-wrap")


def manual_server(input, ctx: Ctx, overview: Callable, editing: reactive.Value) -> ManualApi:
    state = reactive.Value(None)
    form_sheets = reactive.Value([])  # rezultātu tabulas logā „Pievienot likmes manuāli”
    recording = reactive.Value("")    # rinda, kuras likmes VM pašlaik ieraksta vēsturē
    started = [0.0]

    def open_state(st: dict) -> bool:
        if editing():
            ui.notification_show("Vispirms apstiprini vai atcel skripta labošanu", type="warning")
            return False
        state.set(st)
        return True

    def open_row(idx: int) -> bool:
        data = overview()
        if data is None or idx not in data["table"].index:
            return False
        row = data["table"].loc[idx]
        lines = data["manual"].get(manual_rates.row_key(row), [])
        values = (manual_rates.start_values(lines) if lines
                  else manual_rates.latest_values(data["latest"], row))
        if not values[0]:
            values = (str(row["nosaukums"]), *values[1:])
        terms = sorted(set(manual_rates.terms_for(row, data["sheets"])) | {t for t in values[1] if t})
        return open_state({"row": {c: str(row[c]) for c in BANKS_COLUMNS}, "new_row": False, "terms": terms,
                           "label": f"{row['banka'] or row['regcode']} ({row['produkts']}, {row['segments']})",
                           "values": values})

    @reactive.effect
    @reactive.event(input.new_manual)
    def _ask_new():
        if editing():
            ui.notification_show("Vispirms pabeidz vai atcel pašreizējo labošanu", type="warning")
            return
        data = overview()
        if data is None:
            return
        form_sheets.set(data["sheets"])
        ui.modal_show(new_script_modal(bank_rows.sheet_choices(data["sheets"]), data["sheets_error"], manual=True))

    def from_form() -> bool:
        """Logs → jaunas bankas rinda (uz VM vēl nenosūta). Kļūda — paziņojums un False."""
        data = overview()
        if data is None:
            return False
        product, regcode, url = input.new_product(), input.new_regcode().strip(), input.new_url().strip()
        try:
            if not regcode:
                raise ValueError("ievadi regcode (LV bankām reģ. nr., ārzemju — valsts kods)")
            if not url.startswith(("http://", "https://")):
                raise ValueError("saitei jāsākas ar https://")
            if not input.new_paveids().strip():
                raise ValueError("ievadi paveidu — tas būs produkta nosaukums rezultātu tabulā")
            row = {"regcode": regcode, "url": url, "segments": input.new_segment(),
                   "valsts": bank_rows.country_from_regcode(regcode), "produkts": product,
                   "skripts": script_edit.script_name(input.new_bank(), product),
                   "lapas": bank_rows.check_sheets(";".join(input.new_sheets() or ()), product, form_sheets()),
                   "nosaukums": ""}
            key = manual_rates.row_key(row)
            if any(manual_rates.row_key(r) == key for _, r in data["table"].iterrows()):
                raise ValueError("tāda rinda jau ir — tabulas rindā spied „Ievadīt likmes”")
        except ValueError as e:
            ui.notification_show(f"Nevar turpināt: {e}", type="error", duration=12)
            return False
        st = {"row": row, "new_row": True, "terms": manual_rates.terms_for(row, form_sheets()),
              "label": f"{input.new_bank().strip()} ({product}, {row['segments']})",
              "values": (input.new_paveids().strip(), {}, None)}
        if not open_state(st):
            return False
        ui.modal_remove()
        return True

    @reactive.effect
    @reactive.event(input.man_manual)
    def _manual():
        from_form()

    @reactive.effect
    def _close_when_editing():  # sākot rakstīt skriptu (piem., MI lapa atvērās), manuālā ievade tiek aizvērta
        if editing() and state() is not None:
            with reactive.isolate():
                state.set(None)

    @reactive.effect
    @reactive.event(input.man_cancel)
    def _cancel():
        state.set(None)

    def read_form(st: dict) -> tuple[str, dict, float | None]:
        """Lauku vērtības; kļūda — ValueError ar lauka nosaukumu."""
        def number(input_id: str, label: str):
            try:
                return manual_rates.parse_number(input[input_id]())
            except ValueError as e:
                raise ValueError(f"{label}: {e}") from None
        if st["row"]["produkts"] != PRODUCT_DEPOSIT:
            rates = {None: number("man_rate", "Procentu likme")}
            amount = None
        else:
            rates = {t: number(_term_input(t), term_label(t)) for t in st["terms"]}
            amount = number("man_min", "Minimālā summa")
        return input.man_variant(), {t: v for t, v in rates.items() if v is not None}, amount

    def fill(variant: str, rates: dict, amount: float | None) -> str:
        with reactive.isolate():
            st = state()
        if st is None:
            raise ValueError("manuālā likmju ievade nav atvērta — lietotājam jāspiež „Ievadīt likmes”")
        try:
            variant = variant.strip() or input.man_variant()
        except SilentException:
            variant = variant.strip() or st["values"][0]
        terms = sorted(set(st["terms"]) | {t for t in rates if t}) if st["row"]["produkts"] == PRODUCT_DEPOSIT else []
        state.set({**st, "terms": terms, "values": (variant, rates, amount)})
        try:
            manual_rates.build_rates(st["row"], variant, rates, amount)
        except ValueError as e:
            return str(e)
        return ""

    @render.ui
    def manual_panel():
        st = state()
        if st is None:
            return None
        row = st["row"]
        variant, rates, amount = st["values"]
        if row["produkts"] == PRODUCT_DEPOSIT:
            columns = [(term_label(t), _term_input(t), rates.get(t), t) for t in st["terms"]]
            columns.append(("Min. summa (EUR)", "man_min", amount, None))
        else:
            columns = [("Procentu likme", "man_rate", rates.get(None), None)]
        fields = rates_table(columns)
        return ui.card(
            ui.card_header(f"Likmes manuāli — {st['label']}"),
            ui.p("Šīs bankas lapā traucē robotu pārbaude, tāpēc likmes ievada cilvēks. Atver bankas lapu ",
                 ui.a(row["url"], href=row["url"], target="_blank"),
                 " un ieraksti EUR likmes tabulā (procentos, piem., 2,75) vai iekopē tās kā Excel (Ctrl+V): "
                 "vairākas šūnas pēc kārtas, divas kolonnas „termiņš | likme” vai rindu ar termiņu virsrakstiem. "
                 "Vari arī iedot MI asistentam (pa labi) likmju tabulas ekrānšāviņu (poga „+” vai Ctrl+V čata "
                 "laukā) — tas aizpildīs tabulu.", class_="info-note"),
            ui.p(f"Jauna banka: uz VM tiks nosūtīta arī banku saraksta rinda (skripts {row['skripts']}.py — to var "
                 "uzrakstīt vēlāk, kad lapa vairs netraucēs).", class_="status-muted") if st["new_row"] else None,
            ui.input_text("man_variant", "Paveids — produkta nosaukums rezultātu tabulā", value=variant, width="100%"),
            fields,
            ui.output_ui("man_preview"),
            ui.input_text("man_note", "Komentārs commit aprakstam (neobligāts)", width="100%"),
            ui.div(ui.input_action_button("man_send", "Apstiprināt un nosūtīt uz VM", class_="btn-primary busy-btn",
                                          **{"data-busy": "Nosūta uz VM…"}),
                   ui.input_action_button("man_cancel", "Atcelt", class_="btn-outline-secondary"),
                   class_="d-flex gap-2"))

    @render.ui
    def man_preview():
        st = state()
        if st is None:
            return None
        try:
            found = manual_rates.build_rates(st["row"], *read_form(st))
        except SilentException:
            return None
        except ValueError as e:
            return ui.div(ui.strong("Vēl nevar nosūtīt: "), str(e), class_="status-error preview-box my-2")
        table = manual_rates.preview(found).fillna("").to_html(index=False, classes="table table-sm mb-0", border=0)
        return ui.div(ui.strong(f"Uz VM tiks nosūtītas {len(found)} likmes:"), ui.HTML(table), class_="preview-box my-2")

    def new_banks(row: dict) -> tuple[str, str] | None:
        """Banku saraksts ar jauno rindu (pārbaudīts) un kontrolsumma nolasīšanas brīdī."""
        found = call(vm_files.read_banks_file, ctx.vm)
        if found is None:
            return None
        df = script_edit.read_banks(found[0])
        if any(manual_rates.row_key(r) == manual_rates.row_key(row) for _, r in df.iterrows()):
            raise ValueError("tāda rinda banku sarakstā jau ir")
        text = script_edit.banks_text(pd.concat([df, pd.DataFrame([row])], ignore_index=True))
        error = vm_files.validate_text(load_banks, text)
        if error:
            raise ValueError(error)
        return text, found[1]

    @reactive.effect
    @reactive.event(input.man_send)
    def _send():
        st = state()
        if st is None:
            return
        status = ctx.code_status()
        if status is not None and status.outdated:  # vecais VM kods manuālās likmes neņem vērā
            ui.notification_show("Vispirms atjaunini VM kodu („Mainīt iestatījumus” → „Atjaunināt VM kodu”)",
                                 type="warning", duration=10)
            return
        row = st["row"]
        manual = call(vm_files.read_manual, ctx.vm)
        if manual is None:
            return
        try:
            found = manual_rates.build_rates(row, *read_form(st))
            files = {MANUAL_FILE: (manual_csv(manual_rates.replace(
                manual[0], manual_rates.row_key(row),
                lines=manual_rates.to_lines(row, found, ctx.user(), datetime.now()))), manual[1])}
            if st["new_row"]:
                banks = new_banks(row)
                if banks is None:
                    return
                files[BANKS] = banks
        except ValueError as e:
            ui.notification_show(f"Nevar nosūtīt: {e}", type="error", duration=12)
            return
        note = input.man_note().strip()
        message = (f"{st['label']}: manuāli ievadītas likmes ({len(found)}) — traucē robots"
                   + ("; pievienota banku saraksta rinda" if st["new_row"] else "") + (f"; {note}" if note else ""))
        result = call(vm_files.save_files, ctx.vm, files, ctx.user(), message)
        if not result:
            return
        ui.notification_show("Likmes nosūtītas uz VM" + (f" (commit {result.commit})" if result.commit else ""),
                             type="message")
        show_backup(result.backup)
        state.set(None)
        ctx.bump()
        # VM šai rindai ieraksta likmes vēsturē un statusu „Traucē robots” (skripts netiek palaists)
        if call(vm_data.start_run, ctx.vm, row["regcode"], row["skripts"]):
            started[0] = time.monotonic()
            recording.set(st["label"])

    @reactive.effect
    def _poll():
        label = recording()
        if not label:
            return
        reactive.invalidate_later(5)
        if time.monotonic() - started[0] < 4:  # process VM var vēl nebūt sācies
            return
        with reactive.isolate():
            if call(vm_data.is_running, ctx.vm) is False:
                recording.set("")
                ctx.bump()
                ui.notification_show(f"{label}: likmes ierakstītas VM vēsturē — tabulā statuss „Traucē robots”",
                                     type="message", duration=8)

    return ManualApi(state, open_row, from_form, fill)
