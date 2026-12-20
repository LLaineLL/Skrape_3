"""Sadaļas „Veikt izmaiņas” cilne „Rezultātu tabulas”: rezultātu tabulas (Excel faila lapas) (config/excel_lapas.csv) — pievienošana, labošana,
dzēšana un secība (30.). Lapa „Info” aizpildās automātiski un vienmēr ir pēdējā.

Izkārtojums kā sadaļā „Veikt izmaiņas” → „Banku produkti”: tabula ar pogām katras rindas sākumā (▲, ▼, Labot, Dzēst),
lapas pievienošana un labošana — uznirstošā logā. Lapas pārdēvēšana vai dzēšana maina arī banku
saraksta rindas (kolonna "lapas") — tajā pašā commit.
"""
import json

from shiny import module, reactive, render, ui
from shiny.types import SilentException

import script_edit
import sheet_edit
import vm_files
from runner.export import sheet_header
from scrapers.models import PRODUCT_DEPOSIT, PRODUCTS
import vm_locks
from sync.vm import VMError
from .common import Ctx, EditLock, call, loading, need_vm, show_backup


@module.ui
def tab_ui():
    return ui.card(
        ui.card_header("Rezultātu tabulas"),
        ui.output_ui("no_vm"),
        ui.p("Katra rezultātu tabula ir viena Excel faila lapa.", class_="info-note"),
        ui.div(ui.input_action_button("new_sheet", "+ Pievienot rezultātu tabulu", class_="btn-primary"),
               ui.input_action_button("reload", "Pārlādēt", class_="btn-outline-secondary",
                                      title="Nolasīt no VM no jauna visas „Veikt izmaiņas” cilnes", **{"data-overlay": "Pārlādē datus no VM…"}),
               class_="d-flex gap-2 mb-2"),
        ui.output_ui("load_error"),
        ui.output_ui("lock_banner"),
        loading("Ielādē rezultātu tabulas no VM…", module.resolve_id("sheets")),
        ui.div(ui.output_data_frame("sheets"), class_="excel-grid"),
    )


