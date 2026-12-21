"""Sadaļas „Veikt izmaiņas” cilne „Banku produkti”: viena tabula — banku saraksta rindas kopā ar skriptiem un statusu (14., 27.).

Katrā tabulas rindā pogas: „Apskatīt/labot produktu” / „Pievienot rindu” un „Dzēst” (logs, modulis rinda.py) un
„Apskatīt/labot skriptu”,
kas uznirstošā logā atver „Skripts” (saturs, labošana, tests — skripti_labot.py) un „Skripta vēsture”
(Git vēsture, salīdzinājums, atjaunošana); blakus MI čats.
"""
import json

from shiny import module, reactive, render, ui
from shiny.types import SilentException

import bank_rows
import excel_grid
import manual_rates
import script_edit
import vm_data
import vm_files
import vm_git
import vm_locks
from scrapers.models import STATUS_ROBOT
from sync.vm import VMError
from . import manuali, rinda, skripti_labot, skripti_mi, skripti_pivot
from .common import Ctx, call, loading, locked_call, need_vm, show_backup, status_note

SCRIPT_TAB = "Skripts"
SCRIPT_BUTTON = "Apskatīt/labot skriptu"  # rindas poga, kas atver skripta un MI logu
# Tabulas kolonnu grupas (virsraksti virs kolonnām)
SCRIPT_GROUP = "Darbības ar skriptiem"
RESULT_GROUP = "Rezultāts pēc skriptu veiksmīgas iedarbināšanas"
NO_EXCEL_GROUP = "Produkts banku sarakstā (nav nevienā rezultātu tabulā)"
INFO_GROUP = "Info — aizpildās automātiski pēc skriptu veiksmīgas iedarbināšanas"


@module.ui
def tab_ui():
    toolbar = ui.div(
        # Paslēpta: redzamā poga ir cilnē „Skripti” (skripti_pivot.py), kas nospiež šo (viens apstrādātājs)
        ui.input_action_button("new_script", "+ Pievienot skriptu", class_="btn-outline-primary btn-sm d-none"),
        ui.input_action_button("reload", "Pārlādēt", class_="btn-outline-secondary btn-sm",
                               title="Nolasīt no VM no jauna visas „Veikt izmaiņas” cilnes", **{"data-overlay": "Pārlādē datus no VM…"}),
        class_="d-flex gap-2 align-items-center flex-wrap mb-2 toolbar")
    # Tabula pa visu platumu (filtri — kolonnu virsrakstos, kā Excel); skripta logs — dialog_ui
    table_card = ui.card(ui.output_ui("no_vm"), toolbar, status_note(), ui.div(ui.output_ui("sheet_tabs"), class_="sheet-tabs"),
                         ui.output_ui("sheets_note"),
                         loading("Ielādē banku produktus no VM…", module.resolve_id("rows")),
                         ui.div(ui.output_ui("rows"), class_="excel-grid"))
    return table_card


@module.ui
def pivot_ui():
    """Cilne „Skripti” (tā pati moduļa vārdtelpa, tāpēc tās pogas apstrādā tab_server)."""
    return skripti_pivot.pivot_card()


