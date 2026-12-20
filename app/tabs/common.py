"""Cilnēm kopīgais: VM savienojums, lietotāja vārds, datu pārlāde, kļūdu paziņojumi un bloķēšanas atzīmes."""
import time
from dataclasses import dataclass, field
from typing import Callable

from shiny import reactive, ui

import vm_locks
from sync.backup import BackupResult
from sync.vm import VMError
from vm_files import ConflictError


@dataclass
class Ctx:
    vm: object | None          # VMClient vai None, ja iestatījumi nav pilni
    vm_error: str              # kāpēc VM nav pieejama
    user: Callable[[], str]    # lietotāja vārds (Posit pieteikšanās vai ievadīts saskarnē)
    refresh: reactive.Value    # palielina pēc izmaiņām VM — visas cilnes pārlādē datus
    held: dict[str, str] = field(default_factory=dict)  # šīs sesijas atzīmes: {objekts: lietotājs}
    # VM koda versija (vm_version.CodeStatus); None — vēl nav pārbaudīta
    code_status: reactive.Value = field(default_factory=lambda: reactive.Value(None))
    # Atvērtās sadaļas: neredzamās cilnes datus no VM ielādē tikai, kad tās atver (ātrāks sākums)
    # (katrai cilnei sava vērtība — atverot citu cilni, šīs dati netiek ielādēti no jauna)
    seen: dict[str, reactive.Value] = field(default_factory=dict)

    def _seen(self, tab: str) -> reactive.Value:
        return self.seen.setdefault(tab, reactive.Value(False))

    def opened(self, tab: str) -> bool:
        return self._seen(tab)()

    def mark_opened(self, tab: str) -> None:
        self._seen(tab).set(True)

    def bump(self) -> None:
        self.refresh.set(self.refresh.get() + 1)


def loading(text: str, *output_ids: str, wait_for_content: bool = False):
    """Smilšu pulkstenis, līdz kāda no izvadēm (pilni id) pirmo reizi saņemta; paslēpj editor.js.

    Serveris to parādīt nevar — Shiny izvadi nosūta tikai, kad dati no VM jau nolasīti.
    wait_for_content: neņemt vērā tukšu vērtību (izvade vispirms ir tukša, līdz pārlūks iestata izvēli)."""
    return ui.div(ui.span("⏳", class_="busy-hourglass", aria_hidden="true"), ui.span(text),
                  class_="tab-loading", role="status",
                  **{"data-loading-for": " ".join(output_ids),
                     "data-loading-content": "1" if wait_for_content else None})


def status_note():
    """Paskaidrojums cilnēs „Skripti” un „Banku produkti”: kad statuss ir „Traucē robots” un kad „izdevās”."""
    return ui.p("Statuss „Traucē robots” — likmes ievadītas manuāli, jo bankas lapā traucē robotu pārbaude; VM šī "
                "produkta skriptu nepalaiž. Tas kļūst „izdevās”, kad skripts ir notestēts lietotnē, nosūtīts uz VM "
                "(„Apstiprināt un nosūtīt uz VM”) un skrāpēšana VM izdodas. Pēc manuāli ievadītu likmju nosūtīšanas "
                "uz VM statuss atkal kļūst „Traucē robots”.", class_="info-note")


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
                      ui.p("Iestatījumi: VM_HOST, VM_USER, VM_SSH_KEY, VM_HOST_KEY, VM_APP_DIR (.env failā)."),
                      class_="error-box")
    return None


def show_backup(result: BackupResult | None) -> None:
    if result is not None:
        ui.notification_show(result.message, type="message" if result.ok else "warning",
                             duration=6 if result.ok else None)


def status_class(status: str) -> str:
    return {"izdevās": "status-ok", "kļūda": "status-error", "Traucē robots": "status-robot"}.get(status, "status-muted")


def acquire(ctx: Ctx, obj: str) -> str:
    """Ieņem vai atjauno atzīmi VM. Atgriež "" vai paskaidrojumu, kāpēc nevar labot."""
    user = ctx.user()
    if not user:
        return "Ievadi savu vārdu (augšā labajā stūrī — „Mainīt”) — to redz otrs lietotājs, kamēr tu labo"
    try:
        other = vm_locks.take_lock(ctx.vm, user, obj)
    except (VMError, OSError) as e:
        return str(e)
    if other:
        return f"{vm_locks.label(obj)} pašlaik labo {other} — tu vari tikai skatīt"
    ctx.held[obj] = user
    return ""


def release(ctx: Ctx, obj: str) -> None:
    user = ctx.held.pop(obj, None)
    if user:
        try:
            vm_locks.release_lock(ctx.vm, user, obj)
        except (VMError, OSError):
            pass  # atzīme beigsies pati pēc 60 min


def locked_call(ctx: Ctx, objs: list[str], fn: Callable, *args):
    """Izsauc VM darbību (kā call), kamēr objektiem ir atzīme; pēc tam noņem tikai šeit ieņemtās."""
    taken = []
    for obj in objs:
        already = obj in ctx.held
        problem = acquire(ctx, obj)
        if problem:
            for t in taken:
                release(ctx, t)
            ui.notification_show(problem, type="warning", duration=10)
            return None
        if not already:
            taken.append(obj)
    try:
        return call(fn, *args)
    finally:
        for obj in taken:
            release(ctx, obj)


def release_all(ctx: Ctx) -> None:
    for obj in list(ctx.held):
        release(ctx, obj)


class EditLock:
    """Atzīme, kamēr formā ir nesaglabātas izmaiņas: otrs lietotājs redz, kas labo, un VM atsaka otra lietotāja saglabāšanu.

    update() izsauc no reactive.effect. Atzīmi ieņem tikai, ja izmaiņas ilgst > DELAY s: pārslēdzot rindu,
    forma uz brīdi izskatās mainīta, kamēr pārlūks atsūta jaunās vērtības.
    """
    DELAY = 1.5
    RETRY = 15

    def __init__(self, ctx: Ctx, obj: str) -> None:
        self.ctx, self.obj, self.dirty, self.since = ctx, obj, False, None
        self.problem = reactive.Value("")  # kāpēc atzīmi neizdevās ieņemt (rāda formā)

    def update(self, dirty: bool) -> None:
        if not dirty:
            self.since = None
            if self.dirty:
                self.dirty = False
                release(self.ctx, self.obj)
            self.problem.set("")
            return
        if self.dirty:
            return
        now = time.monotonic()
        self.since = self.since or now
        if now - self.since < self.DELAY:
            reactive.invalidate_later(self.DELAY)
            return
        problem = acquire(self.ctx, self.obj)
        self.problem.set(problem)
        if problem:  # aizņemts — mēģina vēlreiz, kad otrs lietotājs būs beidzis
            reactive.invalidate_later(self.RETRY)
        else:
            self.dirty = True