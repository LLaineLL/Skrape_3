"""Shiny lietotne: banku likmju rezultāti, banku saraksts, skripti un saziņa ar VM.

Palaišana lokāli (no projekta mapes):   shiny run app/app.py
Iestatījumi: lokāli .env fails projekta mapē, Posit Connect — Vars/secrets (sk. .env.example).
"""
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
for path in (ROOT, HERE):  # scrapers/, runner/, sync/ un lietotnes moduļi
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

import plotly.offline  # noqa: E402
from dotenv import load_dotenv  # noqa: E402
from shiny import App, reactive, render, ui  # noqa: E402

load_dotenv(ROOT / ".env")

import auth  # noqa: E402
import vm_locks  # noqa: E402
from sync.vm import VMClient, VMError  # noqa: E402
from tabs import analitika, faili, iestatijumi, izmainas, parskats, sakums, vm_code  # noqa: E402
from tabs.common import Ctx, release_all  # noqa: E402

try:
    VM, VM_ERROR = VMClient.from_env(), ""
except VMError as e:
    VM, VM_ERROR = None, str(e)

# Plotly bibliotēka no Python pakotnes (bez ārējiem pakalpojumiem); Posit diskā — tikai pagaidu mapē
PLOTLY_DIR = Path(tempfile.mkdtemp(prefix="likmes_plotly_"))
(PLOTLY_DIR / "plotly.min.js").write_text(plotly.offline.get_plotlyjs(), encoding="utf-8")

MENU = [  # kreisās izvēlnes grupas: (virsraksts, [(sadaļas nosaukums, modulis, id)])
    ("Darbības", [
        ("Veikt izmaiņas", izmainas, "izmainas"),  # cilnes: skripti un banku saraksts; rezultātu tabulas
        ("Skriptu iedarbināšana virtuālajā mašīnā (VM)", parskats, "parskats"),
        ("Mainīt iestatījumus", iestatijumi, "iestatijumi"),
    ]),
    ("Skrāpēšanas rezultātu analīze", [
        ("Analītika", analitika, "analitika"),
        ("Faili", faili, "faili"),
    ]),
]
TABS = [tab for _, tabs in MENU for tab in tabs]
MAX_NAME = 40  # commit autoram (likmes-cmd atļauj līdz 100 zīmēm)

def versioned(name: str) -> str:
    """Saite ar faila versiju: pēc lietotnes atjaunināšanas pārlūks neizmanto veco kopiju no keša."""
    return f"{name}?v={int((HERE / 'www' / name).stat().st_mtime)}"


head = ui.head_content(
    ui.tags.link(rel="stylesheet", href="codemirror/codemirror.css"),
    ui.tags.link(rel="stylesheet", href="codemirror/addon/merge/merge.css"),
    ui.tags.link(rel="stylesheet", href=versioned("styles.css")),
    ui.tags.script(src="codemirror/codemirror.js"),
    ui.tags.script(src="codemirror/mode/python/python.js"),
    # Divi redaktori blakus (VM versija | jaunā versija) skripta labošanai
    ui.tags.script(src="codemirror/addon/merge/diff_match_patch.js"),
    ui.tags.script(src="codemirror/addon/merge/merge.js"),
    ui.tags.script(src="plotly/plotly.min.js"),
    ui.tags.script(src=versioned("editor.js")),
    ui.tags.script(src=versioned("excel_filter.js")),
    ui.tags.script(src=versioned("rates_paste.js")),
)

def menu_items():
    """Izvēlne kreisajā pusē: „Sākums” (redzams pirmais pēc pieteikšanās), grupu virsraksti un zem tiem sadaļas."""
    yield ui.nav_panel(ui.span(sakums.HOME_ICON, " Sākums"), sakums.tab_ui(), value=sakums.TAB_ID)
    for heading, tabs in MENU:
        yield ui.nav_control(ui.div(heading, class_="menu-heading"))
        for title, module, tab_id in tabs:
            yield ui.nav_panel(title, module.tab_ui(tab_id), value=tab_id)
    yield ui.nav_control(ui.div(ui.input_action_button("quit", "Beigt darbu", class_="btn-outline-danger w-100"),
                                class_="menu-quit"))