@module.ui
def dialog_ui():
    """Skripts (vai manuālā likmju ievade) un MI čats — vienā uznirstošā logā pāri tabulai, kas atveras, kad
    lietotājs atver skriptu (rindas poga „Apskatīt/labot skriptu”, jauns skripts) vai sāk ievadīt likmes manuāli.
    Logs ir lapas daļa (nevis ui.modal), lai redaktors un čata saruna saglabājas, to aizverot un atverot; tas ir
    ārpus cilnēm, lai to var atvērt gan no „Skripti”, gan no „Banku produkti”."""
    viewer = ui.navset_card_underline(
        ui.nav_panel(SCRIPT_TAB, ui.output_ui("script_usage"), ui.output_ui("file_info"), ui.output_ui("sent_panel"),
                     skripti_labot.edit_buttons(),
                     ui.div(id=module.resolve_id("editor"), class_="code-editor"),
                     ui.output_ui("view_test_panel"),  # apskates režīmā — VM versijas tests lietotnē
                     ui.output_ui("edit_panel")),
        ui.nav_panel("Skripta vēsture",
                     ui.p("Izvēlies vienu versiju (salīdzināt ar pašreizējo vai atjaunot) vai divas versijas "
                          "(salīdzināt savā starpā).", class_="status-muted"),
                     # Pogas un salīdzinājums virs saraksta — rezultāts redzams uzreiz, nav jāritina zem tabulas
                     ui.div(ui.input_action_button("compare", "Salīdzināt", class_="btn-outline-primary"),
                            ui.input_action_button("restore", "Atjaunot šo versiju", class_="btn-outline-danger"),
                            class_="d-flex gap-2 mb-2"),
                     ui.div(ui.output_ui("diff"), class_="mb-2"),
                     ui.output_data_frame("history")),
        id="viewer",
    )
    left = ui.div(ui.output_ui("manual_panel"), ui.div(viewer, id=module.resolve_id("viewer_box")))
    dialog = ui.div(
        ui.div(ui.output_ui("area_title"),
               ui.input_action_button("close_area", "×", class_="btn-close-area", title="Aizvērt"),
               class_="script-dialog-header"),
        ui.layout_columns(left, skripti_mi.chat_card(), col_widths=[7, 5]),
        class_="script-dialog")
    return ui.div(dialog, id=module.resolve_id("script_area"), class_="script-overlay", style="display: none")


