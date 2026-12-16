"""VM koda versija: pārbaude lietotnes atvēršanā, paziņojums un „Atjaunināt VM kodu” (19. funkcija).

Rezultāts glabājas ctx.code_status, lai to redz gan cilne „Mainīt iestatījumus”, gan izvēlne
(sarkana poga) un paziņojums pēc vārda ievadīšanas.
"""
from shiny import ui

import vm_files
import vm_version
from sync.vm import VMError
from .common import Ctx, call, show_backup

NOTICE_ID = "vm_code_outdated"


def check(ctx: Ctx) -> None:
    """Salīdzina VM kodu ar lietotnes kodu; kļūda netiek rādīta paziņojumā, tikai iestatījumos."""
    if ctx.vm is None:
        ctx.code_status.set(vm_version.CodeStatus(error=ctx.vm_error))
        return
    try:
        ctx.code_status.set(vm_version.code_status(ctx.vm))
    except (VMError, OSError) as e:
        ctx.code_status.set(vm_version.CodeStatus(error=str(e)))


def describe(status: vm_version.CodeStatus) -> list:
    """Kas atšķiras: teksts iestatījumiem un paziņojumam."""
    parts = []
    if status.differ or status.missing:
        files = [*status.differ, *(f"{rel} (VM nav)" for rel in status.missing)]
        parts.append(ui.div(ui.strong("VM kods atšķiras no lietotnes — spied „Atjaunināt VM kodu”. "),
                            f"Faili ({len(files)}): {', '.join(files)}."))
    if status.command == "differ":
        parts.append(ui.div(ui.strong("Komanda likmes-cmd VM ir cita versija. "),
                            "To atjaunina tikai vm/setup.sh: iekopē VM mapes runner/, scrapers/, vm/ un palaid "
                            "sudo bash vm/setup.sh.", class_="mt-1"))
    return parts


def show_notice(status: vm_version.CodeStatus) -> None:
    """Paziņojums pēc vārda ievadīšanas; poga ir tikai, ja atšķirības var novērst no lietotnes."""
    button = None
    if status.differ or status.missing:
        button = ui.input_action_button("notice_update", "Atjaunināt VM kodu", class_="btn-primary btn-sm mt-2",
                                        **{"data-overlay": "Sūta jauno VM koda versiju uz VM…"})
    ui.notification_show(ui.div(ui.strong("VM nav jaunākā VM koda versija."), *describe(status), button),
                         type="warning", duration=None, id=NOTICE_ID)


def update(ctx: Ctx) -> bool:
    """Nosūta kopīgos moduļus un runner/ uz VM, tad pārbauda versiju no jauna."""
    if not ctx.vm:
        return False
    if not ctx.user():
        ui.notification_show("Ievadi savu vārdu (augšā labajā stūrī — „Mainīt”) — tas būs commit autors", type="error")
        return False
    result = call(vm_files.update_vm_code, ctx.vm, ctx.user())
    if result is None:
        return False
    sent, backup = result
    ui.notification_show(f"VM kods atjaunināts: nosūtīti {len(sent)} faili", type="message")
    show_backup(backup)
    check(ctx)
    if not ctx.code_status.get().outdated:
        ui.notification_remove(NOTICE_ID)
    ctx.bump()
    return True
