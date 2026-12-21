"""Sadaļas „Veikt izmaiņas” cilnes „Banku produkti” daļa „Likmes manuāli”: bankām, kuru lapā traucē robotu pārbaude.

Esošai rindai to atver rindas poga „Ievadīt likmes” vai poga rindas logā (pie manuālas ievades parasti
nonāk pēc skripta testiem, tāpēc atsevišķas pogas „+ Pievienot likmes manuāli” virs tabulām nav). Likmes ievada lietotājs vai MI (no ekrānšāviņa); lietotājs tās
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
from runner.export import split_sheets, term_label
from runner.manual import MANUAL_FILE, manual_csv
from scrapers.base import BANKS_COLUMNS, load_banks
from scrapers.models import PRODUCT_DEPOSIT
from .common import Ctx, call, show_backup
from .skripti_labot import BANKS


@dataclass
class ManualApi:
    state: reactive.Value                   # None vai {row, new_row, label, terms, values}
    open_row: Callable[[int], bool]         # esoša saraksta rinda (indekss tabulā)
    from_form: Callable[[], bool]           # logs „Pievienot skriptu” → „Ievadīt likmes manuāli” (jauna banka)
    fill: Callable[[str, dict, float | None], str]  # MI aizpilda laukus; atgriež pārbaudes kļūdu vai ""
    from_script: Callable[[dict, str | None], bool]  # no skripta labošanas (rinda no labošanas stāvokļa)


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
                           "old_lapas": str(row["lapas"]),
                           "label": f"{row['banka'] or row['regcode']} ({row['produkts']}, {row['segments']})",
                           "values": values})

    def from_form() -> bool:
        """Logs „Pievienot skriptu” → jaunas bankas rinda ar manuālām likmēm (uz VM vēl nenosūta).
        Kļūda — paziņojums un False."""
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
                   "lapas": bank_rows.check_sheets(";".join(input.new_sheets() or ()), product, data["sheets"]),
                   "nosaukums": ""}
            key = manual_rates.row_key(row)
            if any(manual_rates.row_key(r) == key for _, r in data["table"].iterrows()):
                raise ValueError("tāds produkts jau ir — tabulas rindā spied „Ievadīt likmes”")
        except ValueError as e:
            ui.notification_show(f"Nevar turpināt: {e}", type="error", duration=12)
            return False
        st = {"row": row, "new_row": True, "terms": manual_rates.terms_for(row, data["sheets"]),
              "label": f"{input.new_bank().strip()} ({product}, {row['segments']})",
              "values": (input.new_paveids().strip(), {}, None),
              "form": script_edit.form_values(input.new_bank(), row, input.new_paveids())}
        if not open_state(st):
            return False
        ui.modal_remove()
        return True

    def from_script(ed: dict, choice: str | None) -> bool:
        """Skripta labošanas logā „Ievadīt likmes manuāli”: tās pašas rindas likmes (labošana jau beigta).
        Esošai rindai — kā rindas poga „Ievadīt likmes”; jaunai (vēl nav banku sarakstā) — jauna rinda."""
        data = overview()
        rows = script_edit.test_rows(ed["banks_df"], ed["name"])
        if data is None or rows.empty:
            ui.notification_show("Šim skriptam nav produkta, kuram ievadīt likmes", type="warning")
            return False
        picked = rows.loc[int(choice)] if choice and int(choice) in rows.index else rows.iloc[0]
        key = manual_rates.row_key(picked)
        for idx, r in data["table"].iterrows():
            if manual_rates.row_key(r) == key:
                return open_row(idx)
        row = {c: "" if pd.isna(picked.get(c)) else str(picked.get(c, "")) for c in BANKS_COLUMNS}
        return open_state({"row": row, "new_row": True, "terms": manual_rates.terms_for(row, data["sheets"]),
                           "label": f"{ed['name']} ({row['produkts']}, {row['segments']})",
                           "values": (row["nosaukums"] or ed.get("paveids", ""), {}, None), "form": ed.get("form")})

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

    def typed_values(st: dict) -> tuple[str, dict, float | None]:
        """Pašlaik ievadītās vērtības (nederīgās šūnas izlaiž), lai tās nepazustu, pārzīmējot tabulu."""
        def number(input_id: str):
            try:
                return manual_rates.parse_number(input[input_id]())
            except (ValueError, SilentException):
                return None
        try:
            variant = input.man_variant()
        except SilentException:
            variant = st["values"][0]
        if st["row"]["produkts"] != PRODUCT_DEPOSIT:
            return variant, {t: v for t, v in {None: number("man_rate")}.items() if v is not None}, None
        rates = {t: number(_term_input(t)) for t in st["terms"]}
        return variant, {t: v for t, v in rates.items() if v is not None}, number("man_min")

    @reactive.effect
    @reactive.event(input.man_sheets)
    def _sheets_changed():
        """Mainot rezultātu tabulas, mainās arī termiņu kolonnas (ievadītās likmes paliek)."""
        with reactive.isolate():
            st, data = state(), overview()
        if st is None or data is None:
            return
        chosen = list(input.man_sheets() or ())
        if set(chosen) == set(split_sheets(st["row"]["lapas"])):
            return
        old = st.get("old_lapas", st["row"]["lapas"])
        row = {**st["row"], "lapas": bank_rows.join_sheets(chosen, data["sheets"], old)}
        variant, rates, amount = typed_values(st)
        terms = (sorted(set(manual_rates.terms_for(row, data["sheets"])) | {t for t in rates if t})
                 if row["produkts"] == PRODUCT_DEPOSIT else [])
        state.set({**st, "row": row, "terms": terms, "values": (variant, rates, amount)})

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
        with reactive.isolate():  # pārzīmējot sarakstu, ievadītās likmes nedrīkst pazust
            data = overview()
        chosen = split_sheets(row["lapas"])
        options = bank_rows.sheet_choices(data["sheets"] if data else [], row["produkts"])
        options |= {t: f"{t} (nav lapu sarakstā)" for t in chosen if t not in options}
        place = ui.input_selectize(
            "man_sheets", "Rezultātu tabulas, kurās būs likmes (var izvēlēties vairākas; „Info” — automātiski)",
            choices=options, selected=chosen, multiple=True, width="100%",
            options={"placeholder": "nevienā tabulā — likmes tikai vēsturē", "plugins": ["remove_button"]})
        return ui.card(
            ui.card_header(f"Likmes manuāli — {st['label']}"),
            ui.p("Šīs bankas lapā traucē robotu pārbaude, tāpēc likmes ievada cilvēks. Atver bankas lapu ",
                 ui.a(row["url"], href=row["url"], target="_blank"),
                 " un ieraksti EUR likmes tabulā (procentos, piem., 2,75) vai iekopē tās kā Excel (Ctrl+V): "
                 "vairākas šūnas pēc kārtas, divas kolonnas „termiņš | likme” vai rindu ar termiņu virsrakstiem. "
                 "Vari arī iedot MI asistentam (pa labi) likmju tabulas ekrānšāviņu (poga „+” vai Ctrl+V čata "
                 "laukā) — tas aizpildīs tabulu. Ja gribi pamēģināt, vai lapu tomēr var skrāpēt, spied "
                 "„Izveidot skriptu ar MI”.", class_="info-note"),
            ui.p(f"Jauna banka: uz VM tiks nosūtīts arī banku produkts (skripts {row['skripts']}.py — to var "
                 "uzrakstīt vēlāk, kad lapa vairs netraucēs).", class_="status-muted") if st["new_row"] else None,
            place,
            ui.input_text("man_variant", "Paveids — produkta nosaukums rezultātu tabulā", value=variant, width="100%"),
            fields,
            ui.output_ui("man_preview"),
            ui.input_text("man_note", "Komentārs commit aprakstam (neobligāts)", width="100%"),
            ui.p("Pēc nosūtīšanas produkta statuss būs „Traucē robots” (dzeltens). Tas kļūs „izdevās”, kad produkta "
                 "skripts būs notestēts lietotnē, nosūtīts uz VM un skrāpēšana VM izdosies.",
                 class_="status-muted small mb-2"),
            ui.div(ui.input_action_button("man_send", "Apstiprināt un nosūtīt uz VM", class_="btn-primary busy-btn",
                                          **{"data-busy": "Nosūta uz VM…"}),
                   ui.input_action_button("man_cancel", "Atcelt", class_="btn-outline-secondary",
                                          **{"data-overlay": "Atceļ…"}),
                   # Varbūt lapa tomēr atveras skriptam (piem., ar Chromium) — MI mēģina uzrakstīt skriptu
                   ui.input_action_button("man_script_ai", "Izveidot skriptu ar MI", class_="btn-outline-primary",
                                          **{"data-overlay": "Atver skriptu MI asistentam…"},
                                          title="MI mēģina uzrakstīt un notestēt skrāpēšanas skriptu šim produktam; "
                                                "šeit ievadītās likmes netiks saglabātas. Ja skripts neizdosies, "
                                                "skripta logā spied „Ievadīt likmes manuāli”."),
                   # jaunai rindai — atpakaļ uz logu „Pievienot skriptu” ar ievadītajiem datiem (piem., cits segments)
                   ui.input_action_button("man_back", "Atpakaļ uz formu", class_="btn-outline-secondary ms-auto",
                                          title="Labot bankas, segmenta, saites u.c. datus; ievadītās likmes netiks saglabātas")
                   if st.get("form") else None,
                   class_="d-flex gap-2"))

    @render.ui
    def man_preview():
        st = state()
        if st is None:
            return None
        warning = bank_rows.segment_warning(st["row"]["segments"], split_sheets(st["row"]["lapas"]))
        warn = ui.div("⚠ ", warning, class_="warn-box my-2") if warning else None
        return ui.div(warn, rates_preview(st))

    def rates_preview(st: dict):
        try:
            values = read_form(st)
            if not values[1]:  # vēl nekas nav ievadīts — padoms, nevis kļūda
                return ui.p("Ieraksti likmes tabulā (var iekopēt no Excel ar Ctrl+V) vai iedod MI asistentam likmju "
                            "tabulas ekrānšāviņu — apskate parādīsies šeit.", class_="status-muted preview-box my-2")
            found = manual_rates.build_rates(st["row"], *values)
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
            raise ValueError("tāds produkts banku sarakstā jau ir")
        text = script_edit.banks_text(pd.concat([df, pd.DataFrame([row])], ignore_index=True))
        error = vm_files.validate_text(load_banks, text)
        if error:
            raise ValueError(error)
        return text, found[1]

    def moved_banks(row: dict) -> tuple[str, str] | None:
        """Banku saraksts, kurā esošajai rindai nomainītas rezultātu tabulas (kolonna lapas)."""
        found = call(vm_files.read_banks_file, ctx.vm)
        if found is None:
            return None
        df = script_edit.read_banks(found[0])
        key = manual_rates.row_key(row)
        hits = [i for i, r in df.iterrows() if manual_rates.row_key(r) == key]
        if not hits:
            raise ValueError("šī produkta banku sarakstā vairs nav — pārlādē tabulu")
        df.loc[hits[0], "lapas"] = row["lapas"]
        text = script_edit.banks_text(df)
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
        old_sheets = split_sheets(st.get("old_lapas", ""))
        moved = not st["new_row"] and set(split_sheets(row["lapas"])) != set(old_sheets)
        manual = call(vm_files.read_manual, ctx.vm)
        if manual is None:
            return
        try:
            data = overview()
            bank_rows.check_sheets(row["lapas"], row["produkts"], data["sheets"] if data else [])
            found = manual_rates.build_rates(row, *read_form(st))
            files = {MANUAL_FILE: (manual_csv(manual_rates.replace(
                manual[0], manual_rates.row_key(row),
                lines=manual_rates.to_lines(row, found, ctx.user(), datetime.now()))), manual[1])}
            if st["new_row"]:
                banks = new_banks(row)
                if banks is None:
                    return
                files[BANKS] = banks
            elif moved:
                banks = moved_banks(row)
                if banks is None:
                    return
                files[BANKS] = banks
        except ValueError as e:
            ui.notification_show(f"Nevar nosūtīt: {e}", type="error", duration=12)
            return
        note = input.man_note().strip()
        message = (f"{st['label']}: manuāli ievadītas likmes ({len(found)}) — traucē robots"
                   + ("; pievienots banku produkts" if st["new_row"] else "")
                   + (f"; rezultātu tabulas: {' + '.join(old_sheets) or '—'} → "
                      f"{' + '.join(split_sheets(row['lapas'])) or '—'}" if moved else "")
                   + (f"; {note}" if note else ""))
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
                ui.notification_show(f"{label}: likmes saglabātas VM — tabulā statuss „Traucē robots”",
                                     type="message", duration=8)

    return ManualApi(state, open_row, from_form, fill, from_script)
