"""Sadaļas „Veikt izmaiņas” cilnes „Banku produkti” rindas logs „Rinda un rezultātu tabulas”: saraksta rindas labošana un dzēšana (14.).

Logu atver tabulas rindas pogas „Apskatīt/labot produktu” / „Pievienot rindu”; „Dzēst” atver apstiprinājumu.
Rinda nosaka, KURU lapu skrāpē un kurās rezultātu tabulās likmes nonāk; skripta kods šeit netiek mainīts.
Saglabāšana: lauku pārbaude → viss saraksts kā skrāpētājam → nosūtīšana uz VM DB ar commit.
"""
import time
import unicodedata
from dataclasses import dataclass
from typing import Callable

import pandas as pd
from shiny import reactive, render, ui
from shiny.types import SilentException

import bank_rows
import manual_rates
import vm_data
import vm_files
from runner.export import split_sheets
from runner.manual import MANUAL_FILE, manual_csv
from runner.sheets import INFO_TITLE
from scrapers.base import BANKS_COLUMNS, load_banks
from scrapers.models import PRODUCTS, SEGMENTS
import vm_locks
from .common import Ctx, EditLock, call, show_backup, status_class

INPUTS = {c: f"row_{c}" for c in BANKS_COLUMNS}


def _ascii(text: str) -> str:
    """„krājkonts” → „krajkonts” (skriptu nosaukumi ir bez garumzīmēm)."""
    return unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()


@dataclass
class RowApi:
    open: Callable[[int | None, str], None]   # atver rindas logu (rindas nr. vai None — jauna rinda skriptam)
    ask_delete: Callable[[int], None]         # dzēšanas apstiprinājums
    move: Callable[[int, str, int], None]     # rindas vieta rezultātu tabulā (rinda, lapa, -1 / +1)


def row_modal():
    return ui.modal(
        ui.p("Produkts nosaka, kuru bankas lapu skrāpē un kurās rezultātu tabulās likmes nonāk. Skripta kods šeit netiek "
             "mainīts. „Aizvērt” atmet nesaglabātās izmaiņas.", class_="info-note"),
        ui.output_ui("row_panel"),
        title="Produkts un rezultātu tabulas", size="l", easy_close=False,
        footer=ui.input_action_button("row_close", "Aizvērt", class_="btn-outline-secondary"))


