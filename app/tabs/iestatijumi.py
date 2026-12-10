"""Cilne „Mainīt iestatījumus”: savienojums, VM koda versija un „Atjaunināt VM kodu” (19.), rezerves kopija (11.),
MI noteikumi skriptu labošanai un analītikai (VM config/mi_noteikumi.md, config/analitikas_noteikumi.md)."""
import os
import shutil

from shiny import module, reactive, render, ui

import analytics_rules
import mi_rules
import vm_files
import vm_version
from sync.vm import VMError
from . import rules_card
from .common import Ctx, call, need_vm, show_backup


@module.ui
def tab_ui():
    return ui.layout_columns(
        ui.card(ui.card_header("Savienojums"), ui.output_ui("connection"),
                ui.input_action_button("check", "Pārbaudīt savienojumu", class_="btn-outline-secondary")),
        ui.card(ui.card_header("Rezerves kopija (GitHub/GitLab)"), ui.output_ui("backup_state"),
                ui.input_action_button("backup", "Nosūtīt rezerves kopiju", class_="btn-outline-primary")),
        ui.card(ui.card_header("VM kods"),
                ui.output_ui("code_state"),
                ui.p("„Atjaunināt VM kodu” nosūta uz VM kopīgos moduļus (scrapers/base.py, models.py, runner/) "
                     "no šīs lietotnes. Banku skripti un config/ faili, kas VM jau ir, netiek pārrakstīti — tiek "
                     "nosūtīti tikai tie, kuru VM vēl nav. Komandu likmes-cmd un atkarības (requirements.txt) "
                     "atjaunina tikai vm/setup.sh, ko palaiž VM.", class_="status-muted"),
                ui.div(ui.input_action_button("update", "Atjaunināt VM kodu", class_="btn-primary"),
                       ui.input_action_button("check_code", "Pārbaudīt versiju", class_="btn-outline-secondary"),
                       class_="d-flex gap-2")),
        rules_card.card_ui(
            "mi_rules", "MI asistenta noteikumi (skriptu labošana)",
            "Pastāvīgie noteikumi, ko MI saņem katras sarunas sākumā: skripta uzbūve, datu noteikumi, "
            "sinonīmi un darba gaita. Skripta paraugs (scrapers/_veidne.py) tiem tiek pievienots "
            "automātiski. Ko MI drīkst darīt (rīki), noteikumi nemaina — uz VM MI neko nesūta.",
            "piem., papildināti sinonīmi"),
        rules_card.card_ui(
            "analytics_rules", "MI analītikas noteikumi (cilne „Analītika”)",
            "Nosaka, kādus grafikus un tabulas MI veido, kad nospiež „Izveidot analītiku ar MI”, un kā tas "
            "atbild čatā. Dati vienmēr ir tikai no izveidotajiem Excel failiem; MI tos tikai lasa.",
            "piem., pievienots 6 months grafiks"),
        col_widths=[6, 6, 12, 12, 12],
    )


