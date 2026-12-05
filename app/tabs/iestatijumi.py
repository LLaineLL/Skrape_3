"""Cilne „Iestatījumi”: savienojuma pārbaude, „Atjaunināt VM kodu” (19.), rezerves kopija (11.)."""
import os
import shutil

from shiny import module, reactive, render, ui

import vm_files
from sync.vm import VMError
from .common import Ctx, call, need_vm, show_backup


@module.ui
def tab_ui():
    return ui.layout_columns(
        ui.card(ui.card_header("Savienojums"), ui.output_ui("connection"),
                ui.input_action_button("check", "Pārbaudīt savienojumu", class_="btn-outline-secondary")),
        ui.card(ui.card_header("Rezerves kopija (GitHub/GitLab)"), ui.output_ui("backup_state"),
                ui.input_action_button("backup", "Nosūtīt rezerves kopiju", class_="btn-outline-primary")),
        ui.card(ui.card_header("Atjaunināt VM kodu"),
                ui.p("Nosūta uz VM kopīgos moduļus (scrapers/base.py, models.py, runner/) no šīs lietotnes. "
                     "Banku skripti un config/ faili, kas VM jau ir, netiek pārrakstīti — tiek nosūtīti tikai "
                     "tie, kuru VM vēl nav. Ja mainīts requirements.txt, VM jāpalaiž setup.sh.",
                     class_="status-muted"),
                ui.input_action_button("update", "Atjaunināt VM kodu", class_="btn-primary")),
        col_widths=[6, 6, 12],
    )


@module.server
def tab_server(input, output, session, ctx: Ctx):
    backup_shown = reactive.Value(0)  # pārzīmē rezerves kopijas statusu pēc darbībām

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

    @reactive.effect
    @reactive.event(input.update)
    def _ask_update():
        ui.modal_show(ui.modal(
            ui.p("Nosūtīt uz VM kopīgos moduļus un runner/ no šīs lietotnes versijas?"),
            title="Atjaunināt VM kodu",
            footer=ui.div(ui.modal_button("Atcelt"),
                          ui.input_action_button("confirm_update", "Atjaunināt", class_="btn-primary"))))

    @reactive.effect
    @reactive.event(input.confirm_update)
    def _update():
        ui.modal_remove()
        if not ctx.vm:
            return
        if not ctx.user():
            ui.notification_show("Ievadi savu vārdu (augšā labajā stūrī) — tas būs commit autors", type="error")
            return
        with ui.Progress() as progress:
            progress.set(message="Sūta kodu uz VM…")
            result = call(vm_files.update_vm_code, ctx.vm, ctx.user())
        if result is not None:
            sent, backup = result
            ui.notification_show(f"VM kods atjaunināts: nosūtīti {len(sent)} faili", type="message")
            show_backup(backup)
            backup_shown.set(backup_shown() + 1)
            ctx.bump()
