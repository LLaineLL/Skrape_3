"""Cilne „Mainīt iestatījumus”: savienojums, VM koda versija un „Atjaunināt VM kodu” (19.), rezerves kopija (11.),
MI asistenta noteikumi (glabājas VM config/mi_noteikumi.md)."""
import os
import shutil

from shiny import module, reactive, render, ui

import mi_rules
import vm_files
import vm_version
from sync.vm import VMError
from vm_files import ConflictError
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
        ui.card(ui.card_header("MI asistenta noteikumi"),
                ui.p("Pastāvīgie noteikumi, ko MI saņem katras sarunas sākumā: skripta uzbūve, datu noteikumi, "
                     "sinonīmi un darba gaita. Skripta paraugs (scrapers/_veidne.py) tiem tiek pievienots "
                     "automātiski. Ko MI drīkst darīt (rīki), noteikumi nemaina — uz VM MI neko nesūta.",
                     class_="status-muted"),
                ui.output_ui("rules_info"),
                ui.output_ui("rules_editor"),
                ui.input_text("rules_msg", "Izmaiņu apraksts (commit)", width="100%",
                              placeholder="piem., papildināti sinonīmi"),
                ui.div(ui.input_action_button("rules_save", "Saglabāt VM", class_="btn-primary busy-btn",
                                              **{"data-busy": "Saglabā…"}),
                       ui.input_action_button("rules_cancel", "Atcelt izmaiņas", class_="btn-outline-secondary"),
                       ui.input_action_button("rules_default", "Atjaunot noklusējumu",
                                              class_="btn-outline-secondary ms-auto"),
                       class_="d-flex gap-2")),
        col_widths=[6, 6, 12, 12],
    )


@module.server
def tab_server(input, output, session, ctx: Ctx):
    backup_shown = reactive.Value(0)  # pārzīmē rezerves kopijas statusu pēc darbībām
    code_checked = reactive.Value(0)  # pārbauda VM koda versiju no jauna
    rules_loaded = reactive.Value(0)  # nolasa noteikumus no VM no jauna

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
                          ui.input_action_button("confirm_update", "Atjaunināt", class_="btn-primary"))))

    @reactive.effect
    @reactive.event(input.confirm_update)
    def _update():
        ui.modal_remove()
        if not ctx.vm:
            return
        if not ctx.user():
            ui.notification_show("Ievadi savu vārdu (augšā labajā stūrī — „Mainīt”) — tas būs commit autors", type="error")
            return
        with ui.Progress() as progress:
            progress.set(message="Sūta kodu uz VM…")
            result = call(vm_files.update_vm_code, ctx.vm, ctx.user())
        if result is not None:
            sent, backup = result
            ui.notification_show(f"VM kods atjaunināts: nosūtīti {len(sent)} faili", type="message")
            show_backup(backup)
            backup_shown.set(backup_shown() + 1)
            code_checked.set(code_checked() + 1)
            ctx.bump()

    # ---------- MI noteikumi ----------

    @reactive.calc
    def rules():
        """(teksts, kontrolsumma vai None) no VM."""
        rules_loaded()
        ctx.refresh()
        return call(mi_rules.read_rules, ctx.vm) if ctx.vm else None

    @render.ui
    def rules_info():
        found = rules()
        if found is None:
            return ui.p("Noteikumus neizdevās nolasīt no VM — MI izmanto noklusējuma noteikumus.",
                        class_="status-error")
        where = (f"VM failā {mi_rules.RULES_FILE}" if found[1] is not None else
                 f"noklusējuma noteikumi (VM faila {mi_rules.RULES_FILE} vēl nav — tas tiks izveidots, saglabājot)")
        try:
            dirty = input.rules_text() is not None and input.rules_text() != found[0]
        except Exception:  # redaktors vēl nav parādīts
            dirty = False
        return ui.div(
            ui.p("Avots: ", where, ". Izmaiņas darbojas jaunā MI sarunā — pēc saglabāšanas pārlādē lapu.",
                 class_="small mb-1"),
            ui.p("Ir nesaglabātas izmaiņas.", class_="status-error small mb-1") if dirty else None)

    @render.ui
    def rules_editor():
        found = rules()
        return ui.input_text_area("rules_text", None, value=found[0] if found else mi_rules.DEFAULT_RULES,
                                  rows=24, width="100%", resize="vertical", spellcheck="false",
                                  autoresize=False).add_class("rules-editor")

    @reactive.effect
    @reactive.event(input.rules_cancel)
    def _rules_cancel():
        rules_loaded.set(rules_loaded() + 1)

    @reactive.effect
    @reactive.event(input.rules_default)
    def _rules_default():
        ui.update_text_area("rules_text", value=mi_rules.DEFAULT_RULES)
        ui.notification_show("Ievietoti noklusējuma noteikumi — lai tie darbotos, spied „Saglabāt VM”",
                             type="message")

    @reactive.effect
    @reactive.event(input.rules_save)
    def _rules_save():
        found, text = rules(), input.rules_text() or ""
        if not ctx.vm or found is None:
            return
        if text == found[0] and found[1] is not None:
            ui.notification_show("Izmaiņu nav", type="message")
            return
        message = input.rules_msg().strip() or "mainīti MI noteikumi"
        try:
            result = mi_rules.save_rules(ctx.vm, text, found[1], ctx.user(), f"MI noteikumi: {message}")
        except ConflictError:
            ui.notification_show("Noteikumus kopš nolasīšanas VM ir mainījis cits lietotājs — saglabāšana atteikta. "
                                 "Nokopē savu tekstu, spied „Atcelt izmaiņas” un salīdzini.", type="error",
                                 duration=None)
            return
        except (ValueError, VMError, OSError) as e:
            ui.notification_show(str(e), type="error", duration=12)
            return
        ui.notification_show("MI noteikumi saglabāti VM" + (f" (commit {result.commit})" if result.commit else "")
                             + ". Pārlādē lapu, lai MI sāktu jaunu sarunu ar tiem.", type="message", duration=12)
        show_backup(result.backup)
        backup_shown.set(backup_shown() + 1)
        ui.update_text("rules_msg", value="")
        rules_loaded.set(rules_loaded() + 1)