@module.server
def tab_server(input, output, session, ctx: Ctx):
    editor_id = module.resolve_id("editor")
    diff_html = reactive.Value("")
    action_id = module.resolve_id("row_action")
    current = reactive.Value(None)      # logā atvērtais skripts (scrapers/<nosaukums>.py)
    editing = reactive.Value(None)      # labošanas stāvoklis (sk. skripti_labot.edit_server)
    delete_banks = reactive.Value("")   # saraksta kontrolsumma, kad parādīts dzēšanas apstiprinājums
    delete_target = reactive.Value(None)  # dzēšamais skripts {rel, checksum} no apstiprinājuma brīža

    @reactive.calc
    def overview():
        """Saraksts ar statusu (VM DB) + skripti; ekrāna tabula un atsauces (rinda, skripts)."""
        ctx.refresh()  # „Pārlādēt” un katra saglabāšana VM to palielina — atjaunojas visas cilnes
        if not ctx.vm:
            return None
        found, names = call(vm_files.banks_table, ctx.vm), call(vm_files.bank_scripts, ctx.vm)
        rates = call(vm_data.all_rates, ctx.vm)
        if found is None or names is None or rates is None:
            return None
        sheets, sheets_error = [], ""
        try:  # Excel lapu saraksts — tās pašas lapas un kolonnas kā Excel failā
            sheets = vm_files.read_sheets(ctx.vm)[0]
        except (ValueError, OSError, vm_files.VMError) as e:  # VM kļūda — paziņojums, nevis pelēks ekrāns
            sheets_error = str(e)
        locks = call(vm_locks.list_locks, ctx.vm) or {}  # kurš pašlaik ko labo
        manual = call(vm_files.read_manual, ctx.vm)  # rindas, kuru likmes ievada manuāli (traucē robots)
        return {"table": found[0], "checksum": found[1], "scripts": names, "sheets": sheets,
                "sheets_error": sheets_error, "latest": bank_rows.latest_rates(rates), "locks": locks,
                "manual": manual[0] if manual else {}, "manual_checksum": manual[1] if manual else None}

    @reactive.effect
    @reactive.event(input.reload)
    def _reload():  # „Pārlādēt” (arī cilnē „Skripti”) — visas „Veikt izmaiņas” cilnes no VM
        ctx.bump()
        ui.notification_show("Dati pārlādēti no VM", type="message", duration=3)

    # Cilnes (lapas) un sarkanās cilnes; pārzīmē tikai tad, ja tās mainās, lai izvēle nepazūd
    tab_state = reactive.Value(None)

    @reactive.effect
    def _tab_state():
        data = overview()
        if data is None:
            return
        state = (tuple(bank_rows.tabs(data["sheets"])), frozenset(bank_rows.error_tabs(data["table"], data["sheets"])),
                 frozenset(bank_rows.error_tabs(data["table"], data["sheets"], STATUS_ROBOT)))
        with reactive.isolate():
            if state != tab_state():
                tab_state.set(state)

    @render.ui
    def sheet_tabs():
        state = tab_state()
        if state is None:
            return None
        titles, errors, robots = state
        with reactive.isolate():
            try:
                chosen = input.sheet_tab()
            except SilentException:  # pirmajā reizē cilnes vēl nav
                chosen = None

        def label(t: str):  # kļūda (sarkana) ir svarīgāka par „Traucē robots” (dzeltena)
            if t in errors:
                return ui.span(f"⚠ {t}", class_="tab-error", title="Lapā ir produkts ar kļūdu")
            if t in robots:
                return ui.span(t, class_="tab-robot", title="Lapā ir produkts ar statusu „Traucē robots” — "
                                                            "likmes ievada manuāli")
            return t
        return ui.navset_tab(
            *[ui.nav_panel(label(t), value=t) for t in titles],
            id="sheet_tab", selected=chosen if chosen in titles else titles[0])

    @reactive.calc
    def view():
        data = overview()
        if data is None:
            return None
        return bank_rows.tab_view(input.sheet_tab(), data["table"], data["scripts"], data["latest"], data["sheets"])

    @render.ui
    def sheets_note():
        data = overview()
        if data and data["sheets_error"]:
            return ui.p(f"Rezultātu tabulu saraksts ir kļūdains ({data['sheets_error']}) — labo to sadaļā „Veikt izmaiņas” → „Rezultātu tabulas”.",
                        class_="status-error small")
        return None

    manual_api = manuali.manual_server(input, ctx, overview, editing)
    row_api = rinda.row_server(input, ctx, overview, manual_api.open_row)

    def action_buttons(n: int, idx: int | None, script: str, movable: bool, robot: bool = False,
                       has_script: bool = True, row_buttons: bool = True, script_buttons: bool = True,
                       target: str = action_id):
        """Rindas pogas; nospiežot lietotnei (ievadē target) tiek nosūtīts „darbība:rindas nr. tabulā”.
        row_buttons — rindas pogas (secība, produkta apskate/labošana, dzēšana); script_buttons — skripta pogas."""
        def button(action: str, label: str, cls: str, title: str = "", overlay: str = ""):
            js = f"Shiny.setInputValue({json.dumps(target)}, {json.dumps(f'{action}:{n}')}, {{priority: 'event'}})"
            return ui.tags.button(label, type="button", class_=f"btn btn-sm {cls} row-btn", onclick=js,
                                  title=title or None, **{"data-overlay": overlay or None})
        saving = "Saglabā jauno secību VM…"  # smilšu pulkstenis, līdz tabula pārzīmēta (editor.js)
        move = [button("up", "▲", "btn-outline-secondary", "Pārvietot uz augšu (tāda secība būs arī Excel failā)", saving),
                button("down", "▼", "btn-outline-secondary", "Pārvietot uz leju", saving)] if movable and idx is not None else []
        parts = ([*move, button("edit", "Apskatīt/labot produktu", "btn-outline-primary",
                                "Produkta saite, segments, produkta veids, skripts un rezultātu tabulas"),
                  button("delete", "Dzēst", "btn-outline-danger")]
                 if idx is not None else
                 [] if script.endswith("_common") else  # palīgfailu dzēš tikai no skripta daļas (pārbauda importus)
                 [button("add", "Pievienot produktu", "btn-outline-primary"),
                  button("delete_script", "Dzēst skriptu", "btn-outline-danger")])
        parts = parts if row_buttons else []
        if not script_buttons:
            return ui.div(*parts, class_="d-flex gap-1")
        if robot:  # bankas lapā traucē robotu pārbaude — likmes ievada manuāli
            parts.append(button("manual", "Ievadīt likmes", "btn-outline-warning",
                                "Ievadīt šī produkta likmes manuāli (piem., bankas lapā traucē robotu pārbaude); "
                                "statuss būs „Traucē robots”"))
        last = (button("script", SCRIPT_BUTTON, "btn-outline-secondary") if has_script else
                button("mi_site", "Ar MI testēt vietni", "btn-outline-secondary",
                       "MI pārbauda, vai lapa atveras bez robotu pārbaudes; ja atveras — piedāvā uzrakstīt skriptu"))
        return ui.div(*parts, last, class_="d-flex gap-1")

    def buttons_for(n: int, idx, script: str, movable: bool = False, **kw):
        """Pogas rindai ar statusu no saraksta: „Ievadīt likmes” — manuālām rindām un rindām ar kļūdu (pēc
        ievades statuss būs „Traucē robots”); „Ar MI testēt vietni” — rindām, kuru skripta VM vēl nav."""
        data = overview()
        table = data["table"]
        robot = idx is not None and (manual_rates.row_key(table.loc[idx]) in set(data["manual"])
                                     or table.loc[idx, "statuss"] == bank_rows.ERROR)
        return action_buttons(n, idx, script, movable, robot=robot,
                              has_script=idx is None or script in data["scripts"], **kw)

    @reactive.effect
    @reactive.event(input.row_action)
    def _row_action():
        action, _, n = input.row_action().partition(":")
        found = view()
        if found is None or not n.isdigit() or int(n) >= len(found[1]):
            return
        run_action(action, *found[1][int(n)])

    def run_action(action: str, idx, script: str):
        """Tabulas rindas pogas darbība (arī no „Skripti”)."""
        if action in ("edit", "add"):
            row_api.open(idx, script)
        elif action == "delete" and idx is not None:
            row_api.ask_delete(idx)
        elif action in ("up", "down") and idx is not None:
            row_api.move(idx, input.sheet_tab(), -1 if action == "up" else 1)
        elif action == "delete_script" and idx is None:
            ask_delete_script(f"scrapers/{script}.py")
        elif action == "manual" and idx is not None:
            manual_api.open_row(idx)
        elif action == "mi_site" and idx is not None:
            if manual_api.open_row(idx):
                site_test()
        elif action == "script":
            rel = f"scrapers/{script}.py"
            if editing() is not None and editing()["rel"] != rel:
                ui.notification_show(f"Vispirms apstiprini vai atcel {editing()['rel']} labošanu (skripta logā — "
                                     "„Apstiprināt un nosūtīt uz VM” vai „Atcelt izmaiņas”)", type="warning")
                return
            if rel != current():  # reactive.Value salīdzina objektus — vienāds teksts pārzīmētu redaktoru
                current.set(rel)
            ui.update_navset("viewer", selected=SCRIPT_TAB)

    @reactive.effect
    async def _show_script_area():
        manual = manual_api.state() is not None
        await session.send_custom_message("show_area", {"id": module.resolve_id("script_area"),
                                                        "show": bool(current() or editing() or manual)})
        # Manuālās ievades laikā skripta daļa paslēpta (MI čats paliek redzams)
        await session.send_custom_message("show_area", {"id": module.resolve_id("viewer_box"), "show": not manual})

    @render.ui
    def area_title():
        if manual_api.state() is not None:
            return ui.h5(f"Likmes manuāli — {manual_api.state()['label']}")
        rel = (editing() or {}).get("rel") or current()
        return ui.h5(ui.code(rel) if rel else "Skripts")

    @reactive.effect
    @reactive.event(input.close_script)
    def _close_script():
        if editing():
            ui.notification_show("Vispirms apstiprini vai atcel labošanu", type="warning")
        else:
            current.set(None)

    @reactive.effect
    @reactive.event(input.close_area)
    def _close_area():  # loga „×”: aizver manuālo ievadi un skriptu (labošanu vispirms jāpabeidz)
        if editing():
            ui.notification_show("Vispirms apstiprini vai atcel labošanu", type="warning")
            return
        manual_api.state.set(None)
        current.set(None)

    @reactive.effect
    def _show_script_tab():  # sākot labot (arī no MI vai „Pievienot skriptu”), parāda skriptu
        if editing():
            ui.update_navset("viewer", selected=SCRIPT_TAB)

    def selected_rel() -> str | None:
        return current()

    @reactive.calc
    def content():  # (teksts, kontrolsumma)
        ctx.refresh()
        rel = selected_rel()
        return call(vm_files.read_file, ctx.vm, rel) if rel else None

    @reactive.calc
    def log_df():
        ctx.refresh()
        rel = selected_rel()
        return call(vm_git.git_log, ctx.vm, rel) if rel else None

    @reactive.effect
    async def _show_in_editor():
        ed = editing()
        if ed:  # labošanas sākumā; content() šeit nenolasa, lai pārlāde nepārrakstītu labojumus
            text = ed.get("start", ed["original"])
            if ed["original"]:  # esošs skripts — VM versija pa kreisi, jaunā (rediģējama) pa labi
                await session.send_custom_message("cm_merge", {"id": editor_id, "original": ed["original"],
                                                               "text": text})
            else:  # jauns skripts — tikai jaunā skripta saturs
                await session.send_custom_message("cm_set", {"id": editor_id, "readOnly": False, "text": text})
            return
        data = content()
        diff_html.set("")
        await session.send_custom_message("cm_set", {"id": editor_id, "text": data[0] if data else "",
                                                     "readOnly": True})

    @render.ui
    def no_vm():
        return need_vm(ctx)

    skripti_pivot.pivot_server(input, ctx, overview, buttons_for, run_action, module.resolve_id("pivot_action"))

    @render.ui
    def rows():
        found = view()
        if found is None:
            return None
        df, refs = found
        tab = input.sheet_tab()
        movable = tab not in (bank_rows.NO_EXCEL_TAB, bank_rows.INFO_TAB)  # secība ir tikai rezultātu tabulās
        # Pogas pa kreisi; rindas numurs pogā ir rindas vieta šajā tabulā (filtrs pārlūkā to nemaina).
        # Rezultātu tabulās — tikai rindas pogas (rinda nosaka, KUR likmes nonāk); skripta pogas — cilnēs „Info”,
        # „Skripti neietekmē rezultātu tabulas” un „Skripti”
        actions = [buttons_for(n, idx, script, movable, script_buttons=not movable)
                   for n, (idx, script) in enumerate(refs)]
        # Virsraksti virs kolonnām: pa kreisi darbības ar skriptu, pa labi tas, ko skripts ir ieguvis
        right = RESULT_GROUP if movable else INFO_GROUP if tab == bank_rows.INFO_TAB else NO_EXCEL_GROUP
        groups = [(SCRIPT_GROUP, len(bank_rows.TAIL)), (right, len(df.columns) - len(bank_rows.TAIL))]
        # Likmes un summas — pa labi, kā Excel; statusa šūna iekrāsota, likmju šūnas paliek baltas
        return excel_grid.table(df, key=input.sheet_tab(), actions=actions, groups=groups,
                                numbers=bank_rows.number_columns(df), colors={"Statuss": bank_rows.STATUS_COLORS})

    @render.ui
    def script_usage():
        rel, data = selected_rel(), overview()
        if not rel or data is None:
            return ui.p("Skripts nosaka, KĀ likmes tiek nolasītas no bankas lapas.", class_="info-note")
        name = rel.removeprefix("scrapers/").removesuffix(".py")
        used = script_edit.test_rows(data["table"], name)
        if used.empty:
            where = "Šo skriptu pašlaik neizmanto neviens produkts."
        else:
            names = "; ".join(f"{r['banka'] or r['regcode']} ({r['produkts']}, {r['segments']})"
                              for _, r in used.iterrows())
            where = f"Labojums ietekmēs {len(used)} produkt{'u' if len(used) == 1 else 'us'}: {names}."
        note = ui.p("Skripts nosaka, KĀ likmes tiek nolasītas no bankas lapas. ", where, class_="info-note")
        failed = used[used["statuss"] == "kļūda"] if not used.empty else used
        if failed.empty:
            return note
        # Pēdējā VM skrāpēšanas notikuma kļūdas šī skripta rindām — lai labojot redzams, kas jānovērš
        errors = [ui.div(ui.p(f"Kļūda VM — {r['banka'] or r['regcode']} ({r['produkts']}, {r['segments']}"
                              + (f", {r['laiks']}" if r["laiks"] else "") + "):", class_="status-error mb-1"),
                         ui.div(r["kļūda"] or "kļūdas teksts nav saglabāts", class_="error-box"), class_="mb-2")
                  for _, r in failed.iterrows()]
        return ui.div(note, *errors)

    @render.ui
    def file_info():
        rel, ed = selected_rel(), editing()
        if ed:
            return ui.p("Labo: ", ui.code(ed["rel"]), " — izmaiņas nonāks VM tikai pēc testa un apstiprināšanas.",
                        class_="status-error")
        if not rel:
            return ui.p(f"Spied „{SCRIPT_BUTTON}” tabulas rindā vai „+ Pievienot skriptu”.",
                        class_="status-muted")
        data = overview()
        busy = vm_locks.other_holder(data["locks"], rel, ctx.user()) if data else ""
        if busy:  # otrs lietotājs labo — šeit tikai apskate
            return ui.div(f"{busy}. Tu vari to tikai skatīt; „Labot” būs pieejams, kad labošana būs pabeigta "
                          "(vai pēc 60 min neaktivitātes). Spied „Pārlādēt”, lai pārbaudītu.", class_="error-box")
        return ui.p("Atvērts: ", ui.code(rel), " — tikai apskatei; lai labotu, spied „Labot”.",
                    class_="status-muted")

    api = skripti_labot.edit_server(input, session, ctx, current, editing, editor_id, overview)

    @reactive.effect
    @reactive.event(input.back_to_form)
    def _back_from_script():  # jauns skripts → logs „Pievienot skriptu” ar ievadītajiem datiem
        ed = editing()
        if ed and ed.get("form"):
            api.stop()
            current.set(None)
            api.reopen_form(ed["form"])

    @reactive.effect
    @reactive.event(input.man_back)
    def _back_from_manual():  # jaunas bankas manuālā ievade → logs „Pievienot skriptu”
        st = manual_api.state()
        if st and st.get("form"):
            manual_api.state.set(None)
            api.reopen_form(st["form"])

    @reactive.effect
    @reactive.event(input.to_manual)
    def _ask_to_manual():  # skripta labošanas logā — pāreja uz manuālu likmju ievadi
        ui.modal_show(ui.modal(
            ui.p("Skripta izmaiņas netiks saglabātas, un tajā pašā logā atvērsies likmju manuāla ievade šim produktam. "
                 "MI asistents paliek blakus — tam var iedot likmju tabulas ekrānšāviņu."),
            title="Ievadīt likmes manuāli?", easy_close=True,
            footer=ui.div(ui.modal_button("Atcelt"),
                          ui.input_action_button("to_manual_ok", "Ievadīt likmes manuāli", class_="btn-warning"),
                          class_="d-flex gap-2")))

    @reactive.effect
    @reactive.event(input.to_manual_ok)
    def _to_manual():
        ui.modal_remove()
        ed = editing()
        if not ed:
            return
        try:
            choice = input.test_row()
        except SilentException:
            choice = None
        api.stop()
        current.set(None)
        manual_api.from_script(ed, choice)
    site_test = skripti_mi.chat_server(input, session, ctx, api, current, editing, manual_api)

    @render.data_frame
    def history():
        df = log_df()
        return None if df is None else render.DataGrid(df, selection_mode="rows", width="100%")

    def selected_versions() -> list[str]:
        df, sel = log_df(), history.cell_selection()
        if df is None or not sel or not sel["rows"]:
            return []
        return [df.iloc[i]["versija"] for i in sorted(sel["rows"])]  # jaunākā pirmā (git log secība)

    @reactive.effect
    @reactive.event(input.compare)
    def _compare():
        rel, versions = selected_rel(), selected_versions()
        if not rel or len(versions) not in (1, 2):
            ui.notification_show("Izvēlies vienu vai divas versijas", type="warning")
            return
        if len(versions) == 1:
            old = call(vm_git.git_show, ctx.vm, versions[0], rel)
            new, labels = (content() or ("", ""))[0], (versions[0], "pašreizējā VM")
        else:
            old = call(vm_git.git_show, ctx.vm, versions[1], rel)
            new, labels = call(vm_git.git_show, ctx.vm, versions[0], rel), (versions[1], versions[0])
        if old is not None and new is not None:
            diff_html.set(vm_git.diff_html(old, new, *labels))

    @render.ui
    def diff():
        return ui.HTML(diff_html()) if diff_html() else None

    @reactive.effect
    @reactive.event(input.restore)
    def _ask_restore():
        versions = selected_versions()
        if len(versions) != 1:
            ui.notification_show("Atjaunošanai izvēlies tieši vienu versiju", type="warning")
            return
        ui.modal_show(ui.modal(
            ui.p(f"Atjaunot {selected_rel()} versiju {versions[0]}?"),
            ui.p("Versija atvērsies labošanai blakus pašreizējai VM versijai. Uz VM tā nonāks tāpat kā labojums: "
                 "pēc „Testēt lietotnē” un „Apstiprināt un nosūtīt uz VM” (jauns commit; pašreizējā versija paliks "
                 "vēsturē).", class_="status-muted"),
            title="Atjaunot versiju",
            footer=ui.div(ui.modal_button("Atcelt"),
                          ui.input_action_button("confirm_restore", "Atjaunot", class_="btn-danger",
                                                 **{"data-overlay": "Atver versiju labošanai…"})),
        ))

    @reactive.effect
    @reactive.event(input.delete_script)
    def _ask_delete():
        rel = selected_rel()
        if not rel:
            ui.notification_show(f"Vispirms spied „{SCRIPT_BUTTON}” tabulas rindā", type="warning")
            return
        ask_delete_script(rel)

    def ask_delete_script(rel: str) -> None:
        """Dzēšanas apstiprinājums (no skripta daļas vai tabulas rindas skriptam bez rindām)."""
        if editing():
            ui.notification_show("Vispirms apstiprini vai atcel labošanu", type="warning")
            return
        name = rel.removeprefix("scrapers/")
        problem = call(vm_files.delete_problem, ctx.vm, name.removesuffix(".py"))
        if problem is None:
            return
        if problem:
            ui.notification_show(f"Nevar dzēst: {problem}", type="error", duration=12)
            return
        found = call(vm_files.script_rows, ctx.vm, name.removesuffix(".py"))
        if found is None:
            return
        rows_used, banks_checksum = found
        script_now = call(vm_files.read_file, ctx.vm, rel)  # kontrolsumma: skripts nedrīkst mainīties līdz dzēšanai
        if script_now is None:
            return
        delete_banks.set(banks_checksum)
        delete_target.set({"rel": rel, "checksum": script_now[1]})
        row_list = (ui.div(ui.strong("Tiks dzēsti arī šie produkti (tabulā augšā):"),
                           ui.tags.ul(*[ui.tags.li(f"{r['url']} ({r['segments']}, {r['produkts']})")
                                        for _, r in rows_used.iterrows()]))
                    if not rows_used.empty else ui.p("Produktu, kas izmanto šo skriptu, nav.", class_="status-muted"))
        ui.modal_show(ui.modal(
            ui.p(f"Dzēst skriptu {name} no VM? Tiks izveidots viens commit, un tiks nosūtīta rezerves kopija. "
                 "Skripta saturs paliks VM Git vēsturē un rezerves kopijas vēsturē."),
            row_list,
            ui.input_text("delete_reason", "Iemesls (commit aprakstam)", width="100%",
                          placeholder="piem., banka vairs netiek skrāpēta"),
            title="Dzēst skriptu",
            footer=ui.div(ui.modal_button("Atcelt"),
                          ui.input_action_button("confirm_delete", "Dzēst", class_="btn-danger",
                                                 **{"data-overlay": "Dzēš skriptu no VM…"})),
        ))

    @reactive.effect
    @reactive.event(input.confirm_delete)
    def _delete():
        target = delete_target()
        if not target:
            ui.modal_remove()
            return
        rel = target["rel"]
        name = rel.removeprefix("scrapers/")
        reason = input.delete_reason().strip()
        result = locked_call(ctx, [rel, vm_locks.BANKS_OBJECT], vm_files.delete_script, ctx.vm, rel, target["checksum"],
                             delete_banks(), ctx.user(),
                      f"{name}: dzēsts skripts un tā produkti (banks.csv)" + (f" ({reason})" if reason else ""))
        ui.modal_remove()
        if result:
            ui.notification_show(f"{name} dzēsts no VM" + (f" (commit {result.commit})" if result.commit else ""),
                                 type="message")
            show_backup(result.backup)
            if current() == rel:
                current.set(None)
            delete_target.set(None)
            ctx.bump()

    @reactive.effect
    @reactive.event(input.confirm_restore)
    def _restore():
        ui.modal_remove()
        rel, versions = selected_rel(), selected_versions()
        if not rel or len(versions) != 1:
            return
        old = call(vm_git.git_show, ctx.vm, versions[0], rel)
        if old is None:
            return
        # Vecā versija iet to pašu ceļu kā labojums: redaktori blakus → „Testēt lietotnē” → „Apstiprināt…”
        try:
            api.open_existing(rel, start_text=old, restored=versions[0])
        except (ValueError, VMError, OSError) as e:
            ui.notification_show(str(e), type="warning")
