"""MI čats cilnē „Darbības ar skriptiem” (20.–24. funkcija): jauna skripta izveide un esoša labošana.

MI strādā ar to pašu redaktoru un testu kā lietotājs. Uz VM skriptu nosūta tikai lietotājs
ar pogu „Apstiprināt un nosūtīt uz VM” — MI rīkiem šādas iespējas nav.
"""
import asyncio
import functools

from shiny import reactive, render, ui

import bank_rows
import llm
import script_edit
import tools
import vm_data
from .common import Ctx, call
from .skripti_labot import EditApi

GREETING = ("Sveiki! Varu **izveidot jaunu skriptu** (iedod bankas saiti, produktu, segmentu, "
            "regcode un paveidu) vai **salabot esošu** (nosauc skriptu vai tabulas rindā spied „Skripts” un "
            "tad „Labot ar MI”). Gatavo skriptu es notestēšu, bet uz VM to nosūtīsi tu pēc apskates.")

SYSTEM_PROMPT = """Tu esi Python izstrādātājs, kas raksta un labo banku likmju skrāpēšanas skriptus.
Atbildi latviešu valodā, īsi un saprotami iesācējam.

Skripta uzbūve (fails scrapers/<banka>_<produkts>.py):
- konstantes PRODUCT ("noguldījums" vai "krājkonts") un PAVEIDS (tieši viens produkta paveids);
- fetch(entry, session) -> dict[str, str]: lejupielādē lapu (session.get(entry.url, timeout=TIMEOUT))
  vai render_page(entry.url), ja likmes ielādē JavaScript; atgriež {faila nosaukums: saturs};
- parse(raw, entry) -> list[Rate]: no satura iegūst likmes.
- Importi tikai relatīvi: from .base import ..., from .models import ...; bankas kopīgā loģika
  failā <banka>_common.py (from .<banka>_common import ...).
- base.py palīgfunkcijas: TIMEOUT, ScrapeError, render_page(url, wait_for=None), parse_percent,
  parse_number, parse_term_months("1 gads" -> 12), parse_date_lv, is_discontinued, segment_from_label.
- models.py: Rate(regcode, country, segment, product, variant, currency, term_months, rate, url,
  min_amount=None, max_amount=None, valid_from=None), CURRENCY="EUR".
  regcode/country/segment ņem no entry; product=PRODUCT; variant=PAVEIDS; currency=CURRENCY.

Datu noteikumi:
- tikai EUR likmes; tikai entry.segment segments (mājsaimniecības = privātpersonas, fiziskas personas;
  uzņēmumi = juridiskas personas, bizness);
- noguldījumam termiņš mēnešos (vesels skaitlis, gadi -> mēneši), krājkontam term_months=None un
  tieši viena likme; likme procentos, piem. 2.75;
- tikai paveids PAVEIDS; ja to nevar viennozīmīgi atrast — raise ScrapeError, nevis cits paveids;
- izlaid produktus, kuriem jauni līgumi netiek slēgti; tukšs rezultāts ir kļūda (ScrapeError).
Sinonīmi: noguldījums = termiņnoguldījums, depozīts, termiņdepozīts; krājkonts = krājkase,
uzkrājumu konts.

Darba gaita:
1. Esošam skriptam: read_script, vm_errors (kļūdas teksts), fetch_page(saite).
   Jaunam skriptam: ja lietotājs saka, ka skripts jau izveidots un atvērts redaktorā, new_script
   neizsauc — uzreiz fetch_page. Citādi, ja trūkst informācijas (saite, produkts, segments,
   regcode, paveids, bankas īsais nosaukums; valsti nosaka no regcode), pajautā lietotājam; tad new_script, tad fetch_page.
   Jauns skripts redaktorā ir tukšs — uzraksti to pēc zemāk dotā parauga.
2. Uzraksti visu skriptu un izsauc write_script ar pilnu tekstu (nevis daļu).
3. Izsauc test_script. Ja tests neizdodas, izlabo un mēģini vēlreiz (ne vairāk kā 3 reizes).
4. Beigās īsi pastāsti, kas mainīts un cik likmju atrasts, un aicini lietotāju apskatīt rezultātu
   un nospiest „Apstiprināt un nosūtīt uz VM”. Tu pats uz VM neko nesūti.
Nekad neizdomā likmes — tām jānāk no lapas. Neapej pieteikšanos vai aizsardzības mehānismus.
"""


def chat_card():
    return ui.card(
        ui.card_header("MI asistents"),
        ui.output_ui("chat_status"),
        ui.chat_ui("chat", placeholder="Raksti MI asistentam…", height="650px",
                   show_history=False, width="100%"))