@module.server
def tab_server(input, output, session, ctx: Ctx):
    action_id = module.resolve_id("sheet_action")
    target = reactive.Value(None)      # logā atvērtā lapa: {"idx": nr. vai None jaunai, "base": sākuma vērtības}
    delete_idx = reactive.Value(None)  # lapa, kuras dzēšanu apstiprina

    @reactive.calc
    def data():
        """Lapu saraksts un banku saraksts ar kontrolsummām (abi vajadzīgi pārdēvēšanai un dzēšanai)."""
        ctx.refresh()  # „Pārlādēt” un katra saglabāšana VM to palielina — atjaunojas visas cilnes
        if not ctx.vm:
            return None
        banks = call(vm_files.read_banks_file, ctx.vm)
        if banks is None:
            return None
        try:
            sheets, sheets_sum = vm_files.read_sheets(ctx.vm)
            error = ""
        except (ValueError, VMError, OSError) as e:
            sheets, sheets_sum, error = [], "", str(e)
        return {"sheets": sheets, "sum": sheets_sum, "error": error, "locks": call(vm_locks.list_locks, ctx.vm) or {},
                "banks": script_edit.read_banks(banks[0]), "banks_text": banks}

    @reactive.effect
    @reactive.event(input.reload)
    def _reload():  # „Pārlādēt” — arī cilnes „Skripti” un „Banku produkti”
        ctx.bump()
        ui.notification_show("Dati pārlādēti no VM", type="message", duration=3)

    # ---------- Tabula ar pogām rindā ----------

    def action_buttons(n: int, last: int):
        def button(action: str, label: str, cls: str, title: str = "", disabled: bool = False):
            js = f"Shiny.setInputValue({json.dumps(action_id)}, {json.dumps(f'{action}:{n}')}, {{priority: 'event'}})"
            return ui.tags.button(label, type="button", class_=f"btn btn-sm {cls} row-btn", onclick=js,
                                  title=title or None, disabled=disabled or None,
                                  **{"data-overlay": "Saglabā jauno secību VM…" if action in ("up", "down") else None})
        return ui.div(button("up", "▲", "btn-outline-secondary", "Uz augšu", n == 0),
                      button("down", "▼", "btn-outline-secondary", "Uz leju", n == last),
                      button("edit", "Labot", "btn-outline-primary"),
                      button("delete", "Dzēst", "btn-outline-danger"), class_="d-flex gap-1")

    @render.data_frame
    def sheets():
        d = data()
        if d is None:
            return None
        df = sheet_edit.sheets_table(d["sheets"], d["banks"])
        info = len(df) - 1
        last = len(d["sheets"]) - 1
        # Pogas pa kreisi, kā sadaļā „Veikt izmaiņas” → „Banku produkti”
        df.insert(0, "Darbības", [action_buttons(n, last) if n < info else "" for n in range(len(df))])
        styles = [{"cols": [1, 5], "style": {"text-align": "right"}},  # Nr. un Rindas
                  {"rows": [info], "style": {"color": "#777", "font-style": "italic"}}]
        return render.DataGrid(df, selection_mode="none", width="100%", styles=styles)

    @reactive.effect
    @reactive.event(input.sheet_action)
    def _sheet_action():
        action, _, n = input.sheet_action().partition(":")
        d = usable()
        if d is None or not n.isdigit() or int(n) >= len(d["sheets"]):
            return
        idx = int(n)
        if action == "edit":
            s = d["sheets"][idx]
            open_modal(idx, {"title": s.title, "kind": s.kind, "terms": ";".join(map(str, s.terms))})
        elif action in ("up", "down"):
            move(d, idx, -1 if action == "up" else 1)
        elif action == "delete":
            ask_delete(d, idx)

    @render.ui
    def no_vm():
        return need_vm(ctx)

    @render.ui
    def load_error():
        d = data()
        return ui.div(d["error"], class_="error-box mb-2") if d and d["error"] else None

    @render.ui
    def lock_banner():
        d = data()
        other = vm_locks.other_holder(d["locks"], vm_locks.SHEETS_OBJECT, ctx.user()) if d else ""
        return ui.div(f"{other}. Saglabāt nevarēs, kamēr labošana nav pabeigta.", class_="error-box mb-2") if other else None

    # ---------- Logs: pievienot / labot ----------

    def sheet_modal(idx: int | None, v: dict):
        title = "Jauna rezultātu tabula" if idx is None else f"{idx + 1}. tabula „{v['title']}”"
        buttons = ([ui.input_action_button("add", "Pievienot tabulu un saglabāt VM", class_="btn-primary busy-btn",
                                           **{"data-busy": "Saglabā…"})] if idx is None else
                   [ui.input_action_button("delete_open", "Dzēst tabulu", class_="btn-outline-danger me-auto"),
                    ui.input_action_button("save", "Saglabāt VM", class_="btn-primary busy-btn",
                                           **{"data-busy": "Saglabā…"})])
        return ui.modal(
            ui.layout_columns(
                ui.input_text("title", "Tabulas nosaukums (Excel lapa, līdz 31 zīmei)", value=v["title"]),
                ui.input_select("kind", "Veids", choices={p: p for p in PRODUCTS}, selected=v["kind"]),
                ui.input_text("terms", "Termiņu kolonnas, mēn. (noguldījumiem)", value=v["terms"],
                              placeholder="1;3;6;12"),
                col_widths={"sm": [12, 4, 8], "lg": [5, 2, 5]}, class_="form-grid"),
            ui.output_ui("columns_preview"),
            ui.output_ui("lock_note"),
            ui.input_text("note", "Komentārs commit aprakstam (neobligāts)", width="100%"),
            title=title, size="l", easy_close=False,
            footer=ui.div(*buttons, ui.input_action_button("close_modal", "Aizvērt", class_="btn-outline-secondary"),
                          class_="d-flex gap-2 w-100"))

    def open_modal(idx: int | None, values: dict) -> None:
        target.set({"idx": idx, "base": values})
        ui.modal_show(sheet_modal(idx, values))

    def close_modal() -> None:
        target.set(None)
        ui.modal_remove()

    @reactive.effect
    @reactive.event(input.new_sheet)
    def _new_sheet():
        if usable() is not None:
            open_modal(None, {"title": "", "kind": PRODUCTS[0], "terms": ""})

    @reactive.effect
    @reactive.event(input.close_modal)
    def _close():
        close_modal()

    edit_lock = EditLock(ctx, vm_locks.SHEETS_OBJECT)

    @reactive.effect
    def _lock_when_changed():  # kamēr logā ir nesaglabātas izmaiņas, otrs lietotājs lapas labot nevar
        t = target()
        changed = False
        if t is not None:
            try:
                title, kind, terms = input.title().strip(), input.kind(), input.terms().replace(" ", "")
            except SilentException:  # logs vēl nav parādīts
                title = None
            base = t["base"]
            if title is not None:
                changed = (title, kind) != (base["title"], base["kind"]) or (
                    kind == PRODUCT_DEPOSIT and terms != base["terms"])
        edit_lock.update(changed)

    @render.ui
    def lock_note():
        d = data()
        other = vm_locks.other_holder(d["locks"], vm_locks.SHEETS_OBJECT, ctx.user()) if d else ""
        busy = edit_lock.problem() or (f"{other}. Saglabāt nevarēs, kamēr labošana nav pabeigta" if other else "")
        return ui.div(busy, class_="error-box my-2") if busy else None

    def form() -> sheet_edit.SheetDef:
        return sheet_edit.form_sheet(input.title(), input.kind(), input.terms())

    @render.ui
    def columns_preview():
        try:
            s = form()
        except ValueError as e:
            return ui.div(str(e), class_="status-error small my-2")
        note = "" if s.kind == PRODUCT_DEPOSIT else " (termiņi krājkontu tabulai netiek izmantoti)"
        return ui.div(ui.strong("Kolonnas Excel failā: "), " | ".join(sheet_header(s)), note,
                      class_="preview-box my-2")

    # ---------- Saglabāšana VM ----------

    def send(new_sheets: list, message: str, new_banks=None) -> bool:
        """Pārbauda sarakstu un nosūta uz VM (lapas un, ja mainītas, banku saraksts — vienā commit)."""
        d = data()
        try:
            new_sheets = sheet_edit.checked(new_sheets)
        except ValueError as e:
            ui.notification_show(f"Nevar saglabāt: {e}", type="error", duration=12)
            return False
        files = {vm_files.SHEETS_PATH: (sheet_edit.sheets_csv(new_sheets), d["sum"])}
        if new_banks is not None:
            files[vm_files.BANKS_FILE] = (script_edit.banks_text(new_banks), d["banks_text"][1])
        result = call(vm_files.save_files, ctx.vm, files, ctx.user(), message)
        if not result:
            return False
        ui.notification_show("Rezultātu tabulas saglabātas VM" + (f" (commit {result.commit})" if result.commit
                                                            else " (izmaiņu nebija)"), type="message")
        show_backup(result.backup)
        return True

    def usable() -> dict | None:
        d = data()
        if d is None or d["error"]:
            ui.notification_show("Rezultātu tabulu saraksts nav nolasīts", type="error")
            return None
        return d

    def note() -> str:
        try:
            return input.note()
        except SilentException:
            return ""

    def form_or_warn() -> sheet_edit.SheetDef | None:
        try:
            return form()
        except ValueError as e:
            ui.notification_show(f"Nepareizs lauks — {e}", type="error", duration=10)
            return None

    @reactive.effect
    @reactive.event(input.save)
    def _save():
        d, t = usable(), target()
        if d is None or t is None or t["idx"] is None or t["idx"] >= len(d["sheets"]):
            return
        idx = t["idx"]
        new = form_or_warn()
        if new is None:
            return
        old = d["sheets"][idx]
        if new == old:
            ui.notification_show("Nav izmaiņu, ko saglabāt", type="warning")
            return
        problem = sheet_edit.kind_problem(d["banks"], old.title, new.kind) if new.kind != old.kind else ""
        if problem:
            ui.notification_show(f"Nevar saglabāt: {problem}", type="error", duration=12)
            return
        new_banks, rows = None, 0
        if new.title != old.title:  # rindas seko lapai jaunajā nosaukumā
            rows = len(sheet_edit.sheet_rows(d["banks"], old.title))
            new_banks = sheet_edit.rename_in_banks(d["banks"], old.title, new.title) if rows else None
        new_sheets = list(d["sheets"])
        new_sheets[idx] = new
        if send(new_sheets, sheet_edit.change_message(old, new, note(), rows), new_banks):
            close_modal()
            ctx.bump()

    @reactive.effect
    @reactive.event(input.add)
    def _add():
        d = usable()
        if d is None:
            return
        new = form_or_warn()
        if new is not None and send(d["sheets"] + [new], sheet_edit.change_message(None, new, note())):
            close_modal()
            ctx.bump()

    def move(d: dict, idx: int, step: int) -> None:
        try:
            new_sheets = sheet_edit.move(d["sheets"], idx, step)
        except ValueError as e:
            ui.notification_show(str(e), type="warning")
            return
        where = "uz augšu" if step < 0 else "uz leju"
        message = f"{sheet_edit.SHEETS_FILE}: lapa „{d['sheets'][idx].title}” pārvietota {where} ({idx + step + 1}. vieta)"
        if send(new_sheets, message):
            ctx.bump()

    # ---------- Dzēšana ----------

    @reactive.effect
    @reactive.event(input.delete_open)
    def _delete_from_modal():
        d, t = usable(), target()
        if d is not None and t is not None and t["idx"] is not None and t["idx"] < len(d["sheets"]):
            ask_delete(d, t["idx"])

    def ask_delete(d: dict, idx: int) -> None:
        target.set(None)  # rediģēšanas logs (ja bija) aizveras — tā izmaiņas netiek saglabātas
        delete_idx.set(idx)
        title = d["sheets"][idx].title
        used = sheet_edit.sheet_rows(d["banks"], title)
        rows = (ui.div(ui.strong("Šiem produktiem tabula tiks noņemta (produkti un skripti paliek):"),
                       ui.tags.ul(*[ui.tags.li(f"{r['regcode']} — {r['url']} ({r['segments']}, {r['produkts']})")
                                    for _, r in used.iterrows()]))
                if not used.empty else ui.p("Tabulai nav piesaistītu produktu.", class_="status-muted"))
        ui.modal_show(ui.modal(
            ui.p(f"Dzēst tabulu „{title}” (Excel faila lapu)? Tiks izveidots viens commit VM; tabula paliks Git vēsturē."),
            rows,
            ui.input_text("delete_note", "Iemesls (commit aprakstam, neobligāts)", width="100%"),
            title="Dzēst tabulu",
            footer=ui.div(ui.modal_button("Atcelt"),
                          ui.input_action_button("confirm_delete", "Dzēst", class_="btn-danger",
                                                 **{"data-overlay": "Dzēš tabulu no VM…"}))))

    @reactive.effect
    @reactive.event(input.confirm_delete)
    def _delete():
        ui.modal_remove()
        d, idx = usable(), delete_idx()
        if d is None or idx is None or idx >= len(d["sheets"]):
            return
        old = d["sheets"][idx]
        rows = len(sheet_edit.sheet_rows(d["banks"], old.title))
        new_banks = sheet_edit.remove_from_banks(d["banks"], old.title) if rows else None
        new_sheets = [s for n, s in enumerate(d["sheets"]) if n != idx]
        if send(new_sheets, sheet_edit.change_message(old, None, input.delete_note(), rows), new_banks):
            delete_idx.set(None)
            ctx.bump()
