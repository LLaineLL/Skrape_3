"""Sadaļas „Veikt izmaiņas” cilnes „Banku produkti” labošanas daļa: labošana ar roku, tests lietotnes vidē, apstiprināšana (17., 28., 29.).

Labojot redzami divi redaktori blakus: pa kreisi VM versija, pa labi jaunā (rediģējama); jaunam skriptam — viens.
Ceļš uz VM vienmēr ir divos soļos:
1. izmaiņu apskate (un MI testa rezultāts, ja MI to testēja) → „Testēt lietotnē” (sintakses pārbaude un tests
   atsevišķā procesā);
2. pēc veiksmīga testa lietotnē — ziņojums, ka izmaiņas vēl nav VM, un „Apstiprināt un nosūtīt uz VM” (commit un
   rezerves kopija). MI tests 2. soli neatver — to atver tikai lietotāja „Testēt lietotnē” tieši šim tekstam.
"""
import asyncio
import time
from dataclasses import dataclass
from typing import Awaitable, Callable

import pandas as pd
from shiny import reactive, render, ui
from shiny.types import SilentException

import bank_rows
import script_edit
import script_test
import vm_data
import vm_files
import vm_git
from runner.manual import MANUAL_FILE, manual_csv
from scrapers.base import load_banks
from scrapers.models import PRODUCTS, SEGMENTS
from sync.vm import VMError
from vm_files import ConflictError
from .common import Ctx, acquire, call, release, show_backup
from .parskats import RAKE_SVG

BANKS = "config/banks.csv"


@dataclass
class EditApi:
    """Labošanas darbības, ko izmanto MI čats (skripti_mi.py) — tās pašas, ko pogas."""
    open_existing: Callable[..., None]
    open_new: Callable[..., str]
    create_for_ai: Callable[[], str | None]  # logs „Jauns skripts” → ziņa MI čatam
    set_text: Callable[[str], Awaitable[None]]
    text: Callable[[], str]
    test: Callable[[], Awaitable[tuple]]
    stop: Callable[[], None]                 # beidz labošanu bez saglabāšanas (noņem bloķēšanas atzīmes)
    reopen_form: Callable[[dict], None]      # atver logu „Pievienot skriptu” ar iepriekš ievadītajām vērtībām


def edit_buttons():
    # Poga „+ Pievienot skriptu” (id new_script) ir cilnē „Skripti” virs tabulas
    return ui.div(ui.input_action_button("edit", "Labot", class_="btn-outline-primary btn-sm"),
                  ui.output_ui("fix_ai_button", inline=True),  # nav redzama, ja skriptu jau raksta MI („Izveidot ar MI”)
                  ui.input_action_button("delete_script", "Dzēst skriptu", class_="btn-outline-danger btn-sm"),
                  ui.input_action_button("close_script", "Aizvērt skriptu", class_="btn-outline-secondary btn-sm ms-auto"),
                  class_="d-flex gap-2 mb-2")


RUN_HINT = ("Palaid to VM, lai skrāpēšana notiktu tur un tabulā būtu redzams statuss un likmes "
            "(visiem produktiem, kas izmanto šo skriptu; Excel fails netiek veidots).")