@module.server
def tab_server(input, output, session, ctx: Ctx):
    backup_shown = reactive.Value(0)  # pārzīmē rezerves kopijas statusu pēc darbībām
    code_checked = reactive.Value(0)  # pārbauda VM koda versiju no jauna

    @render.ui
    def connection():
        missing = need_vm(ctx)
        if missing:
            return missing
        vm = ctx.vm
        rows = [ui.p(f"VM: {vm.user}@{vm.host}:{vm.port}, mape {vm.app_dir}")]
        if input.check():
            try:
                ok = vm.run(["test", "-d", "scrapers"]).ok
                text = "Savienojums ar VM darbojas." if ok else f"VM nav atrasta mape {vm.app_dir}/scrapers."
            except VMError as e:  # īstais iemesls (atslēga, IP, ugunsmūris), nevis vispārīgs teksts
                ok, text = False, str(e)
            rows.append(ui.p(text, class_="status-ok" if ok else "status-error"))
        return ui.div(*rows)

    @render.ui
    def backup_state():
        backup_shown()
        ctx.refresh()
        rows = [ui.p("Repozitorijs: " + (os.getenv("BACKUP_REPO_URL") or "nav iestatīts (BACKUP_REPO_URL)"))]
        if not shutil.which("git"):
            rows.append(ui.p("Šajā vidē nav programmas git — rezerves kopiju nevar nosūtīt.", class_="status-error"))
        last = vm_files.last_backup
        if last is None:
            rows.append(ui.p("Šajā lietotnes darba sesijā rezerves kopija vēl nav sūtīta.", class_="status-muted"))
        else:
            rows.append(ui.p(f"{last.time}: {last.message}", class_="status-ok" if last.ok else "status-error"))
        return ui.div(*rows)

    @reactive.effect
    @reactive.event(input.backup)
    def _backup():
        if not ctx.vm:
            return
        with ui.Progress() as progress:
            progress.set(message="Sūta rezerves kopiju…")
            result = call(vm_files.backup_now, ctx.vm, ctx.user() or "lietotne", "Rezerves kopija (ar roku)")
        show_backup(result)
        backup_shown.set(backup_shown() + 1)

    # ---------- VM koda versija ----------

    @render.ui
    def code_state():
        code_checked()
        input.check_code()
        if not ctx.vm:
            return None
        status = call(vm_version.code_status, ctx.vm)
        if status is None:
            return ui.p("VM koda versiju neizdevās pārbaudīt.", class_="status-error")
        if status.up_to_date:
            note = (" (likmes-cmd versiju nevarēja nolasīt)" if status.command == "unknown" else "")
            return ui.p("✔ VM ir jaunākā VM koda versija — tāda pati kā šajā lietotnē." + note, class_="status-ok")
        parts = []
        if status.differ or status.missing:
            files = [*status.differ, *(f"{rel} (VM nav)" for rel in status.missing)]
            parts.append(ui.div(ui.strong("VM kods atšķiras no lietotnes — spied „Atjaunināt VM kodu”. "),
                                f"Faili ({len(files)}): {', '.join(files)}."))
        if status.command == "differ":
            parts.append(ui.div(ui.strong("Komanda likmes-cmd VM ir cita versija. "),
                                "To atjaunina tikai vm/setup.sh: iekopē VM mapes runner/, scrapers/, vm/ un palaid "
                                "sudo bash vm/setup.sh.", class_="mt-1"))
        return ui.div(*parts, class_="alert alert-warning py-2 mb-2")

    @reactive.effect
    @reactive.event(input.update)
    def _ask_update():
        ui.modal_show(ui.modal(
            ui.p("Nosūtīt uz VM kopīgos moduļus un runner/ no šīs lietotnes versijas?"),
            title="Atjaunināt VM kodu",
            footer=ui.div(ui.modal_button("Atcelt"),
                          # data-overlay: smilšu pulkstenis parādās uzreiz pārlūkā (editor.js), jo, kamēr
                          # kods tiek sūtīts, serveris saskarni neatjauno
                          ui.input_action_button("confirm_update", "Atjaunināt", class_="btn-primary",
                                                 **{"data-overlay": "Sūta jauno VM koda versiju uz VM…"}))))

    @reactive.effect
    @reactive.event(input.confirm_update)
    async def _update():
        ui.modal_remove()
        try:
            update()
        finally:  # smilšu pulkstenis jāaizver arī kļūdas gadījumā
            await session.send_custom_message("busy_done", {})

    def update() -> None:
        if not ctx.vm:
            return
        if not ctx.user():
            ui.notification_show("Ievadi savu vārdu (augšā labajā stūrī — „Mainīt”) — tas būs commit autors", type="error")
            return
        result = call(vm_files.update_vm_code, ctx.vm, ctx.user())
        if result is not None:
            sent, backup = result
            ui.notification_show(f"VM kods atjaunināts: nosūtīti {len(sent)} faili", type="message")
            show_backup(backup)
            backup_shown.set(backup_shown() + 1)
            code_checked.set(code_checked() + 1)
            ctx.bump()

    # ---------- MI noteikumi (abiem failiem viens modulis) ----------

    def bump_backup() -> None:
        backup_shown.set(backup_shown() + 1)

    rules_card.card_server("mi_rules", ctx=ctx, path=mi_rules.RULES_FILE, default=mi_rules.DEFAULT_RULES,
                           label="MI noteikumi", on_saved=bump_backup)
    rules_card.card_server("analytics_rules", ctx=ctx, path=analytics_rules.RULES_FILE,
                           default=analytics_rules.DEFAULT_RULES, label="MI analītikas noteikumi",
                           on_saved=bump_backup)
