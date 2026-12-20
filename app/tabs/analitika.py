"""Cilne „Analītika” (16.): tikai izveidotie Excel faili (rezultātu tabulas).

Augšā — rezultātu tabulas kā Excel failā; likme gaiši sarkana, ja tā mainījusies pret salīdzināmo failu
(pēc noklusējuma — iepriekšējo). Zemāk — MI veidoti grafiki un tabulas (analitika_mi.py) un čats.
"""
import json
import zipfile

from shiny import module, reactive, render, ui
from shiny.types import SilentException

import analytics
import excel_data
from . import analitika_mi
from .common import Ctx, call, loading, need_vm

NO_COMPARE = "-"


@module.ui
def tab_ui():
    results = ui.card(
        ui.card_header("Rezultātu tabulas — tikai no izveidotajiem Excel failiem"),
        ui.output_ui("no_vm"),
        ui.div(ui.input_select("file", "Excel fails", choices=[], width="14rem"),
               ui.input_select("compare", "Salīdzināt ar", choices=[], width="14rem"),
               ui.input_action_button("reload", "Pārlādēt", class_="btn-outline-secondary btn-sm"),
               class_="d-flex gap-3 align-items-end flex-wrap toolbar"),
        ui.output_ui("legend"),
        ui.div(ui.output_ui("sheet_tabs"), class_="sheet-tabs"),
        # tabula vispirms ir tukša, līdz pārlūks iestata faila izvēli; ja Excel failu nav — paskaidrojums no_vm
        loading("Ielādē rezultātu tabulas no Excel failiem…", module.resolve_id("table"),
                module.resolve_id("no_vm"), wait_for_content=True),
        ui.output_ui("table"),
        ui.output_ui("changes_list"))
    ai_items = ui.card(
        ui.card_header(ui.div("MI izveidotie grafiki un tabulas",
                              ui.input_action_button("clear_items", "Notīrīt visu",
                                                     class_="btn-outline-secondary btn-sm"),
                              class_="d-flex justify-content-between align-items-center")),
        ui.output_ui("items_view"))
    return ui.div(results, ui.layout_columns(ai_items, analitika_mi.chat_card(), col_widths=[7, 5]))


@module.server
def tab_server(input, output, session, ctx: Ctx):
    items = reactive.Value([])  # MI kartītes: {"id", "title", "html", "summary"}
    remove_id = module.resolve_id("remove_item")

    @reactive.calc
    def results():
        ctx.refresh()
        input.reload()
        if not ctx.vm or not ctx.opened("analitika"):  # Excel failus lasa, kad cilni atver
            return None
        try:
            return call(excel_data.load_results, ctx.vm)
        except (zipfile.BadZipFile, ValueError, KeyError) as e:  # bojāts Excel fails — paziņojums, ne kļūda
            ui.notification_show(f"Excel failu neizdevās nolasīt: {e}", type="error", duration=12)
            return None

    @reactive.effect
    def _file_choices():
        data = results()
        if data is None:
            return
        names = excel_data.files(data)
        ui.update_select("file", choices={n: excel_data.file_date(n) for n in names},
                         selected=names[0] if names else None)

    @reactive.effect
    def _compare_choices():  # pēc noklusējuma — iepriekšējais fails pirms izvēlētā
        data, name = results(), input.file()
        if data is None or not name:
            return
        names = excel_data.files(data)
        older = names[names.index(name) + 1:] if name in names else []
        choices = {NO_COMPARE: "nesalīdzināt"} | {n: excel_data.file_date(n) for n in names if n != name}
        ui.update_select("compare", choices=choices, selected=older[0] if older else NO_COMPARE)

    @render.ui
    def no_vm():
        missing = need_vm(ctx)
        if missing:
            return missing
        data = results()
        if data is not None and data.empty:
            return ui.p("VM vēl nav neviena Excel faila. Tas tiek izveidots pēc veiksmīgas visu banku skrāpēšanas.",
                        class_="status-muted")
        return None

    def compare_to() -> str | None:
        value = input.compare()
        return None if not value or value == NO_COMPARE else value

    @render.ui
    def legend():
        if not input.file():
            return None
        other = compare_to()
        if not other:
            return ui.p("Izmaiņas netiek iekrāsotas (izvēlēts „nesalīdzināt”).", class_="status-muted small")
        return ui.p(ui.span("gaiši sarkans", class_="legend-changed"),
                    f" — likme mainījusies vai jauna pret {excel_data.file_date(other)} (virs šūnas — iepriekšējā "
                    "vērtība).", class_="small mb-1")

    @render.ui
    def sheet_tabs():
        data, name = results(), input.file()
        if data is None or not name:
            return None
        titles = excel_data.sheets(data, name)
        if not titles:
            return None
        with reactive.isolate():
            try:
                chosen = input.sheet_tab()
            except SilentException:
                chosen = None
        return ui.navset_tab(*[ui.nav_panel(t, value=t) for t in titles], id="sheet_tab",
                             selected=chosen if chosen in titles else titles[0])

    def current():
        """(dati, fails, lapa) vai None."""
        data, name = results(), input.file()
        try:
            sheet = input.sheet_tab()
        except SilentException:
            return None
        if data is None or not name or sheet not in excel_data.sheets(data, name):
            return None
        return data, name, sheet

    @render.ui
    def table():
        found = current()
        if found is None:
            return None
        data, name, sheet = found
        changed = excel_data.compare(data, name, compare_to(), sheet)
        return ui.HTML(analytics.table_html(excel_data.wide(data, name, sheet), changed))

    @render.ui
    def changes_list():
        found = current()
        if found is None or not compare_to():
            return None
        changed = excel_data.compare(*found[:2], compare_to(), found[2])
        if changed.empty:
            return ui.p("Šajā tabulā izmaiņu nav.", class_="status-ok small")
        return ui.p(ui.strong(f"Izmaiņas ({len(changed)}): "), analytics.changes_text(changed), class_="small")

    # ---------- MI kartītes ----------

    @render.ui
    def items_view():
        shown = items()
        if not shown:
            return ui.p("Te parādīsies MI izveidotie grafiki un tabulas. Spied „Izveidot analītiku ar MI” vai "
                        "pajautā čatā.", class_="status-muted")
        cards = []
        for item in reversed(shown):  # jaunākā augšā
            js = f"Shiny.setInputValue({json.dumps(remove_id)}, {item['id']}, {{priority: 'event'}})"
            cards.append(ui.div(
                ui.div(ui.strong(item["title"]),
                       ui.tags.button("Noņemt", type="button", class_="btn btn-sm btn-outline-secondary", onclick=js),
                       class_="d-flex justify-content-between align-items-center mb-1"),
                ui.HTML(item["html"]), class_="ai-item"))
        return ui.div(*cards)

    @reactive.effect
    @reactive.event(input.remove_item)
    def _remove():
        items.set([i for i in items() if i["id"] != input.remove_item()])

    @reactive.effect
    @reactive.event(input.clear_items)
    def _clear():
        items.set([])

    analitika_mi.chat_server(input, session, ctx, items)
