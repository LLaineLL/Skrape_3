"""Cilne „Excel lapas”: rezultāta Excel faila lapas (config/excel_lapas.csv) — pievienošana, labošana,
dzēšana un secība (30.). Lapa „Info” aizpildās automātiski un vienmēr ir pēdējā.

Lapas pārdēvēšana vai dzēšana maina arī banku saraksta rindas (kolonna "lapas") — tajā pašā commit.
"""
from shiny import module, reactive, render, ui

import script_edit
import sheet_edit
import vm_files
from runner.export import sheet_header
from runner.sheets import INFO_TITLE
from scrapers.models import PRODUCT_DEPOSIT, PRODUCTS
import vm_locks
from sync.vm import VMError
from .common import Ctx, EditLock, call, need_vm, show_backup


@module.ui
def tab_ui():
    form = ui.div(
        ui.output_ui("form_title"),
        ui.input_text("title", "Lapas nosaukums (līdz 31 zīmei)", width="100%"),
        ui.layout_columns(
            ui.input_select("kind", "Veids", choices={p: p for p in PRODUCTS}),
            ui.input_text("terms", "Termiņu kolonnas, mēn. (noguldījumu lapām)", placeholder="1;3;6;12",
                          width="100%"),
            col_widths=[4, 8]),
        ui.output_ui("columns_preview"),
        ui.output_ui("lock_note"),
        ui.input_text("note", "Komentārs commit aprakstam (neobligāts)", width="100%"),
        ui.div(ui.input_action_button("save", "Saglabāt lapu VM", class_="btn-primary"),
               ui.input_action_button("add", "Pievienot kā jaunu lapu", class_="btn-outline-primary"),
               class_="d-flex gap-2 flex-wrap"),
        ui.div(ui.input_action_button("up", "▲ Uz augšu", class_="btn-outline-secondary btn-sm"),
               ui.input_action_button("down", "▼ Uz leju", class_="btn-outline-secondary btn-sm"),
               ui.input_action_button("delete", "Dzēst lapu", class_="btn-outline-danger btn-sm"),
               class_="d-flex gap-2 mt-2"))
    return ui.card(
        ui.card_header("Rezultāta Excel faila lapas"),
        ui.output_ui("no_vm"),
        ui.p("Lapas Excel failā ir šajā secībā; pēdējā vienmēr ir automātiskā lapa „Info”. Krājkontu lapas kolonnas: "
             "KREDITIESTADE | Nosaukums | Procentu likme; noguldījumu lapās — KREDITIESTADE un termiņu kolonnas. "
             "Kurās lapās ir katra banka, izvēlas cilnē „Darbības ar skriptiem” → „Rinda un Excel”.",
             class_="info-note"),
        ui.div(ui.input_action_button("reload", "Pārlādēt", class_="btn-outline-secondary btn-sm"), class_="mb-2"),
        ui.output_ui("load_error"),
        ui.layout_columns(ui.div(ui.output_data_frame("sheets"), class_="excel-grid"), form, col_widths=[7, 5]),
    )


