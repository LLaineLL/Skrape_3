"""Cilne „Skripti”: saraksts ar statusu, saturs redaktorā, Git vēsture, salīdzinājums, atjaunošana (27.).

Labošana ar roku, tests un jauns skripts — modulī skripti_labot.py (17., 28., 29.).
"""
from shiny import module, reactive, render, ui

import vm_data
import vm_files
import vm_git
from . import skripti_labot, skripti_mi
from .common import Ctx, call, need_vm, show_backup


@module.ui
def tab_ui():
    viewer = ui.navset_card_underline(
        ui.nav_panel("Saturs", ui.output_ui("file_info"), skripti_labot.edit_buttons(),
                     ui.div(id=module.resolve_id("editor"), class_="code-editor"),
                     ui.output_ui("edit_panel")),
        ui.nav_panel("Vēsture",
                     ui.p("Izvēlies vienu versiju (salīdzināt ar pašreizējo vai atjaunot) vai divas versijas "
                          "(salīdzināt savā starpā).", class_="status-muted"),
                     ui.output_data_frame("history"),
                     ui.div(ui.input_action_button("compare", "Salīdzināt", class_="btn-outline-primary"),
                            ui.input_action_button("restore", "Atjaunot šo versiju", class_="btn-outline-danger"),
                            class_="d-flex gap-2 my-2"),
                     ui.output_ui("diff")),
        id="viewer",
    )
    main = ui.layout_columns(
        ui.card(ui.card_header("Banku skripti VM"), ui.output_ui("no_vm"),
                ui.input_action_button("reload", "Pārlādēt", class_="btn-outline-secondary btn-sm"),
                ui.output_data_frame("scripts")),
        viewer,
        col_widths=[4, 8],
    )
    return ui.layout_sidebar(skripti_mi.chat_sidebar(), main, fillable=False)


@module.server
def tab_server(input, output, session, ctx: Ctx):
    editor_id = module.resolve_id("editor")
    diff_html = reactive.Value("")
    current = reactive.Value(None)  # izvēlētais skripts paliek izvēlēts arī pēc saraksta pārlādes
    editing = reactive.Value(None)  # labošanas stāvoklis (sk. skripti_labot.edit_server)

    @reactive.calc
    def overview():
        ctx.refresh()
        input.reload()
        if not ctx.vm:
            return None
        names = call(vm_files.bank_scripts, ctx.vm)
        status = call(vm_data.latest_status, ctx.vm)
        return None if names is None or status is None else vm_files.scripts_overview(names, status)

    @reactive.effect
    def _remember_selection():
        df, sel = overview(), scripts.cell_selection()
        if df is None or not sel or not sel["rows"]:
            return
        rel = f"scrapers/{df.iloc[sel['rows'][0]]['skripts']}"
        with reactive.isolate():
            busy = editing() is not None and rel != current()
        if busy:  # labošanas laikā citu skriptu neatver
            ui.notification_show(f"Vispirms apstiprini vai atcel {current()} labošanu", type="warning")
            return
        current.set(rel)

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
            await session.send_custom_message("cm_set", {"id": editor_id, "readOnly": False,
                                                         "text": ed.get("start", ed["original"])})
            return
        data = content()
        diff_html.set("")
        await session.send_custom_message("cm_set", {"id": editor_id, "text": data[0] if data else "",
                                                     "readOnly": True})

    @render.ui
    def no_vm():
        return need_vm(ctx)

    @render.data_frame
    def scripts():
        df = overview()
        if df is None:
            return None
        errors = [i for i, s in enumerate(df["statuss"]) if s == "kļūda"]
        styles = [{"rows": errors, "style": {"background-color": "#fdecea"}}] if errors else None
        return render.DataGrid(df, selection_mode="row", width="100%", styles=styles)

    @render.ui
    def file_info():
        rel, ed = selected_rel(), editing()
        if ed:
            return ui.p("Labo: ", ui.code(ed["rel"]), " — izmaiņas nonāks VM tikai pēc testa un apstiprināšanas.",
                        class_="status-error")
        if not rel:
            return ui.p("Izvēlies skriptu sarakstā vai spied „Jauns skripts”.", class_="status-muted")
        return ui.p("Atvērts: ", ui.code(rel), " — tikai apskatei; lai labotu, spied „Labot”.",
                    class_="status-muted")

    api = skripti_labot.edit_server(input, session, ctx, current, editing, editor_id)
    skripti_mi.chat_server(input, session, ctx, api, current, editing)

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
            ui.p(f"Atjaunot {selected_rel()} versiju {versions[0]}? VM tiks izveidots jauns commit; "
                 "pašreizējā versija paliks vēsturē."),
            title="Atjaunot versiju",
            footer=ui.div(ui.modal_button("Atcelt"),
                          ui.input_action_button("confirm_restore", "Atjaunot", class_="btn-danger")),
        ))

    @reactive.effect
    @reactive.event(input.confirm_restore)
    def _restore():
        ui.modal_remove()
        rel, versions, now = selected_rel(), selected_versions(), content()
        if not rel or len(versions) != 1 or now is None:
            return
        old = call(vm_git.git_show, ctx.vm, versions[0], rel)
        if old is None:
            return
        name = rel.removeprefix("scrapers/")
        result = call(vm_files.save_files, ctx.vm, {rel: (old, now[1])}, ctx.user(),
                      f"{name}: atjaunota versija {versions[0]}")
        if result:
            ui.notification_show(f"{name}: versija {versions[0]} atjaunota", type="message")
            show_backup(result.backup)
            ctx.bump()
