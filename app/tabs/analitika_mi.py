"""MI analītika cilnē „Analītika”: MI izvēlas gatavus rīkus (grafiki, tabulas), ko zīmē mūsu Plotly kods.

Dati — tikai izveidotie Excel faili. Rīki tikai lasa; noteikumi (ko veidot) — VM config/analitikas_noteikumi.md.
"""
import asyncio
import functools
import itertools

from shiny import reactive, render, ui

import analytics_rules
import llm
import mi_rules
import tools
from sync.vm import VMError
from .common import Ctx

GREETING = ("Sveiki! Varu izveidot grafikus un tabulas no rezultātu tabulām (Excel failiem). Spied "
            "**„Izveidot analītiku ar MI”** vai pajautā, piem., „parādi SEB 12 months likmes vēsturi”.")
CREATE_REQUEST = "Lūdzu, izveido analītiku pēc noteikumiem."
# Atverot cilni, MI uzreiz pasaka, vai pēdējā failā ir anomālijas (instrukcija šeit, nevis noteikumos, lai
# darbotos arī ar lietotāja noteikumiem VM, kuros par anomālijām nekas nav rakstīts)
ANOMALY_REQUEST = ("Izsauc rīku find_anomalies un īsi pastāsti, vai pēdējā rezultātu failā pret iepriekšējo ir "
                   "anomālijas. Ja nav — pasaki to vienā teikumā. Ja ir — sagrupē tās (piem., lielas izmaiņas, "
                   "pazudušas likmes) un nosauc svarīgākās; skaitļus ņem tikai no rīka rezultāta. Ja rīks atgriež "
                   "arī produktu izmaiņas (jauni produkti vai produkti, kuru vairs nav), nosauc tās atsevišķi — "
                   "tās nav anomālijas.")
MAX_ITEMS = 12  # vecākās kartītes tiek noņemtas


def chat_card():
    return ui.card(
        ui.card_header("MI analītiķis"),
        ui.output_ui("ai_status"),
        ui.div(ui.input_action_button("make_ai", "Izveidot analītiku ar MI", class_="btn-primary btn-sm"),
               ui.input_action_link("rules_link", "Labot MI analītikas noteikumus", class_="small"),
               class_="d-flex gap-3 align-items-center mb-2"),
        ui.chat_ui("ai_chat", placeholder="Jautā par likmēm…", height="560px", show_history=False, width="100%"))


def _anomaly_text(vm) -> str:
    """Pārbaudes rezultāts bez MI (ja MI nav iestatīts)."""
    try:
        result = tools.find_anomalies(vm)
    except Exception as e:  # VM vai Excel kļūda — paziņojums čatā, ne lietotnes kļūda
        return f"Anomālijas pārbaudīt neizdevās: {e}"
    return result if isinstance(result, str) else f"**{result['title']}**\n\n" + result["summary"].replace("\n", "  \n")


