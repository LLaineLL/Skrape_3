"""MI čats sadaļā „Veikt izmaiņas” → „Banku produkti” (20.–24. funkcija): jauna skripta izveide un esoša labošana.

MI strādā ar to pašu redaktoru kā lietotājs. Uz VM skriptu nosūta tikai lietotājs pēc sava „Testēt lietotnē”
ar pogu „Apstiprināt un nosūtīt uz VM” — MI rīkiem šādas iespējas nav.
"""
import asyncio
import functools
from typing import Callable

from chatlas import content_image_url
from shiny import reactive, render, ui
from shiny.types import SilentException

import bank_rows
import llm
import manual_rates
import mi_rules
import script_edit
import tools
import vm_data
from scrapers.models import PRODUCT_DEPOSIT
from sync.vm import VMError
from .common import Ctx, call
from .manuali import ManualApi
from .skripti_labot import EditApi

GREETING = ("Sveiki! Varu **izveidot jaunu skriptu** (iedod bankas saiti, produktu, segmentu, "
            "regcode un paveidu) vai **salabot esošu** (nosauc skriptu vai tabulas rindā spied „Apskatīt/labot "
            "skriptu” un tad „Labot ar MI”). Ja bankas lapā traucē robotu pārbaude, varu **nolasīt likmes no "
            "ekrānšāviņa** (poga „+” vai Ctrl+V čata laukā). Uz VM visu nosūtīsi tu pēc apskates.")


IMAGE_TYPES = ["image/png", "image/jpeg", "image/webp", "image/gif"]  # ekrānšāviņi (poga „+” vai Ctrl+V)


def chat_card():
    return ui.card(
        ui.card_header(ui.div("MI asistents",
                              ui.input_action_button("new_chat", "Jauna saruna", class_="btn-outline-secondary btn-sm",
                                                     title="MI aizmirst iepriekšējo sarunu, un čats sākas no jauna"),
                              class_="d-flex justify-content-between align-items-center")),
        ui.output_ui("chat_status"),
        ui.chat_ui("chat", placeholder="Raksti MI asistentam vai ielīmē ekrānšāviņu (Ctrl+V)…", height="650px",
                   show_history=False, width="100%", allow_attachments=IMAGE_TYPES))


def manual_note(st: dict) -> str:
    """Ziņa MI: lietotājs ievada likmes manuāli (lietotājs to čatā neredz)."""
    row = st["row"]
    deposit = row["produkts"] == PRODUCT_DEPOSIT
    what = (f"noguldījuma likmes pa termiņiem (lauki: {', '.join(map(str, st['terms']))} mēn.; citi termiņi arī derēs) "
            "un minimālo summu, ja norādīta" if deposit else "vienu krājkonta likmi")
    return (f"[Lietotnes piezīme: lietotājs ievada likmes manuāli — bankas lapā traucē robotu pārbaude. Produkts: "
            f"{st['label']}, segments {row['segments']}, saite {row['url']}, paveids „{st['values'][0]}”"
            f"{', jauna banka (sarakstā vēl nav)' if st['new_row'] else ''}. Ja lietotājs iedod ekrānšāviņu vai "
            f"tekstu ar likmēm, nolasi tikai EUR {what} — tikai šim segmentam un paveidam; ja nav skaidrs, kuru "
            "paveidu ņemt, pajautā. Tad izsauc set_manual_rates. Uz VM likmes nosūta lietotājs pēc apskates.]")