def name_modal(suggestion: str = "", start: bool = False):
    """Vārda logs. Lauks vienmēr tukšs; iepriekšējais vārds tikai piedāvāts izvēlnē (datalist).
    start=True — logs lapas ielādē: ar paroli (ja tā prasīta); lauki atslēgti, līdz serveris sūta "name_ready"."""
    field = ui.input_text("user_name", "Tavs vārds", value="", width="100%")
    field.children[1].attrs["list"] = "user_name_list"  # lapas ielādes logā izvēlni aizpilda editor.js
    field.append(ui.tags.datalist(ui.tags.option(value=suggestion) if suggestion else None, id="user_name_list"))
    button = ui.input_action_button("user_ok", "Turpināt", class_="btn-primary",
                                    # smilšu pulkstenis, kamēr pēc vārda ielādējas saturs no VM (editor.js)
                                    **{"data-overlay": "Ielādē lietotnes saturu no VM…"})
    password = loading = None
    problem = auth.setup_problem() if start else ""
    if start and not auth.disabled() and not problem:
        password = ui.input_password("user_password", "Parole", value="", width="100%")
        password.children[1].attrs["autocomplete"] = "current-password"
    if start:
        for tag in (field.children[1], button, *([password.children[1]] if password else [])):
            tag.attrs["disabled"] = True
        loading = ui.p(ui.span(class_="spinner-border spinner-border-sm me-2"), "Savienojas ar lietotni…",
                       id="name_loading", class_="status-muted small mt-2")
    if problem:  # bez paroles iestatījuma lietotni lietot nevar
        loading, button = ui.div(problem, class_="error-box mt-2"), None
    return ui.modal(
        ui.p("Vārds ir redzams otram lietotājam, kamēr tu labo skriptu vai sarakstu, un tiek ierakstīts "
             "izmaiņu vēsturē (commit autors)."),
        field,
        password,
        loading,
        ui.output_ui("name_error"),
        title="Ievadi savu vārdu", easy_close=False, footer=button)


app_ui = ui.page_fluid(
    head,
    ui.div(ui.h4("Banku likmes", class_="m-0"), ui.output_ui("user_badge"), class_="app-topbar"),
    ui.navset_pill_list(*menu_items(), id="nav", widths=(2, 10), well=False),
    sakums.guide_modal(),  # lietotāja ceļvedis (poga „Sākumā”); lapas līmenī, lai logu neaizsedz fons
    # Vārda (un paroles) logs jau lapas HTML: redzams uzreiz. Serveris to aizver (Posit vārds bez paroles)
    # vai ieslēdz laukus (name_ready); cilnes ar VM un MI darbojas tikai pēc pareizas paroles.
    ui.div(name_modal(start=True), id="shiny-modal-wrapper", class_="name-start"),
    title="Banku likmes",
    lang="lv",
)