def row_server(input, ctx: Ctx, overview: Callable, manual_open: Callable[[int], bool]) -> RowApi:
    """manual_open — atver rindas likmju manuālo ievadi (manuali.py)."""
    reset = reactive.Value(0)      # „Atcelt izmaiņas” / loga atvēršana — formu zīmē no jauna
    running = reactive.Value(False)
    started = [0.0]                      # palaišanas laiks (time.monotonic)
    current_row = reactive.Value(None)   # rindas nr. sarakstā (None — jauna rinda skriptam)
    form_script = reactive.Value("")     # skripts, kuram jauna rinda
    form_open = reactive.Value(False)    # logs atvērts (aizvērtam logam formas vērtības netiek ņemtas vērā)

    @reactive.calc
    def form_base() -> dict | None:
        """Formas sākuma vērtības: izvēlētā rinda vai (skriptam bez rindas) tukša rinda ar šo skriptu."""
        data, idx, script = overview(), current_row(), form_script()
        if data is None or (idx is None and not script):
            return None
        table = data["table"]
        if idx is not None and idx in table.index:
            row = table.loc[idx]
            values = {c: row[c] for c in BANKS_COLUMNS}
            values["lapas"] = bank_rows.join_sheets(split_sheets(values["lapas"]), data["sheets"], values["lapas"])
            values["valsts"] = bank_rows.country_from_regcode(values["regcode"])  # formā valsts lauka nav
            return {"index": idx, "values": values, "row": row}
        # Izvēlnēm sākuma vērtība nevar būt tukša (pārlūks izvēlas pirmo) — citādi forma uzreiz būtu „mainīta”
        product = next((p for p in PRODUCTS if script.endswith(_ascii(p))), PRODUCTS[0])
        return {"index": None, "row": None,
                "values": {c: "" for c in BANKS_COLUMNS} | {"skripts": script,
                                                          "segments": SEGMENTS[0], "produkts": product}}

    def form_values() -> dict:
        values = {c: str(input[name]() or "") for c, name in INPUTS.items() if c not in ("lapas", "valsts")}
        values["valsts"] = bank_rows.country_from_regcode(values["regcode"])
        data, fb = overview(), form_base()
        values["lapas"] = bank_rows.join_sheets(list(input[INPUTS["lapas"]]() or ()), data["sheets"] if data else [],
                                                fb["values"]["lapas"] if fb else "")  # vietas lapās paliek
        return values

    def changed() -> bool:
        """Vai atvērtajā logā ir nesaglabātas izmaiņas."""
        fb = form_base()
        if not form_open() or fb is None:
            return False
        try:
            values = form_values()
        except SilentException:  # forma vēl nav parādīta
            return False
        return any(values[c].strip() != fb["values"][c] for c in BANKS_COLUMNS)

    edit_lock = EditLock(ctx, vm_locks.BANKS_OBJECT)

    @reactive.effect
    def _lock_when_changed():  # kamēr formā ir nesaglabātas izmaiņas, otrs lietotājs sarakstu labot nevar
        edit_lock.update(changed())

    def open_row(idx: int | None, script: str) -> None:
        current_row.set(idx)
        form_script.set(script)
        form_open.set(True)
        with reactive.isolate():
            reset.set(reset() + 1)  # forma vienmēr no jauna (arī tai pašai rindai)
        ui.modal_show(row_modal())

    def close() -> None:
        form_open.set(False)
        ui.modal_remove()

    @reactive.effect
    @reactive.event(input.row_close)
    def _close():
        close()

    def bank_scripts() -> list[str]:
        data = overview()
        return [s for s in data["scripts"] if not s.endswith("_common")] if data else []

    def sheet_options(value: str) -> dict[str, str]:
        """Visas Excel lapas ar veidu; pašreizējās vērtības lapas redzamas arī tad, ja sarakstā to vairs nav."""
        data = overview()
        options = bank_rows.sheet_choices(data["sheets"] if data else [])
        return options | {t: f"{t} (nav lapu sarakstā)" for t in split_sheets(value) if t not in options}

    def variant_hint(row) -> str:
        """Tukšā nosaukuma laukā redzams, kāds nosaukums tiks rādīts (PAVEIDS no pēdējām likmēm)."""
        data = overview()
        variant = bank_rows.last_variant(data["latest"], row) if data is not None and row is not None else ""
        return f"tukšs — {variant}" if variant else "tukšs — skripta PAVEIDS"

    @render.ui
    def row_panel():
        reset()
        fb = form_base()
        if fb is None:
            return ui.p("Izvēlies produktu tabulā.", class_="status-muted")
        v, row = fb["values"], fb["row"]

        def choices(options, value):  # pašreizējā vērtība vienmēr redzama, arī ja tā nav derīga
            options = dict(options) if isinstance(options, dict) else {o: o for o in options}
            return options if value in options or not value else {value: value, **options}

        head = (ui.p("Skriptam ", ui.code(f"{v['skripts']}.py"), " vēl nav produkta. Aizpildi laukus un spied "
                     "„Saglabāt produktu VM”.", class_="status-muted") if row is None else ui.div(
            ui.h6(f"{row['banka'] or row['regcode']} — {row['produkts']}, {row['segments']}"),
            ui.p("Statuss: ", ui.span(row["statuss"], class_=status_class(row["statuss"])),
                 f" · {row['laiks']}" if row["laiks"] else "", f" · likmes: {row['likmju_skaits']}",
                 " · ", ui.a("bankas lapa", href=row["url"], target="_blank")),
            ui.div(row["kļūda"], class_="error-box") if row["kļūda"] else None))
        return ui.div(
            head,
            ui.layout_columns(
                ui.tooltip(ui.input_text(INPUTS["regcode"], "regcode", value=v["regcode"],
                                         placeholder="reģ. nr. vai valsts kods"),
                           "LV bankām — reģistrācijas numurs, ārzemju — valsts kods, piem., LT; no tā nosaka valsti"),
                ui.input_select(INPUTS["segments"], "Segments", choices(SEGMENTS, v["segments"]), selected=v["segments"]),
                ui.input_select(INPUTS["produkts"], "Produkta veids", choices(PRODUCTS, v["produkts"]), selected=v["produkts"]),
                ui.input_select(INPUTS["skripts"], "Skripts", choices(bank_scripts(), v["skripts"]),
                                selected=v["skripts"]),
                col_widths={"sm": [6, 6, 6, 6], "lg": [2, 3, 3, 4]}, class_="form-grid"),
            ui.layout_columns(
                ui.input_text(INPUTS["url"], "Saite uz likmju lapu", value=v["url"]),
                ui.tooltip(ui.input_text(INPUTS["nosaukums"], "Nosaukums rezultātu tabulā", value=v["nosaukums"],
                                         placeholder=variant_hint(row)),
                           "Krājkontiem — kolonna „Nosaukums”; tukšs — skripta PAVEIDS"),
                col_widths={"sm": [12, 12], "lg": [8, 4]}, class_="form-grid"),
            ui.input_selectize(INPUTS["lapas"], "Rezultātu tabulas (var izvēlēties vairākas; „Info” — automātiski)",
                               choices=sheet_options(v["lapas"]), selected=split_sheets(v["lapas"]),
                               multiple=True, width="100%",
                               options={"placeholder": "nevienā lapā — tikai vēsturē", "plugins": ["remove_button"]}),
            ui.output_ui("row_preview"),
            ui.input_text("row_note", "Komentārs commit aprakstam (neobligāts)", width="100%"),
            ui.div(ui.input_action_button("row_save", "Saglabāt produktu VM", class_="btn-primary busy-btn",
                                          **{"data-busy": "Saglabā VM…"}),
                   ui.input_action_button("row_reset", "Atcelt izmaiņas", class_="btn-outline-secondary"),
                   ui.div(ui.input_action_button("row_run", "Skrāpēt skriptu VM", class_="btn-outline-secondary"),
                          ui.input_action_button("row_manual", "Ievadīt likmes manuāli", class_="btn-outline-warning",
                                                 title="Ja bankas lapā traucē robotu pārbaude: VM šī produkta skriptu "
                                                       "nepalaidīs, un likmes ievadīsi tu (statuss „Traucē robots”)"),
                          ui.input_action_button("row_delete", "Dzēst produktu", class_="btn-outline-danger"),
                          class_="d-flex gap-2 flex-wrap ms-auto") if row is not None else None,
                   class_="d-flex gap-2 flex-wrap"))

    @render.ui
    def row_preview():
        try:
            values = form_values()
        except SilentException:
            return None
        data = overview()
        sheets = data["sheets"] if data else []
        titles = bank_rows.row_sheets(values, sheets)
        items = [ui.tags.li(t) for t in titles] + ([ui.tags.li(f"{INFO_TITLE} (apraksts un saite, automātiski)")]
                                                   if titles else [])
        parts = [ui.strong("Šis produkts būs rezultātu tabulās (Excel faila lapās):"), ui.tags.ul(*items)] if titles else [
            ui.div("Šis produkts Excel failā netiks iekļauts (likmes paliks vēsturē).", class_="status-error")]
        try:
            bank_rows.check_sheets(values["lapas"], values["produkts"], sheets)
        except ValueError as e:
            parts.append(ui.div(f"Nevar saglabāt: {e}.", class_="status-error"))
        warning = bank_rows.segment_warning(values["segments"], titles)
        if warning:
            parts.append(ui.div("⚠ ", warning, class_="warn-box"))
        if changed():
            parts.append(ui.p("Ir nesaglabātas izmaiņas — tās vēl nav VM.", class_="status-error"))
        other = vm_locks.other_holder(data["locks"], vm_locks.BANKS_OBJECT, ctx.user()) if data else ""
        busy = edit_lock.problem() or (f"{other}. Saglabāt nevarēs, kamēr labošana nav pabeigta" if other else "")
        if busy:
            parts.append(ui.div(busy, class_="error-box"))
        return ui.div(*parts, class_="preview-box my-2")

    def send(new_table: pd.DataFrame, message: str, done: str = "Produkts saglabāts VM",
             old_key: tuple | None = None, new_key: tuple | None = None) -> bool:
        """Pārbauda visu sarakstu un nosūta uz VM (kontrolsumma — no tabulas nolasīšanas brīža).

        old_key/new_key — rindas atslēga pirms un pēc izmaiņas: manuāli ievadītās likmes seko rindai
        (new_key None — rinda dzēsta).
        """
        data = overview()
        text = new_table[BANKS_COLUMNS].to_csv(index=False, lineterminator="\n")
        files = {vm_files.BANKS_FILE: (text, data["checksum"])}
        manual = data["manual"]
        if old_key in manual and old_key != new_key:
            manual = manual_rates.replace(manual, old_key, new_key)
            files[MANUAL_FILE] = (manual_csv(manual), data["manual_checksum"])
        error = vm_files.validate_text(load_banks, text)
        if not error:
            error = call(vm_files.product_problems, ctx.vm, new_table.reset_index(drop=True), None, set(manual))
            if error is None:  # VM kļūda jau parādīta
                return False
        if error:
            ui.notification_show(f"Nevar saglabāt: {error}", type="error", duration=12)
            return False
        result = call(vm_files.save_files, ctx.vm, files, ctx.user(), message)
        if not result:
            return False
        ui.notification_show(done + (f" (commit {result.commit})" if result.commit else ""),
                             type="message")
        show_backup(result.backup)
        return True

    def save(as_new: bool) -> None:
        fb, data = form_base(), overview()
        if fb is None or data is None:
            return
        scripts = bank_scripts()
        old_key = manual_rates.row_key(fb["values"]) if fb["row"] is not None else None
        if old_key in data["manual"]:  # manuālai rindai skripta VM vēl var nebūt
            scripts = scripts + [fb["values"]["skripts"]]
        try:
            values = bank_rows.clean_values(form_values(), scripts, data["sheets"])
        except ValueError as e:
            ui.notification_show(f"Nepareizs lauks — {e}", type="error", duration=10)
            return
        table = data["table"][BANKS_COLUMNS]
        bank = fb["row"]["banka"] if fb["row"] is not None and fb["row"]["banka"] else values["regcode"]
        if as_new:
            values["lapas"] = ";".join(split_sheets(values["lapas"]))  # jauna rinda — lapu beigās
            if (table == pd.Series(values)).all(axis=1).any():
                ui.notification_show("Tāds produkts jau ir — nomaini, piem., saiti vai segmentu", type="warning")
                return
            new_table = pd.concat([table, pd.DataFrame([values])], ignore_index=True)
            message = bank_rows.change_message(bank, None, values, input.row_note())
        else:
            if values == fb["values"]:
                ui.notification_show("Nav izmaiņu, ko saglabāt", type="warning")
                return
            new_table = table.copy()
            new_table.loc[fb["index"]] = [values[c] for c in BANKS_COLUMNS]
            message = bank_rows.change_message(bank, fb["values"], values, input.row_note())
        # Jauna rinda ir parasta (ar skriptu); labojot manuālo rindu, tās likmes paliek pie rindas
        if send(new_table, message, old_key=None if as_new else old_key, new_key=manual_rates.row_key(values)):
            close()
            ctx.bump()

    @reactive.effect
    @reactive.event(input.row_save)
    def _save():
        fb = form_base()
        save(as_new=fb is not None and fb["row"] is None)  # skriptam bez rindas — jauna rinda

    @reactive.effect
    @reactive.event(input.row_reset)
    def _reset():
        if changed():
            reset.set(reset() + 1)
            return
        # Nav ko atcelt: paziņojums aizstāj formas logu (Shiny rāda vienu logu), „Aizvērt” aizver abus
        form_open.set(False)
        ui.modal_show(ui.modal(ui.p("Formā nav izmaiņu, ko atcelt."), title="Nav izmaiņu", easy_close=True,
                               footer=ui.modal_button("Aizvērt")))

    def ask_delete(idx: int) -> None:
        data = overview()
        if data is None or idx not in data["table"].index:
            return
        current_row.set(idx)
        form_open.set(False)  # dzēšana atmet nesaglabātās izmaiņas logā
        row = data["table"].loc[idx]
        ui.modal_show(ui.modal(
            ui.p(f"Dzēst produktu {row['banka'] or row['regcode']} ({row['produkts']}, {row['segments']})?"),
            ui.p(f"Saite: {row['url']}. Skripts {row['skripts']}.py paliek VM. Tiks izveidots commit; "
                 "produkts paliks Git vēsturē.", class_="status-muted"),
            # Savs lauks: rindas logs (ar „Komentārs”) dzēšot no tabulas nav atvērts
            ui.input_text("row_delete_note", "Iemesls (commit aprakstam, neobligāts)", width="100%"),
            title="Dzēst produktu",
            footer=ui.div(ui.modal_button("Atcelt"),
                          # Smilšu pulkstenis pa visu ekrānu: logs aizveras uzreiz, bet dzēšana VM vēl notiek
                          ui.input_action_button("row_confirm_delete", "Dzēst", class_="btn-danger",
                                                 **{"data-overlay": "Dzēš produktu no VM…"}))))

    @reactive.effect
    @reactive.event(input.row_delete)
    def _ask_delete():  # poga rindas logā
        fb = form_base()
        if fb is not None and fb["index"] is not None:
            ask_delete(fb["index"])

    @reactive.effect
    @reactive.event(input.row_confirm_delete)
    def _delete():
        ui.modal_remove()
        fb, data = form_base(), overview()
        if fb is None or fb["row"] is None or data is None:
            return
        row = fb["row"]
        table = data["table"][BANKS_COLUMNS]
        message = bank_rows.change_message(row["banka"] or row["regcode"], fb["values"], None,
                                           input.row_delete_note() or "")
        if send(table.drop(index=fb["index"]), message, "Produkts dzēsts no VM",
                old_key=manual_rates.row_key(fb["values"])):
            current_row.set(None)
            form_script.set("")
            ctx.bump()

    def move(idx: int, title: str, step: int) -> None:
        """▲/▼ tabulā: rindas vieta šajā rezultātu tabulā (tāda pati secība būs Excel failā)."""
        data = overview()
        if data is None or idx not in data["table"].index:
            return
        try:
            # Pilnā tabula (ar bankas nosaukumu — secībai), uz VM sūta tikai saraksta kolonnas
            new_table = bank_rows.move_in_sheet(data["table"], data["sheets"], title, idx, step)[BANKS_COLUMNS]
        except ValueError as e:
            ui.notification_show(str(e).capitalize(), type="warning")
            return
        row = data["table"].loc[idx]
        message = (f"banks.csv: rezultātu tabula „{title}” — {row['banka'] or row['regcode']} ({row['produkts']}, "
                   f"{row['segments']}) pārvietots uz {'augšu' if step < 0 else 'leju'}")
        if send(new_table, message, "Secība saglabāta VM"):
            ctx.bump()

    @reactive.effect
    @reactive.event(input.row_manual)
    def _manual():
        fb = form_base()
        if fb is None or fb["index"] is None:
            return
        if changed():
            ui.notification_show("Vispirms saglabā vai atcel produkta izmaiņas", type="warning")
            return
        if manual_open(fb["index"]):
            close()

    @reactive.effect
    @reactive.event(input.row_run)
    def _run():
        fb = form_base()
        if fb is None or fb["row"] is None:
            return
        if call(vm_data.is_running, ctx.vm):
            ui.notification_show("Skrāpēšana VM jau notiek — pagaidi, līdz tā beidzas", type="warning")
        elif call(vm_data.start_run, ctx.vm, fb["row"]["regcode"], fb["row"]["skripts"]):
            started[0] = time.monotonic()
            running.set(True)
            ui.notification_show("Skrāpēšana VM palaista; statuss atjaunosies, kad tā beigsies", type="message")

    @reactive.effect
    def _poll():
        if not running():
            return
        reactive.invalidate_later(5)
        if time.monotonic() - started[0] < 4:  # process VM var vēl nebūt sācies
            return
        with reactive.isolate():
            if call(vm_data.is_running, ctx.vm) is False:
                running.set(False)
                ctx.bump()
                ui.notification_show("Skrāpēšana VM pabeigta — statuss atjaunots", type="message")

    return RowApi(open_row, ask_delete, move)