def new_script_modal(sheet_choices: dict[str, str], sheets_error: str = "", manual: bool = False,
                     values: dict | None = None):
    """Logs „Pievienot skriptu”; manual — „Pievienot likmes manuāli” (tie paši lauki, citas pogas);
    values — iepriekš ievadītās vērtības (poga „Atpakaļ uz formu”)."""
    v = values or {}
    if manual:
        notes = [ui.p("Bankām, kuru lapā traucē robotu pārbaude („Vai esi robots?”). „Ievadīt manuāli” — likmes "
                      "ieraksti pats; „Ievadīt ar MI” — iedod MI asistentam likmju tabulas ekrānšāviņu, un tas "
                      "aizpildīs likmes; „Ar MI testēt vietni” — MI pārbauda, vai lapa atveras bez robotu pārbaudes, "
                      "un, ja atveras, piedāvā uzrakstīt skriptu. Uz VM likmes kopā ar jauno banku produktu "
                      "nonāks tikai pēc tavas apskates un apstiprināšanas; produkts tabulā būs ar statusu „Traucē robots”.",
                      class_="status-muted")]
        footer = [ui.modal_button("Atcelt"),
                  ui.input_action_button("man_manual", "Ievadīt manuāli", class_="btn-outline-primary"),
                  ui.input_action_button("man_ai", "Ievadīt ar MI", class_="btn-primary"),
                  ui.input_action_button("man_site", "Ar MI testēt vietni", class_="btn-outline-primary")]
        title = "Pievienot likmes manuāli"
    else:
        notes = [ui.p("„Izveidot” — skripts (ar ievadīto PAVEIDS), ko raksti pats. „Izveidot ar MI” — tas pats skripts, un šī "
                      "informācija tiek nosūtīta MI asistentam, kas uzraksta un notestē skriptu. Uz VM skripts kopā ar "
                      "jauno produktu (banks.csv) nonāks tikai pēc veiksmīga testa un tavas apstiprināšanas. „Ievadīt likmes "
                      "manuāli” — ja bankas lapā traucē robotu pārbaude: skripta vietā likmes ievadi pats (vai iedod MI "
                      "ekrānšāviņu); produkts tabulā būs ar statusu „Traucē robots”.", class_="status-muted")]
        footer = [ui.modal_button("Atcelt"),
                  ui.input_action_button("create_new", "Izveidot", class_="btn-outline-primary"),
                  ui.input_action_button("create_new_ai", "Izveidot ar MI", class_="btn-primary"),
                  # bankām, kuru lapā traucē robotu pārbaude — skripta vietā likmes ievada pats vai MI no ekrānšāviņa
                  ui.input_action_button("man_manual", "Ievadīt likmes manuāli", class_="btn-outline-warning")]
        title = "Pievienot skriptu"
    return ui.modal(
        ui.p("Iepriekš ievadītie dati — izlabo un turpini. Iepriekš rakstītais skripts vai ievadītās likmes "
             "netika saglabātas.", class_="info-note") if values else None,
        ui.layout_columns(
            ui.tooltip(ui.input_text("new_bank", "Bankas īsais nosaukums", value=v.get("bank", ""),
                                     placeholder="piem., luminor"), "Faila nosaukumam: <banka>_<produkts>.py"),
            ui.input_select("new_product", "Produkta veids", choices=list(PRODUCTS), selected=v.get("product") or None),
            ui.input_select("new_segment", "Segments", choices=list(SEGMENTS), selected=v.get("segment") or None),
            ui.tooltip(ui.input_text("new_regcode", "regcode", value=v.get("regcode", ""),
                                     placeholder="reģ. nr. vai valsts kods"),
                       "LV bankām — reģistrācijas numurs, ārzemju — valsts kods, piem., LT; no tā nosaka valsti"),
            col_widths={"sm": [6, 6, 6, 6], "lg": [3, 3, 3, 3]}, class_="form-grid"),
        ui.layout_columns(
            ui.input_text("new_url", "Saite uz likmju lapu", value=v.get("url", "")),
            ui.input_text("new_paveids", "Paveids (PAVEIDS)", value=v.get("paveids", ""),
                          placeholder="piem., Termiņnoguldījums"),
            col_widths={"sm": [12, 12], "lg": [8, 4]}, class_="form-grid"),
        ui.input_selectize("new_sheets", "Rezultātu tabulas (var izvēlēties vairākas; „Info” — automātiski)",
                           choices=sheet_choices, selected=[t for t in v.get("sheets", []) if t in sheet_choices],
                           multiple=True, width="100%",
                           options={"placeholder": "nevienā lapā — tikai vēsturē", "plugins": ["remove_button"]}),
        ui.output_ui("new_form_warning"),  # segments neatbilst rezultātu tabulai
        ui.p(f"Rezultātu tabulu sarakstu neizdevās nolasīt: {sheets_error}", class_="status-error") if sheets_error else None,
        ui.tags.details(ui.tags.summary("Ko nozīmē pogas?", class_="small text-primary"), *notes, class_="mt-1"),
        title=title, size="l",
        footer=ui.div(*footer, class_="d-flex gap-2 flex-wrap"),
    )


