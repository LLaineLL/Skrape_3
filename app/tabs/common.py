"""Cilnēm kopīgais: VM savienojums, lietotāja vārds, datu pārlāde un kļūdu paziņojumi."""
from dataclasses import dataclass
from typing import Callable

from shiny import reactive, ui

from sync.backup import BackupResult
from sync.vm import VMError
from vm_files import ConflictError


@dataclass
class Ctx:
    vm: object | None          # VMClient vai None, ja iestatījumi nav pilni
    vm_error: str              # kāpēc VM nav pieejama
    user: Callable[[], str]    # lietotāja vārds (Posit pieteikšanās vai ievadīts saskarnē)
    refresh: reactive.Value    # palielina pēc izmaiņām VM — visas cilnes pārlādē datus

    def bump(self) -> None:
        self.refresh.set(self.refresh.get() + 1)


def call(fn: Callable, *args, **kwargs):
    """Izsauc VM funkciju; kļūdu parāda paziņojumā un atgriež None."""
    try:
        return fn(*args, **kwargs)
    except ConflictError as e:
        ui.notification_show(str(e), type="error", duration=None)
    except (VMError, FileNotFoundError, OSError) as e:
        ui.notification_show(f"{e}", type="error", duration=12)
    return None


def need_vm(ctx: Ctx):
    """Ja VM nav iestatīta, parāda paskaidrojumu (izmanto render.ui iekšpusē)."""
    if ctx.vm is None:
        return ui.div(ui.h5("VM nav pieslēgta"), ui.p(ctx.vm_error),
                      ui.p("Iestatījumi: VM_HOST, VM_USER, VM_SSH_KEY, VM_APP_DIR (.env failā)."),
                      class_="error-box")
    return None


def show_backup(result: BackupResult | None) -> None:
    if result is not None:
        ui.notification_show(result.message, type="message" if result.ok else "warning",
                             duration=6 if result.ok else None)


def status_class(status: str) -> str:
    return {"izdevās": "status-ok", "kļūda": "status-error"}.get(status, "status-muted")