def chat_server(input, session, ctx: Ctx, api: EditApi, current: reactive.Value, editing: reactive.Value,
                manual: ManualApi) -> Callable[[], None]:
    """Atgriež funkciju, kas lūdz MI pārbaudīt atvērtās manuālās rindas bankas lapu („Ar MI testēt vietni”)."""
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

        def no_llm_notice():
            ui.notification_show(f"MI nav pieejams ({problem or ctx.vm_error}) — izmanto „Izveidot” vai "
                                 "„Ievadīt manuāli”", type="warning", duration=10)

        @reactive.effect
        @reactive.event(input.create_new_ai, input.man_ai, input.man_site, input.man_script_ai)
        def _no_llm_create():
            no_llm_notice()

        @reactive.effect
        @reactive.event(input.new_chat)
        async def _clear():
            await chat.clear_messages()
        return no_llm_notice

    sample = script_edit.template_text()
    try:  # lietotāja noteikumi no VM (cilne „Mainīt iestatījumus”); nolasa sarunas sākumā
        rules = mi_rules.read_rules(ctx.vm)[0]
    except (VMError, OSError):  # VM kļūda nedrīkst apturēt čatu — tad noklusējuma noteikumi
        rules = mi_rules.DEFAULT_RULES
    base_prompt = (f"{rules}\nSkripta paraugs (scrapers/_veidne.py; aizvieto PRODUCT, "
                   f"PAVEIDS, fetch un parse saturu):\n```python\n{sample}```\n")
    # System prompt sarunas laikā nemaina: Claude domāšanas bloki ir piesaistīti tam, un izmaiņa
    # sarunas vidū dod API kļūdu „Invalid signature in thinking block”
    client = llm.make_client(base_prompt)
    topic: list[str | None] = [None]  # skripts, par kuru ir pašreizējā saruna (None — vēl nav zināms)

    def subject() -> str | None:
        """Skripts, par kuru lietotājs tagad runā: manuālās ievades produkta, labojamais vai atvērtais."""
        if manual.state() is not None:
            return manual.state()["row"]["skripts"]
        ed = editing()
        rel = ed["rel"] if ed else current()
        return rel.removeprefix("scrapers/")[:-3] if rel else None

    def open_script_note() -> str:
        """Ziņa MI pirms lietotāja teksta: kurš skripts atvērts un tā VM kļūda (lietotājs to čatā neredz)."""
        if manual.state() is not None:
            return manual_note(manual.state())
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
        """Izveido jaunu tukšu skriptu un jaunu produktu banku sarakstā (banks.csv; vēl nenosūta uz VM).
        bank — bankas īsais nosaukums, piem. luminor; product — noguldījums vai krājkonts;
        segment — Mājsaimniecība vai Uzņēmums; regcode — LV bankām reģ. nr., ārzemju — valsts kods
        (LT, EE…; no tā nosaka valsti); url — likmju lapa; variant — paveids (PAVEIDS)."""
        row = {"regcode": regcode.strip(), "url": url.strip(), "segments": segment,
               "valsts": bank_rows.country_from_regcode(regcode)}
        name = api.open_new(bank, product, row, origin="new_mi", paveids=variant)
        topic[0] = name  # MI pats sāka šo skriptu sarunā — nākamā ziņa sarunu nenotīra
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
            api.open_existing(f"scrapers/{name}.py", start_text=text, origin="mi")
            topic[0] = name
        return "Teksts ievietots redaktorā. Tagad izsauc test_script."

    @tool
    async def test_script() -> str:
        """Notestē redaktorā esošo skriptu ar produktu no banku saraksta (rezultātu redz arī lietotājs)."""
        problem, result = await api.test()
        if problem:
            return f"Sintakses kļūda: {problem}"
        # Uz VM var nosūtīt tikai pēc lietotāja testa (MI tests to neaizstāj) — lai MI to pasaka lietotājam
        return tools.describe_test(result) + ("\nLietotājam tagad jāapskata izmaiņas, jāspiež „Testēt lietotnē” un "
                                              "pēc tam „Apstiprināt un nosūtīt uz VM”." if result.ok else "")

    @tool
    def set_manual_rates(rates: str, variant: str = "", min_amount: str = "") -> str:
        """Aizpilda manuālās likmju ievades laukus (uz VM nenosūta — to dara lietotājs).
        rates — noguldījumam „termiņš mēnešos: likme; …”, piem., „1: 2.1; 3: 2.5; 12: 2.75”;
        krājkontam viena likme, piem., „2.5”. Likmes procentos, tikai EUR.
        variant — paveids (produkta nosaukums), ja jāmaina; min_amount — minimālā summa EUR (noguldījumam)."""
        st = manual.state()
        if st is None:
            return "Kļūda: manuālā likmju ievade nav atvērta — lietotājam jāspiež „Ievadīt likmes”."
        parsed = manual_rates.parse_rates_text(rates, st["row"]["produkts"])
        problem = manual.fill(variant, parsed, manual_rates.parse_number(min_amount))
        if problem:
            return f"Lauki aizpildīti, bet likmes vēl nav derīgas: {problem}. Izlabo un izsauc vēlreiz."
        return (f"Lauki aizpildīti ({len(parsed)} likmes). Pasaki lietotājam, lai pārbauda tās pret bankas lapu un "
                "spiež „Apstiprināt un nosūtīt uz VM”.")

    chat = ui.Chat("chat", history=False, greeting=GREETING)

    async def clear_chat() -> None:
        client.set_turns([])  # MI aizmirst iepriekšējo sarunu (system prompt paliek tas pats)
        await chat.clear_messages()

    async def follow_topic(key: str | None, user_text: str | None = None) -> None:
        """Ja saruna pāriet uz citu skriptu (produktu), iepriekšējā saruna tiek notīrīta, lai MI to nejauc."""
        old = topic[0]
        if not key or key == old:
            return
        topic[0] = key
        if old is None:
            return
        await clear_chat()
        await chat.append_message(f"*Jauna saruna par {key}.py — iepriekšējā saruna (par {old}.py) notīrīta, "
                                  "MI to vairs neatceras.*")
        if user_text is not None:  # lietotāja ziņa notīrīšanas laikā pazuda no čata — parāda to atkal
            await chat.append_message({"role": "user", "content": user_text})

    @reactive.effect
    @reactive.event(input.new_chat)
    async def _new_chat():
        topic[0] = None
        await clear_chat()

    @chat.on_user_submit
    async def _answer(user_input: str, attachments: list):
        # Čatā redzams lietotāja teksts; MI saņem to kopā ar piezīmi par atvērto skriptu (un ekrānšāviņus)
        with reactive.isolate():
            key = subject()
        await follow_topic(key, user_input or "Ekrānšāviņš pielikumā.")
        with reactive.isolate():
            note = open_script_note()
        images = [content_image_url(a.data_url) for a in attachments or [] if a.mime in IMAGE_TYPES]
        response = await client.stream_async(f"{note}\n\n{user_input or 'Ekrānšāviņš pielikumā.'}", *images,
                                             content="all")
        await chat.append_message_stream(response)

    @reactive.effect
    @reactive.event(input.man_ai)
    async def _manual_with_ai():
        if not manual.from_form():
            return
        st = manual.state()
        with reactive.isolate():
            key = subject()
        await follow_topic(key)  # cits produkts — iepriekšējā saruna tiek notīrīta pirms lūguma
        # Atbilde uzreiz (bez MI izsaukuma): saite un lūgums iedot ekrānšāviņu
        await chat.append_message(
            f"Bankas lapu aizsargā robotu pārbaude, tāpēc likmes ievadīsim kopā. Atver saiti: [{st['row']['url']}]"
            f"({st['row']['url']}) un iedod man likmju tabulas ekrānšāviņu (poga „+” vai Ctrl+V čata laukā; der arī "
            "nokopēts teksts) — tad es izveidošu likmju saturu laukos pa kreisi.")

    def site_test() -> None:
        with reactive.isolate():
            st = manual.state()
        if st is None:
            return
        row = st["row"]
        how = ("ar new_script (bank, product, segment, regcode, url, variant no šī produkta)" if st["new_row"] else
               f"ar write_script(name=\"{row['skripts']}\") — produkts jau ir sarakstā")
        chat.update_user_input(value=(
            f"Lūdzu, pārbaudi, vai bankas lapa {row['url']} atveras bez robotu pārbaudes (fetch_page; ja vajag — "
            f"browser=true). Ja likmes ir redzamas, pasaki to un piedāvā uzrakstīt skriptu {row['skripts']}.py "
            f"({st['label']}, paveids „{st['values'][0]}”); ja piekrītu — izveido to {how} un notestē. "
            "Ja lapu aizsargā robotu pārbaude, pasaki to un palūdz man likmju tabulas ekrānšāviņu."), submit=True)

    @reactive.effect
    @reactive.event(input.man_site)
    def _site_test():
        if manual.from_form():
            site_test()

    @reactive.effect
    @reactive.event(input.man_script_ai)
    async def _script_from_manual():
        """Manuālās ievades logā „Izveidot skriptu ar MI”: skripts uzreiz atveras labošanai (manuālā ievade
        aizveras), un MI lūdz to uzrakstīt un notestēt — varbūt lapa tomēr atveras skriptam."""
        st = manual.state()
        if st is None:
            return
        row = st["row"]
        try:
            variant = input.man_variant().strip()
        except SilentException:
            variant = ""
        variant = variant or st["values"][0]
        try:
            if st["new_row"]:  # jauna banka — skripts kopā ar produktu (ar izvēlētajām rezultātu tabulām)
                bank = (st.get("form") or {}).get("bank") or row["skripts"].rsplit("_", 1)[0]
                name = api.open_new(bank, row["produkts"], dict(row), origin="new_mi", paveids=variant)
            else:
                name = row["skripts"]
                api.open_existing(f"scrapers/{name}.py", origin="mi")
        except Exception as e:  # aizņemts, nav vārda vai VM kļūda — paziņojums, nevis lietotnes kļūda
            ui.notification_show(str(e), type="warning", duration=10)
            return
        await follow_topic(name)
        chat.update_user_input(value=(
            f"Lūdzu, uzraksti skrāpēšanas skriptu {name}.py (tas jau atvērts redaktorā labošanai) produktam "
            f"{st['label']}: segments {row['segments']}, saite {row['url']}, paveids (PAVEIDS) „{variant}”. "
            "Līdz šim likmes ievadītas manuāli, jo lapā traucēja robotu pārbaude. Atver lapu ar fetch_page (ja "
            "atteic vai likmju nav — browser=true); ja skripts jau ir, vispirms read_script. Uzraksti pilnu skriptu "
            f"ar write_script(name=\"{name}\") un notestē ar test_script. Ja arī ar pārlūku lapu atvērt nevar, "
            "pasaki to — tad likmes ievadīšu manuāli (skripta logā „Ievadīt likmes manuāli”)."), submit=True)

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
            ui.notification_show("Vispirms spied „Apskatīt/labot skriptu” tabulas rindā", type="warning")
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
                api.open_existing(rel, origin="mi")
            except Exception as e:  # aizņemts, nav vārda vai VM kļūda — paziņojums, nevis lietotnes kļūda
                ui.notification_show(str(e), type="warning")
                return
        errors = status[(status["skripts"] == name[:-3]) & (status["statuss"] == "kļūda")]
        reason = (f" Pēdējā skrāpēšanas notikumā kļūda: {errors.iloc[0]['kļūda']}" if not errors.empty else "")
        chat.update_user_input(value=f"Lūdzu, salabo skriptu {name} (tas jau atvērts redaktorā labošanai).{reason}",
                               submit=True)

    return site_test