def chat_server(input, session, ctx: Ctx, items: reactive.Value):
    problem = llm.settings_problem()
    counter = itertools.count(1)

    @render.ui
    def ai_status():
        if problem:
            return ui.div(ui.strong("MI nav iestatīts. "), problem, class_="error-box")
        return ui.p(f"Modelis: {llm.model_label()}", class_="status-muted small mb-1")

    @reactive.effect
    @reactive.event(input.rules_link)
    def _rules_link():  # pāriet uz „Mainīt iestatījumus” (kreisā izvēlne ir lietotnes, ne moduļa līmenī)
        ui.update_navset("nav", selected="iestatijumi", session=session.root_scope())
        ui.notification_show("Noteikumi ir kartītē „MI analītikas noteikumi”. Pēc saglabāšanas pārlādē lapu.",
                             type="message", duration=8)

    checked = [False]  # anomālijas pārbauda vienreiz sesijā — pirmoreiz atverot cilni

    def first_open() -> bool:
        if checked[0] or not ctx.opened("analitika"):
            return False
        checked[0] = True
        return True

    if problem or not ctx.vm:
        chat = ui.Chat("ai_chat", greeting=GREETING)

        @chat.on_user_submit
        async def _no_llm(user_input: str):
            await chat.append_message(f"MI nevar atbildēt: {problem or ctx.vm_error}")

        @reactive.effect
        async def _anomalies_without_ai():  # bez MI — lietotnes pārbaudes rezultāts tāpat kā tekstā
            if not ctx.vm or not first_open():
                return
            result = await asyncio.to_thread(_anomaly_text, ctx.vm)
            await chat.append_message(result)
        return

    try:  # noteikumus nolasa sarunas sākumā (system prompt sarunas laikā nemaina)
        rules = mi_rules.read_rules(ctx.vm, analytics_rules.RULES_FILE, analytics_rules.DEFAULT_RULES)[0]
    except (VMError, OSError):
        rules = analytics_rules.DEFAULT_RULES
    client = llm.make_client(rules)

    def tool(fn):
        """Rīks darbojas blakus pavedienā (VM lasīšana nebloķē lietotni). Ja tas atgriež grafiku/tabulu,
        kartīti pievieno šeit — galvenajā pavedienā, jo Shiny reaktīvās vērtības no cita pavediena nedrīkst
        mainīt. MI saņem tikai īsu teksta kopsavilkumu; kļūdu — kā tekstu, lai var izlabot parametrus."""
        @functools.wraps(fn)
        async def wrapper(*args, **kwargs):
            try:
                result = await asyncio.to_thread(fn, *args, **kwargs)
            except Exception as e:
                return f"Kļūda: {e}"
            if isinstance(result, str):
                return result
            with reactive.isolate():  # čata atbilde darbojas ārpus reaktīvā konteksta
                items.set([*items(), result | {"id": next(counter)}][-MAX_ITEMS:])
            return f"Parādīts lietotājam: {result['title']}.\nDati:\n{result['summary']}"
        client.register_tool(wrapper)
        return wrapper

    @tool
    def results_overview() -> str:
        """Excel failu datumi un katras rezultātu tabulas veids, kolonnas un bankas."""
        return tools.results_overview(ctx.vm)

    @tool
    def show_table(sheet: str, date: str = "", compare_to: str = "") -> dict:
        """Parāda rezultātu tabulu; mainījušās likmes iekrāsotas. sheet — tabulas nosaukums;
        date — Excel faila datums GGGG-MM-DD (tukšs — jaunākais); compare_to — ar kuru datumu salīdzināt
        (tukšs — iepriekšējais fails)."""
        return tools.result_table(ctx.vm, sheet, date, compare_to)

    @tool
    def chart_history(sheet: str, column: str, banks: str = "") -> dict:
        """Likmju vēstures līniju grafiks pa Excel failiem. column — piem. „12 months” vai „Procentu likme”;
        banks — banku nosaukumu daļas, atdalītas ar „;” (tukšs — visas)."""
        return tools.chart_history(ctx.vm, sheet, column, banks)

    @tool
    def chart_banks(sheet: str, column: str, date: str = "") -> dict:
        """Banku salīdzinājuma stabiņu grafiks vienam Excel failam (tukšs date — jaunākais)."""
        return tools.chart_banks(ctx.vm, sheet, column, date)

    @tool
    def find_anomalies() -> dict | str:
        """Anomālijas jaunākajā Excel failā pret iepriekšējo: lielas izmaiņas, pazudušas vai jaunas likmes,
        neticamas likmes, termiņu līknes lēcieni. Atsevišķi — produktu izmaiņas (jauni produkti, produkti, kuru
        vairs nav); tās nav anomālijas. Anomālijas atrod lietotne; tu tās tikai paskaidro."""
        return tools.find_anomalies(ctx.vm)

    @tool
    def chart_terms(sheet: str, banks: str = "", date: str = "") -> dict:
        """Termiņu līkne (likme pret termiņu) noguldījumu tabulai; banks — atdalītas ar „;”."""
        return tools.chart_terms(ctx.vm, sheet, banks, date)

    chat = ui.Chat("ai_chat", history=False, greeting=GREETING)

    @chat.on_user_submit
    async def _answer(user_input: str):
        response = await client.stream_async(user_input, content="all")
        await chat.append_message_stream(response)

    @reactive.effect
    async def _anomalies():  # pirmoreiz atverot cilni — MI uzreiz pasaka, vai ir anomālijas
        if not first_open():
            return
        response = await client.stream_async(ANOMALY_REQUEST, content="all")
        await chat.append_message_stream(response)

    @reactive.effect
    @reactive.event(input.make_ai)
    def _make():
        items.set([])  # jauna analītika pēc noteikumiem — vecās kartītes noņem
        chat.update_user_input(value=CREATE_REQUEST, submit=True)