@module.server
def tab_server(input, output, session, ctx: Ctx):
    chosen = reactive.Value(None)    # izvēlētās lapas nr. sarakstā (None — nav vai „Info”)
    info_chosen = reactive.Value(False)

    @reactive.calc
    def data():
        """Lapu saraksts un banku saraksts ar kontrolsummām (abi vajadzīgi pārdēvēšanai un dzēšanai)."""
        ctx.refresh()
        input.reload()
        if not ctx.vm:
            return None
        banks = call(vm_files.read_banks_file, ctx.vm)
        if banks is None:
            return None
        try:
            sheets, sheets_sum = vm_files.read_sheets(ctx.vm)
            error = ""
        except ValueError as e:
            sheets, sheets_sum, error = [], "", str(e)
        except (VMError, OSError) as e:
            sheets, sheets_sum, error = [], "", str(e)
        return {"sheets": sheets, "sum": sheets_sum, "error": error, "locks": call(vm_locks.list_locks, ctx.vm) or {},
                "banks": script_edit.read_banks(banks[0]), "banks_text": banks}

    edit_lock = EditLock(ctx, vm_locks.SHEETS_OBJECT)

    @reactive.effect
    def _lock_when_changed():  # kamēr formā ir nesaglabātas izmaiņas, otrs lietotājs lapas labot nevar
        d, idx = data(), picked()
        title, kind, terms = input.title().strip(), input.kind(), input.terms().replace(" ", "")
        if d is None:
            return
        if idx is None:
            changed = bool(title)
        else:
            s = d["sheets"][idx]
            changed = (title, kind) != (s.title, s.kind) or (
                kind == PRODUCT_DEPOSIT and terms != ";".join(map(str, s.terms)))
        edit_lock.update(changed)

    @render.ui
    def lock_note():
        d = data()
        other = vm_locks.other_holder(d["locks"], vm_locks.SHEETS_OBJECT, ctx.user()) if d else ""
        busy = edit_lock.problem() or (f"{other}. Saglabāt nevarēs, kamēr labošana nav pabeigta" if other else "")
        return ui.div(busy, class_="error-box my-2") if busy else None

    @render.ui
    def no_vm():
        return need_vm(ctx)

    @render.ui
    def load_error():
        d = data()
        return ui.div(d["error"], class_="error-box mb-2") if d and d["error"] else None

    @render.data_frame
    def sheets():
        d = data()
        if d is None:
            return None
        df = sheet_edit.sheets_table(d["sheets"], d["banks"])
        info = len(df) - 1
        styles = [{"cols": [0, 4], "style": {"text-align": "right"}},
                  {"rows": [info], "style": {"color": "#777", "font-style": "italic"}}]
        idx = chosen()  # pēc saglabāšanas tabula tiek pārzīmēta — izvēlētā lapa paliek iekrāsota
        if idx is not None and idx < info:
            styles.append({"rows": [idx], "style": {"background-color": "#e2efda", "font-weight": "600"}})
        return render.DataGrid(df, selection_mode="row", width="100%", styles=styles)

    @reactive.effect
    def _select():
        d, sel = data(), sheets.cell_selection()
        if not d or not sel or not sel["rows"]:  # tabula pārzīmēta — izvēle paliek
            return
        idx = sel["rows"][0]
        info_chosen.set(idx == len(d["sheets"]))
        idx = idx if idx < len(d["sheets"]) else None
        with reactive.isolate():
            if idx == chosen():
                return
        chosen.set(idx)
        if idx is not None:  # forma — izvēlētās lapas vērtības
            s = d["sheets"][idx]
            ui.update_text("title", value=s.title)
            ui.update_select("kind", selected=s.kind)
            ui.update_text("terms", value=";".join(map(str, s.terms)))

    def picked() -> int | None:
        """Izvēlētā lapa, ja tā joprojām ir sarakstā (cits lietotājs varēja to dzēst)."""
        d, idx = data(), chosen()
        return idx if d and idx is not None and idx < len(d["sheets"]) else None

    @render.ui
    def form_title():
        d, idx = data(), picked()
        if d and idx is not None:
            return ui.h6(f"{idx + 1}. lapa „{d['sheets'][idx].title}”")
        if d and info_chosen():
            return ui.p(f"„{INFO_TITLE}” aizpildās automātiski: katrai lapas bankai — lapas nosaukums, banka, "
                        "minimālā summa (krājkontiem — „Krājkonti”) un saite. To mainīt vai dzēst nevar.",
                        class_="status-muted")
        return ui.p("Izvēlies lapu tabulā, lai to labotu, vai aizpildi laukus un spied „Pievienot kā jaunu lapu”.",
                    class_="status-muted")

    def form() -> sheet_edit.SheetDef:
        return sheet_edit.form_sheet(input.title(), input.kind(), input.terms())

    @render.ui
    def columns_preview():
        try:
            s = form()
        except ValueError as e:
            return ui.div(str(e), class_="status-error small my-2")
        note = "" if s.kind == PRODUCT_DEPOSIT else " (termiņi krājkontu lapai netiek izmantoti)"
        return ui.div(ui.strong("Kolonnas Excel failā: "), " | ".join(sheet_header(s)), note,
                      class_="preview-box my-2")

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
        ui.notification_show("Excel lapas saglabātas VM" + (f" (commit {result.commit})" if result.commit
                                                            else " (izmaiņu nebija)"), type="message")
        show_backup(result.backup)
        ui.update_text("note", value="")
        return True

    def usable() -> dict | None:
        d = data()
        if d is None or d["error"]:
            ui.notification_show("Excel lapu saraksts nav nolasīts", type="error")
            return None
        return d

    @reactive.effect
    @reactive.event(input.save)
    def _save():
        d, idx = usable(), picked()
        if d is None:
            return
        if idx is None:
            ui.notification_show("Izvēlies lapu tabulā (vai spied „Pievienot kā jaunu lapu”)", type="warning")
            return
        try:
            new = form()
        except ValueError as e:
            ui.notification_show(f"Nepareizs lauks — {e}", type="error", duration=10)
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
        if send(new_sheets, sheet_edit.change_message(old, new, input.note(), rows), new_banks):
            ctx.bump()

    @reactive.effect
    @reactive.event(input.add)
    def _add():
        d = usable()
        if d is None:
            return
        try:
            new = form()
        except ValueError as e:
            ui.notification_show(f"Nepareizs lauks — {e}", type="error", duration=10)
            return
        if send(d["sheets"] + [new], sheet_edit.change_message(None, new, input.note())):
            chosen.set(len(d["sheets"]))
            ctx.bump()

    def _move(step: int) -> None:
        d, idx = usable(), picked()
        if d is None or idx is None:
            ui.notification_show("Izvēlies lapu tabulā", type="warning")
            return
        try:
            new_sheets = sheet_edit.move(d["sheets"], idx, step)
        except ValueError as e:
            ui.notification_show(str(e), type="warning")
            return
        where = "uz augšu" if step < 0 else "uz leju"
        message = f"{sheet_edit.SHEETS_FILE}: lapa „{d['sheets'][idx].title}” pārvietota {where} ({idx + step + 1}. vieta)"
        if send(new_sheets, message + (f"; {input.note().strip()}" if input.note().strip() else "")):
            chosen.set(idx + step)
            ctx.bump()

    @reactive.effect
    @reactive.event(input.up)
    def _up():
        _move(-1)

    @reactive.effect
    @reactive.event(input.down)
    def _down():
        _move(1)

    @reactive.effect
    @reactive.event(input.delete)
    def _ask_delete():
        d, idx = usable(), picked()
        if d is None or idx is None:
            ui.notification_show("Izvēlies lapu tabulā („Info” dzēst nevar)", type="warning")
            return
        title = d["sheets"][idx].title
        used = sheet_edit.sheet_rows(d["banks"], title)
        rows = (ui.div(ui.strong("Šīm rindām lapa tiks noņemta (rindas un skripti paliek):"),
                       ui.tags.ul(*[ui.tags.li(f"{r['regcode']} — {r['url']} ({r['segments']}, {r['produkts']})")
                                    for _, r in used.iterrows()]))
                if not used.empty else ui.p("Lapai nav piesaistītu rindu.", class_="status-muted"))
        ui.modal_show(ui.modal(
            ui.p(f"Dzēst lapu „{title}” no Excel faila? Tiks izveidots viens commit VM; lapa paliks Git vēsturē."),
            rows,
            title="Dzēst lapu",
            footer=ui.div(ui.modal_button("Atcelt"),
                          ui.input_action_button("confirm_delete", "Dzēst", class_="btn-danger"))))

    @reactive.effect
    @reactive.event(input.confirm_delete)
    def _delete():
        ui.modal_remove()
        d, idx = usable(), picked()
        if d is None or idx is None:
            return
        old = d["sheets"][idx]
        rows = len(sheet_edit.sheet_rows(d["banks"], old.title))
        new_banks = sheet_edit.remove_from_banks(d["banks"], old.title) if rows else None
        new_sheets = [s for n, s in enumerate(d["sheets"]) if n != idx]
        if send(new_sheets, sheet_edit.change_message(old, None, input.note(), rows), new_banks):
            chosen.set(None)
            ui.update_text("title", value="")  # forma tukša — nav nesaglabātu izmaiņu (atzīme tiek noņemta)
            ui.update_text("terms", value="")
            ctx.bump()