def edit_server(input, session, ctx: Ctx, current: reactive.Value, editing: reactive.Value,
                editor_id: str, overview: Callable) -> EditApi:
    """editing — None vai {rel, name, base, original, banks_df, banks, new_row, start};
    overview — produktu tabula (testa produktu izvēlei apskates režīmā)."""
    last_test = reactive.Value(None)  # {rel, text, source: "mi"/"app", result} vai {rel, text, source, syntax}
    conflict = reactive.Value("")      # abu versiju salīdzinājums, ja VM fails mainījies
    pending = reactive.Value(None)     # MI ierakstītais teksts, kamēr pārlūks vēl nav atsūtījis redaktora saturu
    modal_sheets = reactive.Value([])  # Excel lapas, kas piedāvātas logā „Pievienot skriptu”
    sent = reactive.Value(None)        # tikko uz VM nosūtītais skripts {rel, name} — piedāvā palaist VM
    vm_run = reactive.Value("")        # skripts, kura skrāpēšana VM pašlaik notiek
    vm_run_started = [0.0]             # palaišanas laiks (time.monotonic)
    run_result = reactive.Value(None)  # pabeigtas palaišanas rezultāts logam {name, rows, failed}
    mi_wrote = reactive.Value(False)   # MI šajā labošanā ir ierakstījis tekstu (paskaidrojumam 1. solī)

    def start(state: dict) -> None:
        sent.set(None)
        last_test.set(None)
        conflict.set("")
        pending.set(state.get("start"))
        mi_wrote.set(False)
        editing.set(state)

    @reactive.effect
    def _browser_text():
        input.editor_text()  # pārlūks atsūtījis redaktora saturu — tas tagad ir aktuālais
        pending.set(None)

    def editor_text() -> str:
        with reactive.isolate():
            return pending() if pending() is not None else (input.editor_text() or "")

    def read_banks():
        text, checksum = vm_files.read_banks_file(ctx.vm)
        return (text, checksum), script_edit.read_banks(text)

    def busy_error() -> None:
        with reactive.isolate():
            ed = editing()
        if ed:
            raise ValueError(f"Pašlaik tiek labots {ed['rel']} — vispirms apstiprini vai atcel labošanu")

    def lock_all(objs: list[str]) -> None:
        """Bloķēšanas atzīmes labošanas laikam; ja kāda aizņemta — ValueError (to redz arī MI)."""
        for n, obj in enumerate(objs):
            problem = acquire(ctx, obj)
            if problem:
                for taken in objs[:n]:
                    release(ctx, taken)
                raise ValueError(problem)

    def stop_editing() -> None:
        with reactive.isolate():
            ed = editing()
        if ed:
            for obj in ed.get("locks", []):
                release(ctx, obj)
        editing.set(None)
        last_test.set(None)

    def open_existing(rel: str, start_text: str | None = None, restored: str = "", origin: str = "manual") -> None:
        """restored — vēstures versija, kas atvērta atjaunošanai (commit apraksta sākuma tekstam);
        origin — kā labošana sākta: "manual" (ar roku) vai "mi" (MI asistents); jaunam skriptam (open_new) —
        "new" vai "new_mi" (logā „Pievienot skriptu” nospiests „Izveidot ar MI” vai MI rīks new_script)."""
        busy_error()
        lock_all([rel])
        name = rel.removeprefix("scrapers/")[:-3]
        try:
            banks, df = read_banks()
            try:
                text, checksum = vm_files.read_file(ctx.vm, rel)
            except FileNotFoundError:
                # Rinda ar manuāli ievadītām likmēm, kurai skripta vēl nav — skriptu var uzrakstīt tagad
                if script_edit.test_rows(df, name).empty:
                    raise
                text, checksum = "", None
                start_text = script_edit.NEW_SCRIPT_TEXT if start_text is None else start_text
        except Exception:
            release(ctx, rel)
            raise
        current.set(rel)
        start({"rel": rel, "name": name, "base": checksum, "original": text,
               "banks_df": df, "banks": banks, "new_row": False, "locks": [rel], "restored": restored,
               "origin": "restore" if restored else origin,
               "start": text if start_text is None else start_text})
        if origin == "mi" and start_text is not None:
            mi_wrote.set(True)

    def open_new(bank: str, product: str, row: dict, origin: str = "new", paveids: str = "") -> str:
        busy_error()
        name = script_edit.script_name(bank, product)
        if name in vm_files.bank_scripts(ctx.vm):
            raise ValueError(f"Skripts {name}.py VM jau ir — to var labot, nevis veidot no jauna")
        banks, df = read_banks()
        row = {**row, "produkts": product, "skripts": name}
        df = pd.concat([df, pd.DataFrame([row])], ignore_index=True)
        error = vm_files.validate_text(load_banks, script_edit.banks_text(df))
        if error:
            raise ValueError(error)
        objs = [f"scrapers/{name}.py", BANKS]  # jaunā rinda nonāks banku sarakstā
        lock_all(objs)
        start({"rel": f"scrapers/{name}.py", "name": name, "base": None, "original": "", "locks": objs, "origin": origin,
               "form": script_edit.form_values(bank, row, paveids),
               "banks_df": df, "banks": banks, "new_row": True, "start": script_edit.new_script_text(paveids),
               "paveids": paveids.strip()})
        return name

    async def set_text(text: str) -> None:
        """Aizvieto redaktora saturu (labošanas laikā; to dara MI)."""
        mi_wrote.set(True)
        with reactive.isolate():
            if text != (input.editor_text() or ""):
                pending.set(text)
        await session.send_custom_message("cm_text", {"id": editor_id, "text": text})  # kreisā puse paliek

    async def check_syntax(ed: dict, text: str, source: str) -> str:
        problem = script_test.syntax_error(text, ed["name"])
        await session.send_custom_message("cm_mark", {"id": editor_id, "line": problem[0] if problem else None})
        if problem:
            last_test.set({"rel": ed["rel"], "text": text, "source": source, "syntax": problem[1]})
        return problem[1] if problem else ""

    def test_args(ed: dict, text: str):
        """(skripts, faili, banks.csv rinda testam)."""
        rows = script_edit.test_rows(ed["banks_df"], ed["name"])
        if rows.empty:
            raise ValueError("Šis skripts netiek izmantots nevienā produktā — testam vajag produktu")
        try:
            with reactive.isolate():
                choice = input.test_row()
        except SilentException:  # izvēlne vēl nav parādīta (piem., MI tikko atvēra skriptu)
            choice = None
        row = ed["banks_df"].loc[int(choice)] if choice and int(choice) in rows.index else rows.iloc[0]
        files = script_test.collect_files(ctx.vm, row["skripts"], {ed["name"]: text})
        return row["skripts"], files, script_edit.entry_from_row(row)

    async def test_now() -> tuple[str, script_test.TestResult | None]:
        """Tests MI čatam: (sintakses kļūda vai "", rezultāts). Rezultāts redzams arī lietotājam."""
        with reactive.isolate():
            ed = editing()
        if not ed:
            raise ValueError("Neviens skripts netiek labots — vispirms write_script vai new_script")
        text = editor_text()
        problem = await check_syntax(ed, text, "mi")
        if problem:
            return problem, None
        script, files, entry = test_args(ed, text)
        lock_all(ed.get("locks", []))
        result = await asyncio.to_thread(script_test.run_test, files, script, entry)
        last_test.set({"rel": ed["rel"], "text": text, "source": "mi", "result": result})
        return "", result

    @reactive.effect
    @reactive.event(input.edit)
    def _edit():
        if not current():
            ui.notification_show("Vispirms spied „Apskatīt/labot skriptu” tabulas rindā", type="warning")
            return
        try:
            open_existing(current())
        except (ValueError, VMError, OSError) as e:
            ui.notification_show(str(e), type="warning")

    def show_form(values: dict | None = None) -> None:
        sheets, error = [], ""
        try:
            sheets = vm_files.read_sheets(ctx.vm)[0]
        except (ValueError, VMError, OSError) as e:
            error = str(e)
        modal_sheets.set(sheets)
        ui.modal_show(new_script_modal(bank_rows.sheet_choices(sheets), error, values=values))

    @reactive.effect
    @reactive.event(input.new_script)
    def _ask_new():
        if editing():
            ui.notification_show("Vispirms pabeidz vai atcel pašreizējo labošanu", type="warning")
        elif ctx.vm:
            show_form()

    @render.ui
    def new_form_warning():
        try:
            warning = bank_rows.segment_warning(input.new_segment(), input.new_sheets() or ())
        except SilentException:
            return None
        return ui.div("⚠ ", warning, class_="warn-box") if warning else None

    def create_from_form(for_ai: bool) -> str | None:
        """Izveido skriptu no loga „Jauns skripts”. for_ai — atgriež ziņu MI čatam."""
        product, paveids = input.new_product(), input.new_paveids().strip()
        regcode = input.new_regcode().strip()
        row = {"regcode": regcode, "url": input.new_url().strip(), "segments": input.new_segment(),
               "valsts": bank_rows.country_from_regcode(regcode)}
        if for_ai and not paveids:
            ui.notification_show("Ievadi paveidu — MI jāzina, kuru paveidu skrāpēt", type="warning")
            return None
        try:
            row["lapas"] = bank_rows.check_sheets(";".join(input.new_sheets() or ()), product, modal_sheets())
            name = open_new(input.new_bank(), product, row, origin="new_mi" if for_ai else "new", paveids=paveids)
        except (ValueError, VMError, OSError) as e:
            ui.notification_show(str(e), type="error", duration=12)
            return None
        ui.modal_remove()
        return script_edit.ai_request(name, product, paveids, row) if for_ai else name

    def create_for_ai() -> str | None:
        return create_from_form(True)

    @reactive.effect
    @reactive.event(input.create_new)
    def _create_new():
        create_from_form(False)

    @reactive.effect
    @reactive.event(input.cancel_edit)
    def _cancel():
        stop_editing()

    @render.ui
    def edit_panel():
        ed = editing()
        if not ed:
            return None
        rows = script_edit.test_rows(ed["banks_df"], ed["name"])
        choices = {str(i): script_edit.row_label(r) for i, r in rows.iterrows()}
        note = ("Šis skripts netiek izmantots nevienā produktā — testam vajag produktu (tabulas cilnē „Skripti neietekmē "
                "rezultātu tabulas” poga „Pievienot produktu”)." if not choices else "")
        return ui.div(
            ui.h6("1. solis — pārbaudi izmaiņas un notestē lietotnē", class_="mt-1"),
            ui.output_ui("step_note"),  # atsevišķi: mainoties (MI ieraksta tekstu), testa rindas izvēle paliek
            ui.input_select("test_row", "Testa produkts (banks.csv)", choices=choices, width="100%"),
            ui.p(note, class_="status-muted") if note else None,
            ui.output_ui("mi_test_out"),
            ui.div(ui.input_task_button("run_test", "Testēt lietotnē", label_busy="Testē lietotnē…"),
                   # data-overlay: smilšu pulkstenis uzreiz (editor.js) — bloķēšanas atzīmes noņemšana VM aizņem brīdi
                   ui.input_action_button("cancel_edit", "Atcelt izmaiņas", class_="btn-outline-secondary",
                                          **{"data-overlay": "Atceļ izmaiņas…"}),
                   ui.input_action_button("back_to_form", "Atpakaļ uz formu", class_="btn-outline-secondary",
                                          **{"data-overlay": "Atver logu „Pievienot skriptu”…"},
                                          title="Labot bankas, segmenta, saites u.c. datus logā „Pievienot skriptu”; "
                                                "skripts netiks saglabāts") if ed.get("form") else None,
                   # Bieži tieši šeit kļūst skaidrs, ka bankas lapu skrāpēt nevar (robotu pārbaude)
                   ui.input_action_button("to_manual", "Ievadīt likmes manuāli", class_="btn-outline-warning ms-auto",
                                          title="Ja bankas lapā traucē robotu pārbaude un skriptu nevar uzrakstīt"),
                   class_="d-flex gap-2"),
            ui.output_ui("test_out"),
            class_="mt-3")

    # Apskates režīmā (pirms „Labot”) — VM esošās versijas tests lietotnē; nekas netiek mainīts
    view_result = reactive.Value(None)  # {rel, text, source, result}

    def view_rows() -> pd.DataFrame | None:
        data, rel = overview(), current()
        if data is None or not rel:
            return None
        return script_edit.test_rows(data["table"], rel.removeprefix("scrapers/")[:-3])

    @render.ui
    def view_test_panel():
        rows = view_rows()
        if editing() or rows is None:
            return None
        if rows.empty:
            return ui.p("Šo skriptu neizmanto neviens produkts — testam vajag produktu.", class_="status-muted mt-2")
        choices = {str(i): f"{r['banka'] or r['regcode']} · {r['segments']} · {r['produkts']} · {r['skripts']}"
                   for i, r in rows.iterrows()}
        return ui.div(
            ui.div(ui.input_select("view_test_row", "Testa produkts", choices=choices, width="100%"),
                   # tāda pati poga kā labošanas 1. solī (zila)
                   ui.div(ui.input_task_button("view_test", "Testēt lietotnē", label_busy="Testē lietotnē…"),
                          class_="mb-3 text-nowrap"),
                   class_="d-flex gap-2 align-items-end"),
            ui.p("Tests palaiž VM esošo skripta versiju lietotnē (atsevišķā procesā) — nekas netiek saglabāts ne "
                 "VM, ne vēsturē.", class_="status-muted small mb-1"),
            ui.output_ui("view_test_out"), class_="mt-2")

    @ui.bind_task_button(button_id="view_test")  # poga paliek „Testē lietotnē…”, kamēr tests notiek
    @reactive.extended_task
    async def view_task(rel, files, script, entry):
        try:
            result = await asyncio.to_thread(script_test.run_test, files, script, entry)
        except Exception as e:  # neparedzēta kļūda nedrīkst apturēt lietotni
            result = script_test.TestResult(False, pd.DataFrame(), f"Testu neizdevās palaist: {e}")
        return {"rel": rel, "result": result}

    @reactive.effect
    @reactive.event(input.view_test)
    def _view_test():
        rel, rows = current(), view_rows()
        if not rel or rows is None or rows.empty:
            return
        choice = input.view_test_row()
        row = rows.loc[int(choice)] if choice and int(choice) in rows.index else rows.iloc[0]
        try:  # skripts un palīgfaili — tieši no VM (pašreizējā versija)
            files = script_test.collect_files(ctx.vm, row["skripts"], {})
        except (VMError, OSError) as e:
            ui.notification_show(f"Skriptu neizdevās nolasīt no VM: {e}", type="error", duration=10)
            return
        view_result.set(None)
        view_task.invoke(rel, files, row["skripts"], script_edit.entry_from_row(row))

    @reactive.effect
    def _store_view_result():
        view_result.set(view_task.result())

    @render.ui
    def view_test_out():
        t = view_result()
        if view_task.status() == "running":  # tests notiek fonā — lai redzams, ka kaut kas notiek
            return ui.div(ui.span("⏳", class_="hourglass me-2"), ui.strong("Tests lietotnē notiek… "),
                          "Parasti tas aizņem līdz minūtei; pirmajā reizē pēc lietotnes palaišanas Chromium "
                          "lejupielāde var aizņemt vēl dažas minūtes.", class_="preview-box my-2")
        if not t or t["rel"] != current():
            return None
        view = result_view(t, "Tests lietotnē", "view_test_rates")
        data = overview()
        name = t["rel"].removeprefix("scrapers/")[:-3]
        robot = data is not None and any(k[4] == name for k in data["manual"])
        hint = (ui.p("Skripts strādā, bet produktam likmes vēl tiek ievadītas manuāli („Traucē robots”). Lai VM to "
                     "atkal skrāpētu, spied „Labot”, „Testēt lietotnē” un „Apstiprināt un nosūtīt uz VM” — "
                     "manuālās likmes tiks izņemtas.", class_="info-note mt-2")
                if robot and t["result"].ok else None)
        return ui.div(view, hint)

    @render.data_frame
    def view_test_rates():
        t = view_result()
        return render.DataGrid(t["result"].rates, width="100%") if t and t["result"].ok else None

    @render.ui
    def fix_ai_button():
        """„Labot ar MI” nav vajadzīga, ja skripts atvērts ar „Izveidot ar MI” — MI to jau raksta."""
        ed = editing()
        if ed and ed.get("origin") == "new_mi":
            return None
        return ui.input_action_button("fix_ai", "Labot ar MI", class_="btn-outline-primary btn-sm")

    @render.ui
    def step_note():
        """1. soļa paskaidrojums: kas redzams kurā pusē un kā izmaiņas nonāks VM (visiem labošanas veidiem vienāds)."""
        ed = editing()
        if not ed:
            return None
        to_vm = ("Uz VM tas kopā ar jauno produktu (banks.csv) nonāks" if ed["new_row"] else
                 "Uz VM tas nonāks" if not ed["original"] else "Uz VM tā nonāks")
        to_vm += " tikai pēc testa lietotnē un apstiprināšanas."
        mi = mi_wrote() or ed.get("origin") in ("mi", "new_mi")
        if not ed["original"]:  # jauns skripts (vai rinda ar manuālām likmēm, kurai skripta vēl nav) — viens redaktors
            what = ("Jauns skripts — to raksta MI asistents; vari to labot arī ar roku." if mi else
                    "Jauns skripts — raksti to redaktorā (vai palūdz MI asistentam).")
        elif mi_wrote():
            what = ("Pa labi — MI labotā versija (vari to labot arī ar roku), pa kreisi — pašreizējā VM versija; "
                    "atšķirības iekrāsotas.")
        elif ed.get("origin") == "restore":
            what = f"Pa labi — vēstures versija {ed['restored']}, pa kreisi — pašreizējā VM versija; atšķirības iekrāsotas."
        elif mi:
            what = ("MI asistents labo skriptu — tā labojums parādīsies labajā pusē, pa kreisi paliks pašreizējā "
                    "VM versija.")
        else:
            what = ("Pa labi — jaunā versija (labo šeit), pa kreisi — pašreizējā VM versija; atšķirības iekrāsojas, "
                    "kamēr raksti.")
        return ui.p(what, " ", to_vm, class_="info-note")

    @ui.bind_task_button(button_id="run_test")
    @reactive.extended_task
    async def test_task(rel, text, files, script, entry):
        try:
            result = await asyncio.to_thread(script_test.run_test, files, script, entry)
        except Exception as e:  # neparedzēta kļūda nedrīkst apturēt lietotni
            result = script_test.TestResult(False, pd.DataFrame(), f"Testu neizdevās palaist: {e}")
        return {"rel": rel, "text": text, "source": "app", "result": result}

    @reactive.effect
    @reactive.event(input.run_test)
    async def _run_test():
        ed, text = editing(), editor_text()
        if not ed or await check_syntax(ed, text, "app"):
            return
        try:
            script, files, entry = test_args(ed, text)
            lock_all(ed.get("locks", []))
        except (ValueError, VMError, OSError) as e:
            ui.notification_show(str(e), type="warning")
            return
        last_test.set(None)
        test_task.invoke(ed["rel"], text, files, script, entry)

    @reactive.effect
    def _store_result():
        last_test.set(test_task.result())

    fresh = reactive.Value(False)  # pēdējais tests bija tieši redaktorā esošajam tekstam

    @reactive.effect(priority=10)  # pirms rezultāta zīmēšanas; mainās tikai stāvoklis, ne katrs taustiņš
    def _fresh():
        t = last_test()
        try:
            text = input.editor_text()
        except SilentException:  # pārlūks redaktora saturu vēl nav atsūtījis
            text = None
        fresh.set(bool(t) and (text is None or t["text"] == text))

    def current_test(source: str) -> dict | None:
        """Pēdējais šī avota tests, ja tas bija tieši redaktorā esošajam tekstam (citādi tas vairs neder)."""
        t, ed = last_test(), editing()
        if not t or not ed or t["rel"] != ed["rel"] or t.get("source") != source or not fresh():
            return None
        return t

    def result_view(t: dict, label: str, table_id: str):
        """Testa rezultāts: virsraksts (izdevās / kļūda), kļūdas izvade un noskrāpētās likmes."""
        if "syntax" in t:
            return ui.div(ui.strong(f"{label}: sintakses kļūda — "), t["syntax"], class_="error-box mt-2")
        res = t["result"]
        head = (ui.p(f"✓ {label} izdevās: {len(res.rates)} likmes, {res.seconds} s.", class_="status-ok mt-2 mb-1")
                if res.ok else ui.div(ui.strong(f"{label} neizdevās: "), res.error, class_="error-box mt-2"))
        return ui.div(
            head,
            ui.pre(res.trace, class_="trace-box") if res.trace else None,
            ui.tags.details(ui.tags.summary("Skripta izvade"), ui.pre(res.output, class_="trace-box"))
            if res.output.strip() else None,
            ui.output_data_frame(table_id) if res.ok else None)

    @render.ui
    def mi_test_out():
        """1. solis: MI testa rezultāts (ja MI testēja tieši šo tekstu)."""
        t = current_test("mi")
        return ui.div(result_view(t, "MI tests", "mi_test_rates"), class_="mb-2") if t else None

    @render.ui
    def test_out():
        """2. solis pēc veiksmīga testa lietotnē; ja kods pēc testa mainīts — atpakaļ 1. solī."""
        t, ed = last_test(), editing()
        if not t or not ed or t["rel"] != ed["rel"] or t.get("source") != "app":
            return None
        if current_test("app") is None:
            return ui.p("Kods mainīts pēc testa — notestē lietotnē vēlreiz.", class_="status-error mt-2")
        view = result_view(t, "Tests lietotnē", "test_rates")
        if "syntax" in t or not t["result"].ok:
            return view
        return ui.div(
            view,
            ui.h6("2. solis — nosūti uz VM", class_="mt-3"),
            ui.div("Izmaiņas vēl nav nogādātas VM, lai tās būtu spēkā nākamajā skrāpēšanas reizē.", class_="step-note mb-2"),
            ui.input_text("commit_msg", "Izmaiņu apraksts (commit)", width="100%",
                          value=f"atjaunota versija {ed['restored']}" if ed.get("restored") else "",
                          placeholder="piem., mainīta tabulas atrašana"),
            ui.input_action_button("approve", "Apstiprināt un nosūtīt uz VM", class_="btn-primary busy-btn",
                                   **{"data-busy": "Nosūta uz VM…"}),
            ui.output_ui("conflict_out"),
            class_="mt-2")

    def rates_grid(source: str):
        t = current_test(source)
        return render.DataGrid(t["result"].rates, width="100%") if t and "result" in t else None

    @render.data_frame
    def test_rates():
        return rates_grid("app")

    @render.data_frame
    def mi_test_rates():
        return rates_grid("mi")

    @render.ui
    def conflict_out():
        return ui.div(ui.h6("Versija VM (pa kreisi) un tava versija (pa labi)"), ui.HTML(conflict()),
                      class_="error-box mt-2") if conflict() else None

    @reactive.effect
    @reactive.event(input.approve)
    def _approve():
        ed, t, text = editing(), last_test(), editor_text()
        if (not ed or not t or t["rel"] != ed["rel"] or t.get("source") != "app" or "result" not in t
                or not t["result"].ok):
            ui.notification_show("Vispirms skriptam jāiziet tests — spied „Testēt lietotnē”", type="warning")
            return
        if t["text"] != text:
            ui.notification_show("Kods mainīts pēc testa — notestē lietotnē vēlreiz", type="warning")
            return
        message = input.commit_msg().strip()
        if not message:
            ui.notification_show("Ievadi izmaiņu aprakstu", type="warning")
            return
        problems = call(vm_files.product_problems, ctx.vm, ed["banks_df"], {ed["name"]: text})
        if problems:
            ui.notification_show(f"Nevar nosūtīt: {problems}", type="error", duration=12)
            return
        manual = call(vm_files.read_manual, ctx.vm)
        if manual is None:
            return
        files = {ed["rel"]: (text, ed["base"])}
        if ed["new_row"]:
            files[BANKS] = (script_edit.banks_text(ed["banks_df"]), ed["banks"][1])
        # Skripts atkal strādā: tā rindām likmes vairs neievada manuāli (statuss mainīsies pēc skrāpēšanas VM)
        robot_keys = [k for k in manual[0] if k[4] == ed["name"]]
        if robot_keys:
            files[MANUAL_FILE] = (manual_csv({k: v for k, v in manual[0].items() if k not in robot_keys}), manual[1])
            message += f"; {len(robot_keys)} produkt{'am' if len(robot_keys) == 1 else 'iem'} likmes vairs neievada manuāli"
        try:
            result = vm_files.save_files(ctx.vm, files, ctx.user(), f"{ed['name']}.py: {message}")
        except ConflictError as e:  # lietotājs redz abas versijas
            ui.notification_show(str(e), type="error", duration=None)
            conflict.set(vm_git.diff_html(e.vm_text, files[e.rel][0], "VM versija", "tava versija"))
            return
        except (VMError, OSError) as e:
            ui.notification_show(str(e), type="error", duration=12)
            return
        if result:
            ui.notification_show(f"{ed['name']}.py nosūtīts uz VM" + (f" (commit {result.commit})"
                                 if result.commit else " (izmaiņu nebija)"), type="message")
            show_backup(result.backup)
            stop_editing()
            current.set(ed["rel"])
            sent.set({"rel": ed["rel"], "name": ed["name"]})
            ctx.bump()
            ui.modal_show(sent_modal(ed["name"]))

    @render.ui
    def sent_panel():
        s = sent()
        if not s or editing() or current() != s["rel"]:
            return None
        if vm_run() == s["name"]:
            return ui.div(ui.span("⏳", class_="hourglass me-2"), ui.strong(f"Skrāpēšana VM notiek ({s['name']}.py)… "),
                          "Kad tā beigsies, statuss tabulā atjaunosies.", class_="preview-box my-2")
        return ui.div(
            ui.strong(f"{s['name']}.py ir nosūtīts uz VM. "), RUN_HINT,
            ui.div(ui.input_action_button("run_sent", "Palaist VM", class_="btn-primary btn-sm busy-btn",
                                          **{"data-busy": "Palaiž…"}), class_="mt-2"),
            class_="preview-box my-2")

    def sent_modal(name: str):
        return ui.modal(
            ui.p(ui.strong(f"{name}.py ir nosūtīts uz VM."), " ", RUN_HINT),
            title="Skripts nosūtīts uz VM",
            footer=ui.div(ui.modal_button("Vēlāk"),
                          ui.input_action_button("run_sent_modal", "Palaist VM", class_="btn-primary ms-2 busy-btn",
                                                 **{"data-busy": "Palaiž…"})),
            easy_close=True)

    @reactive.effect
    @reactive.event(input.run_sent, input.run_sent_modal)
    def _run_sent():
        ui.modal_remove()
        s = sent()
        if not s:
            return
        busy = call(vm_data.is_running, ctx.vm)
        if busy is None:
            return
        if busy:
            ui.notification_show("Skrāpēšana VM jau notiek — pagaidi, līdz tā beidzas", type="warning")
        elif call(vm_data.start_run, ctx.vm, "", s["name"]):
            vm_run_started[0] = time.monotonic()
            run_result.set(None)
            vm_run.set(s["name"])
            ui.modal_show(run_modal(s["name"]))

    def run_modal(name: str):
        """Atsevišķs logs, kamēr skripts skrāpē VM; beigās tajā pašā logā redzams katras rindas statuss."""
        return ui.modal(ui.output_ui("run_modal_body"), title=f"Skrāpēšana VM — {name}.py",
                        footer=ui.modal_button("Aizvērt"), easy_close=False)

    @render.ui
    def run_modal_body():
        name, res = vm_run(), run_result()
        if name:
            return ui.div(ui.div(ui.HTML(RAKE_SVG),
                                 ui.div(ui.strong("Skrāpēšana VM notiek…"), ui.br(),
                                        ui.span("Parasti tas aizņem līdz pāris minūtēm. Logu var aizvērt — "
                                                "skrāpēšana turpināsies, un beigās šis logs atvērsies ar rezultātu.",
                                                class_="status-muted small")),
                                 class_="d-flex flex-wrap align-items-center gap-3"))
        if not res:
            return None
        all_ok = bool(res["rows"]) and all(status == "izdevās" for _, status, _ in res["rows"])
        head = (ui.div(ui.strong("Skrāpēšana pabeigta ar kļūdu."), class_="error-box mb-2") if res["failed"] else
                ui.p(ui.strong("Skrāpēšana pabeigta veiksmīgi."), class_="status-ok mb-2") if all_ok else
                ui.p(ui.strong("Skrāpēšana pabeigta."), class_="mb-2"))
        items = [ui.tags.li(ui.strong(label + ": "), status,
                            ui.div(error, class_="error-box mt-1") if error else None)
                 for label, status, error in res["rows"]]
        return ui.div(head, ui.tags.ul(*items) if items else ui.p("Produktu statuss nav atrasts.", class_="status-muted"),
                      ui.p("Statuss tabulā ir atjaunots.", class_="status-muted small"))

    @reactive.effect
    def _poll_run():
        name = vm_run()
        if not name:
            return
        reactive.invalidate_later(5)
        if time.monotonic() - vm_run_started[0] < 4:  # process VM var vēl nebūt sācies
            return
        with reactive.isolate():
            if call(vm_data.is_running, ctx.vm) is not False:
                return  # vēl notiek (vai VM kļūda — mēģina vēlreiz)
            vm_run.set("")
            sent.set(None)
            ctx.bump()
            found = call(vm_files.banks_table, ctx.vm)
            rows = found[0][found[0]["skripts"] == name] if found else pd.DataFrame()
            found_rows = [(f"{r['banka'] or r['regcode']} ({r['produkts']}, {r['segments']})", r["statuss"],
                           r["kļūda"] if r["statuss"] == "kļūda" else "") for _, r in rows.iterrows()]
            failed = any(status == "kļūda" for _, status, _ in found_rows)
            run_result.set({"name": name, "rows": found_rows, "failed": bool(failed)})
            # Logs varēja būt aizvērts — tad rezultātu atver no jauna
            ui.modal_show(run_modal(name))

    return EditApi(open_existing, open_new, create_for_ai, set_text, editor_text, test_now, stop_editing, show_form)