def server(input, output, session):
    posit_user = (session.user or "").strip()  # Posit Connect nodod pieteikušos lietotāju
    user = reactive.Value("")
    ctx = Ctx(vm=VM, vm_error=VM_ERROR, user=user.get, refresh=reactive.Value(0))
    started = reactive.Value(False)  # parole pārbaudīta, cilnes (VM un MI) darbojas

    def start_work(name: str) -> None:
        """Pēc pareizas paroles: VM koda versija un cilņu serveri. Līdz tam serverī nav nekā, kas sazinās
        ar VM vai MI, tāpēc svešinieks bez paroles neko nevar palaist."""
        user.set(name)
        started.set(True)
        vm_code.check(ctx)
        for _, module, tab_id in TABS:
            module.tab_server(tab_id, ctx=ctx)

    @reactive.effect(priority=100)
    async def _start():
        """Vārda logs ir lapā jau no sākuma; šeit atļauj ievadīt vārdu (un paroli)."""
        if auth.setup_problem():
            return  # logā redzams, kāpēc lietotni nevar lietot
        if posit_user and auth.disabled():  # Posit vārds no pieteikšanās, parole nav prasīta — logs nav vajadzīgs
            ui.modal_remove()
            start_work(posit_user)
            return
        await session.send_custom_message("name_ready", {"name": posit_user})

    @reactive.effect
    def _seen_tab():  # cilnes, kuras lietotājs ir atvēris (sk. Ctx.opened)
        if input.nav():
            ctx.mark_opened(input.nav())

    notified = reactive.Value(False)  # paziņojums par VM kodu tiek rādīts vienreiz sesijā

    @reactive.effect
    async def _code_outdated():
        """Sarkana „Mainīt iestatījumus” poga, kamēr kods atšķiras, un paziņojums, kad lietotājs zināms."""
        status = ctx.code_status()
        if status is None:
            return
        await session.send_custom_message("code_outdated", {"tab": "iestatijumi", "outdated": status.outdated})
        if not status.outdated:
            ui.notification_remove(vm_code.NOTICE_ID)
            return
        with reactive.isolate():
            show = not notified()
        if user() and show:
            notified.set(True)
            vm_code.show_notice(status)

    @reactive.effect
    @reactive.event(input.notice_update)
    async def _notice_update():
        if not started():
            return
        try:
            vm_code.update(ctx)
        finally:  # smilšu pulkstenis jāaizver arī kļūdas gadījumā
            await session.send_custom_message("busy_done", {})

    @output(suspend_when_hidden=False)  # logs ir paslēpts; saturs jābūt gatavam, kad to atver
    @render.ui
    def guide_body():
        """Lietotāja ceļvedis — tikai pēc pareizas paroles (lapas HTML bez paroles to nesatur)."""
        return ui.HTML(sakums.guide_html()) if started() else None

    error_text = reactive.Value("")  # kļūda vārda logā (logs netiek atvērts no jauna)

    @render.ui
    def name_error():
        return ui.p(error_text(), class_="status-error small") if error_text() else None

    @reactive.effect
    @reactive.event(input.change_user)
    def _change_name():
        if not started() or posit_user:
            return
        error_text.set("")
        ui.modal_show(name_modal(user()))

    @reactive.effect
    @reactive.event(input.user_ok)
    async def _name():
        name = posit_user or " ".join((input.user_name() or "").split())
        if not name or len(name) > MAX_NAME:
            error_text.set(f"Ievadi vārdu (1–{MAX_NAME} zīmes)")
            return
        if not started():
            problem = auth.check(input.user_password() if not auth.disabled() else "")
            if problem:
                error_text.set(problem)
                ui.update_text("user_password", value="")
                return
        error_text.set("")
        ui.modal_remove()
        if not started():
            start_work(name)
        elif name != user():
            release_all(ctx)  # atzīmes ar veco vārdu; labojot tās tiek ieņemtas no jauna ar jauno
            user.set(name)
        if not posit_user:
            await session.send_custom_message("save_user", {"name": name})  # nākamreiz piedāvāts izvēlnē

    @render.ui
    def user_badge():
        name = user()
        if not name:
            return None
        change = (None if posit_user else  # Posit vārds nāk no pieteikšanās — to nemaina
                  ui.input_action_link("change_user", "Mainīt", class_="ms-2 small"))
        return ui.div("Lietotni tagad lieto: ", ui.strong(name), change, class_="user-badge")

    quit_back = reactive.Value(False)  # iziešanu sāka pārlūka poga „Atpakaļ” — pēc „Iziet” jāaiziet atpakaļ

    @reactive.effect
    @reactive.event(input.quit)
    def _ask_quit():
        quit_back.set(False)
        show_quit()

    @reactive.effect
    @reactive.event(input.back_pressed)  # pārlūka „Atpakaļ” (editor.js)
    async def _ask_back():
        if not started():  # vārda logs vēl atvērts — to neaizstāj; „Atpakaļ” atkal tiek aizturēts
            await session.send_custom_message("back_trap", {})
            return
        quit_back.set(True)
        show_quit()

    def show_quit():
        """Apstiprinājums iziešanai; ja kaut kas tiek labots, labošana tiks atcelta."""
        held = [vm_locks.label(obj) for obj in ctx.held]
        note = (ui.div(ui.strong("Nesaglabātās izmaiņas tiks atmestas: "), "; ".join(held), class_="error-box mt-2")
                if held else None)
        ui.modal_show(ui.modal(
            ui.p("Vai tiešām vēlies iziet no programmas?"), note,
            title="Beigt darbu", easy_close=True,
            footer=ui.div(ui.modal_button("Atcelt"),
                          ui.input_action_button("quit_ok", "Iziet", class_="btn-danger"), class_="d-flex gap-2")))

    @reactive.effect
    @reactive.event(input.quit_ok)
    async def _quit():
        ui.modal_remove()
        # pārlūks parāda „Darbs beigts”; ja sāka ar „Atpakaļ” — aiziet uz iepriekšējo lapu
        await session.send_custom_message("app_quit", {"back": quit_back()})
        await session.close()  # on_ended noņem bloķēšanas atzīmes

    # Aizverot lapu, šīs sesijas bloķēšanas atzīmes tiek noņemtas (citādi tās beidzas pēc 60 min)
    session.on_ended(lambda: release_all(ctx))


app = App(app_ui, server, static_assets={"/": HERE / "www", "/plotly": PLOTLY_DIR})