def chat_server(input, session, ctx: Ctx, api: EditApi, current: reactive.Value, editing: reactive.Value):
    problem = llm.settings_problem()

    @render.ui
    def chat_status():
        if problem:
            return ui.div(ui.strong("MI nav iestatīts. "), problem,
                          ". Ieraksti LLM_PROVIDER, LLM_API_KEY (un LLM_MODEL) .env failā un palaid lietotni no jauna.",
                          class_="error-box")
        return ui.p(f"Modelis: {llm.model_label()}", class_="status-muted small mb-1")

    if problem or not ctx.vm:
        chat = ui.Chat("chat", greeting=GREETING)

        @chat.on_user_submit
        async def _no_llm(user_input: str):
            await chat.append_message(f"MI nevar atbildēt: {problem or ctx.vm_error}")

        @reactive.effect
        @reactive.event(input.create_new_ai)
        def _no_llm_create():
            ui.notification_show(f"MI nav pieejams ({problem or ctx.vm_error}) — izmanto „Izveidot”",
                                 type="warning", duration=10)
        return

    sample = script_edit.template_text()
    base_prompt = (f"{SYSTEM_PROMPT}\nSkripta paraugs (scrapers/_veidne.py; aizvieto PRODUCT, "
                   f"PAVEIDS, fetch un parse saturu):\n```python\n{sample}```\n")
    # System prompt sarunas laikā nemaina: Claude domāšanas bloki ir piesaistīti tam, un izmaiņa
    # sarunas vidū dod API kļūdu „Invalid signature in thinking block”
    client = llm.make_client(base_prompt)

    def open_script_note() -> str:
        """Ziņa MI pirms lietotāja teksta: kurš skripts atvērts un tā VM kļūda (lietotājs to čatā neredz)."""
        rel, ed = current(), editing()
        rel = ed["rel"] if ed else rel
        if not rel:
            return "[Lietotnes piezīme: lietotājam neviens skripts nav atvērts.]"
        name = rel.removeprefix("scrapers/")[:-3]
        mode = ("atvērts labošanai" + (" (jauns skripts, vēl nav VM)" if ed["new_row"] else "") if ed
                else "atvērts apskatei (write_script to atvērs labošanai)")
        status = call(vm_data.latest_status, ctx.vm)
        errors = (status[(status["skripts"] == name) & (status["statuss"] == "kļūda")]
                  if status is not None else None)
        error_text = (" Pēdējā VM skrāpēšanas notikuma kļūdas: " + "; ".join(
            f"{r['banka']} ({r['produkts']}, {r['segments']}), saite {r['saite']}: {r['kļūda']}"
            for _, r in errors.iterrows()) + ".") if errors is not None and not errors.empty else ""
        return (f"[Lietotnes piezīme: lietotājam redaktorā ir {rel} — {mode}.{error_text} Ja lietotājs "
                f"nenosauc citu skriptu, viņš runā par šo: strādā tikai ar to (read_script(\"{name}\") vai "
                "editor_state), citus skriptus un banku sarakstu neskati.]")

    def tool(fn):
        """Kļūdu atgriež modelim kā tekstu, lai tas var labot savu pieprasījumu."""
        @functools.wraps(fn)
        async def wrapper(*args, **kwargs):
            try:
                # Čata atbilde darbojas Extended Task iekšā, kur reaktīvās vērtības (arī lietotāja vārdu
                # bloķēšanas atzīmei) drīkst lasīt tikai isolate() — arī asinhroniem rīkiem
                with reactive.isolate():
                    if asyncio.iscoroutinefunction(fn):
                        return await fn(*args, **kwargs)
                    return fn(*args, **kwargs)
            except Exception as e:
                return f"Kļūda: {type(e).__name__}: {e}"
        client.register_tool(wrapper)
        return wrapper

    @tool
    def list_banks() -> str:
        """Banku saraksts (config/banks.csv) ar pēdējā skrāpēšanas notikuma statusu un VM esošo skriptu nosaukumi."""
        return tools.list_banks(ctx.vm) + "\nSkripti VM: " + tools.list_scripts(ctx.vm)

    @tool
    def vm_errors() -> str:
        """Pēdējā VM skrāpēšanas notikuma kļūdas: banka, skripts, saite, kļūdas teksts."""
        return tools.vm_errors(ctx.vm)

    @tool
    def read_script(name: str) -> str:
        """Nolasa skripta tekstu no VM. name — skripta nosaukums, piem. citadele_krajkonts."""
        return tools.read_script(ctx.vm, name)

    @tool
    async def fetch_page(url: str, browser: bool = False) -> str:
        """Bankas lapas saīsināts HTML (tabulas un teksts). browser=true — atver ar Chromium, ja likmes
        ielādē JavaScript."""
        return await asyncio.to_thread(tools.fetch_page, url, browser)

    @tool
    def editor_state() -> str:
        """Kurš skripts pašlaik atvērts redaktorā un tā (vēl nenosūtītais) teksts."""
        ed = editing()
        if not ed:
            rel = current()
            return (f"Redaktorā tikai apskatei atvērts {rel}; write_script to atvērs labošanai." if rel
                    else "Redaktorā nav atvērts neviens skripts.")
        return f"Tiek labots {ed['rel']}" + (" (jauns)" if ed["new_row"] else "") + f". Teksts:\n{api.text()}"

    @tool
    def new_script(bank: str, product: str, segment: str, regcode: str, url: str, variant: str) -> str:
        """Izveido jaunu tukšu skriptu un jaunu banks.csv rindu (vēl nenosūta uz VM).
        bank — bankas īsais nosaukums, piem. luminor; product — noguldījums vai krājkonts;
        segment — Mājsaimniecība vai Uzņēmums; regcode — LV bankām reģ. nr., ārzemju — valsts kods
        (LT, EE…; no tā nosaka valsti); url — likmju lapa; variant — paveids (PAVEIDS)."""
        row = {"regcode": regcode.strip(), "url": url.strip(), "segments": segment,
               "valsts": bank_rows.country_from_regcode(regcode)}
        name = api.open_new(bank, product, row)
        return (f"Izveidots tukšs {name}.py un atvērts redaktorā. Tagad uzraksti skriptu ar write_script "
                f"(PAVEIDS = {variant!r}).")

    @tool
    async def write_script(name: str, text: str) -> str:
        """Aizvieto VISU skripta tekstu redaktorā (vēl nenosūta uz VM). name — skripta nosaukums;
        text — pilns Python faila teksts."""
        name = tools.check_name(name)
        with reactive.isolate():
            ed = editing()
        if ed and ed["name"] != name:
            return f"Kļūda: pašlaik tiek labots {ed['rel']}. Lietotājam tas jāapstiprina vai jāatceļ."
        if ed:
            await api.set_text(text)
        else:
            api.open_existing(f"scrapers/{name}.py", start_text=text)
        return "Teksts ievietots redaktorā. Tagad izsauc test_script."

    @tool
    async def test_script() -> str:
        """Notestē redaktorā esošo skriptu ar banks.csv rindu (rezultātu redz arī lietotājs)."""
        problem, result = await api.test()
        return f"Sintakses kļūda: {problem}" if problem else tools.describe_test(result)

    chat = ui.Chat("chat", history=False, greeting=GREETING)

    @chat.on_user_submit
    async def _answer(user_input: str):
        # Čatā redzams lietotāja teksts; MI saņem to kopā ar piezīmi par atvērto skriptu
        with reactive.isolate():
            note = open_script_note()
        response = await client.stream_async(f"{note}\n\n{user_input}", content="all")
        await chat.append_message_stream(response)

    @reactive.effect
    @reactive.event(input.create_new_ai)
    def _create_with_ai():
        message = api.create_for_ai()
        if message:
            chat.update_user_input(value=message, submit=True)

    @reactive.effect
    @reactive.event(input.fix_ai)
    def _fix_with_ai():
        rel = current()
        if not rel:
            ui.notification_show("Vispirms spied „Skripts” tabulas rindā", type="warning")
            return
        name = rel.removeprefix("scrapers/")
        ed = editing()
        if ed and ed["rel"] != rel:
            ui.notification_show(f"Vispirms apstiprini vai atcel {ed['rel']} labošanu", type="warning")
            return
        status = call(vm_data.latest_status, ctx.vm)  # VM kļūda — paziņojums, nevis lietotnes kļūda
        if status is None:
            return
        if not ed:  # skripts uzreiz atveras labošanai — lietotājs redz, ko MI maina, un atzīme ir ieņemta
            try:
                api.open_existing(rel)
            except Exception as e:  # aizņemts, nav vārda vai VM kļūda — paziņojums, nevis lietotnes kļūda
                ui.notification_show(str(e), type="warning")
                return
        errors = status[(status["skripts"] == name[:-3]) & (status["statuss"] == "kļūda")]
        reason = (f" Pēdējā skrāpēšanas notikumā kļūda: {errors.iloc[0]['kļūda']}" if not errors.empty else "")
        chat.update_user_input(value=f"Lūdzu, salabo skriptu {name} (tas jau atvērts redaktorā labošanai).{reason}",
                               submit=True)
