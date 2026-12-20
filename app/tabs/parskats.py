"""Cilne „Skriptu iedarbināšana virtuālajā mašīnā (VM)”: katras bankas pēdējais statuss, kļūdas un skrāpēšanas palaišana VM (12., 13., 18.)."""
import json
import time

import pandas as pd

from shiny import module, reactive, render, ui

import bank_rows
import excel_grid
import vm_data
import vm_files
from scrapers.models import STATUS_ROBOT
from .common import Ctx, call, loading, need_vm, status_class

COLUMNS = ["banka", "produkts", "segments", "valsts", "skripts", "statuss", "likmju_skaits", "laiks"]

# Skrāpēšanas animācija: grābeklis grābj likmes kaudzē (kustība — styles.css, .rake-*)
RAKE_SVG = """<svg class="rake-anim" viewBox="0 0 240 76" width="190" height="60" role="img"
  aria-label="Grābeklis grābj likmes">
  <line x1="4" y1="70" x2="236" y2="70" class="rake-ground"/>
  <g class="rake-pile">
    <text x="196" y="68">2.75%</text><text x="202" y="56">3.1%</text><text x="198" y="44">1.5%</text>
  </g>
  <text class="rake-item d1" x="62" y="68">%</text>
  <text class="rake-item d2" x="86" y="68">2.4</text>
  <text class="rake-item d3" x="112" y="68">%</text>
  <text class="rake-item d4" x="134" y="68">1.9</text>
  <g class="rake-tool">
    <line x1="64" y1="6" x2="40" y2="61" class="rake-handle"/>
    <rect x="20" y="60" width="38" height="4" rx="1" class="rake-head"/>
    <path d="M23 64v7M29 64v7M35 64v7M41 64v7M47 64v7M53 64v7" class="rake-tines"/>
  </g>
</svg>"""


def line_kind(line: str, prev: str) -> str:
    """Kopsavilkuma rindas krāsa: kļūdainie skripti un Excel kļūme — sarkanā, izveidots Excel — zaļā."""
    if line.startswith(("Neizdevās:", "Excel fails netika izveidots")) or line.lstrip().startswith("✗"):
        return "summary-bad"
    if line.startswith("Excel fails izveidots"):
        return "summary-good"
    # Teksts pēc „Neizdevās:” bloka (piem., garš kļūdas turpinājums) paliek tajā pašā krāsā, līdz tukšai rindai
    return prev if prev and line.strip() and not line.lstrip().startswith("✓") else ""


def excel_line(text: str) -> str:
    """Kopsavilkuma rinda par Excel failu („Excel fails izveidots …” / „… netika izveidots …”) vai ""."""
    return next((ln for ln in text.splitlines() if ln.startswith("Excel fails")), "")


def summary_view(text: str):
    """Kopsavilkuma teksts, kurā kļūdas daļas izceltas ar krāsu."""
    groups: list[tuple[str, list[str]]] = []
    kind = ""
    for line in text.splitlines():
        kind = line_kind(line, kind)
        if groups and groups[-1][0] == kind:
            groups[-1][1].append(line)
        else:
            groups.append((kind, [line]))
    # pre-wrap tikai iekšējām daļām (ārējā HTML atstarpes būtu redzamas kā tukšas rindas);
    # tukšai rindai vajag saturu, citādi atstarpe starp daļām pazūd
    return ui.div(*(ui.div("\n".join(lines) or "​", class_=f"summary-box {kind}".strip())
                    for kind, lines in groups), class_="mt-2")


def rake(title: str, note: str):
    """Grābekļa animācija ar virsrakstu un paskaidrojumu."""
    return ui.div(ui.HTML(RAKE_SVG), ui.div(ui.strong(title), ui.br(), ui.span(note, class_="status-muted small")),
                  class_="d-flex flex-wrap align-items-center gap-2 mb-2")


@module.ui
def tab_ui():
    return ui.layout_columns(
        ui.card(
            ui.card_header("Skrāpēšana VM"),
            ui.output_ui("run_state"),
            ui.div(ui.input_action_button("reload", "Pārlādēt", class_="btn-outline-secondary"),
                   ui.input_action_button("run_all", "Palaist visas bankas", class_="btn-primary"),
                   class_="d-flex gap-2"),
            ui.p("Tiek palaisti tikai produkti, kas ir rezultātu tabulās (tāpat kā iknedēļas skrāpēšanas notikumā). Produktus cilnē "
                 "„Skripti neietekmē rezultātu tabulas” var palaist ar roku sadaļā „Veikt izmaiņas” → „Banku produkti”.",
                 class_="status-muted small mt-2"),
        ),
        ui.card(ui.card_header("Pēdējā skrāpēšanas notikuma kopsavilkums"),
                loading("Ielādē kopsavilkumu no VM…", module.resolve_id("summary")), ui.output_ui("summary"),
                # tas pats fails, kas cilnē „Faili” saraksta pirmais (Excel ir tikai pēc pilnīgi veiksmīgas skrāpēšanas)
                ui.div(ui.download_button("download_excel", "Lejupielādēt pēdējo veiksmīgo Excel failu",
                                          class_="btn-outline-primary"), class_="mt-2")),
        ui.card(
            ui.card_header("Skrāpēšanas skriptu pēdējais statuss"),
            ui.output_ui("no_vm"),
            loading("Ielādē skriptu statusu no VM…", module.resolve_id("status_table")),
            ui.div(ui.output_ui("status_table"), class_="excel-grid"),  # filtri kolonnu virsrakstos, kā Excel
            ui.output_ui("hidden_note"),
            ui.output_ui("details"),
        ),
        col_widths=[5, 7, 12],
    )


@module.server
def tab_server(input, output, session, ctx: Ctx):
    running = reactive.Value(False)
    started = [0.0]  # palaišanas laiks (time.monotonic)
    all_banks = [""]  # ja palaistas visas bankas — iepriekšējā kopsavilkuma laiks (lai atpazītu jauno)
    one_row: list[dict | None] = [None]  # ja palaista viena rinda — {"regcode", "script"}
    log_start: list[int | None] = [None]  # žurnāla garums palaišanas brīdī (None — skrāpēšanu sāka cits, piem., cron)

    @reactive.calc
    def all_status():
        ctx.refresh()
        input.reload()
        if not ctx.vm:
            return None
        df = call(vm_data.latest_status, ctx.vm)
        sheets = call(vm_files.read_sheets, ctx.vm)
        if df is None or sheets is None:
            return None
        if df.empty:
            return df, df
        # Rindas bez Excel lapas ar kļūdu tabulā nerāda: visu banku skrāpēšanas notikums tās neskrāpē, Excel tās neietekmē
        hidden = df.apply(lambda r: r["statuss"] == "kļūda" and not bank_rows.row_sheets(r, sheets[0]), axis=1)
        return df[~hidden].reset_index(drop=True), df[hidden]

    def status():
        found = all_status()
        return None if found is None else found[0]

    @reactive.effect
    def _check_running():  # sākumā un pēc „Pārlādēt” — varbūt skrāpēšanas notikums jau notiek (piem., cron)
        input.reload()
        if ctx.vm and ctx.opened("parskats"):  # pārbauda, kad cilni atver
            running.set(bool(call(vm_data.is_running, ctx.vm)))

    @reactive.effect
    def _poll():
        if not running():
            return
        reactive.invalidate_later(5)
        if time.monotonic() - started[0] < 4:  # process VM var vēl nebūt sācies
            return
        if call(vm_data.is_running, ctx.vm) is False:
            running.set(False)
            log_start[0] = None
            ctx.bump()
            if all_banks[0]:
                show_result(all_banks[0])
                all_banks[0] = ""
            elif one_row[0]:
                show_row_result(one_row[0])
                one_row[0] = None
            else:
                ui.notification_show("Skrāpēšana VM pabeigta — statuss atjaunots", type="message")

    def show_result(previous: str) -> None:
        """Logs pēc „Palaist visas bankas”: kopsavilkuma temats un vai Excel fails izveidots."""
        data = call(vm_data.summary, ctx.vm) or {}
        if not data or data.get("laiks", "") == previous:  # kopsavilkums nav atjaunots — skrāpēšana neizdevās līdz galam
            title, ok = "Skrāpēšana beidzās bez kopsavilkuma", False
            excel = ui.div("Excel fails netika izveidots. Iemesls — VM žurnālā logs/run_all.log.", class_="error-box")
            body = None
        else:
            text = data.get("teksts", "")
            title = data.get("temats", "")
            line = excel_line(text)
            ok = line.startswith("Excel fails izveidots")
            excel = ui.div(line or "Excel fails netika izveidots.", class_="ok-box" if ok else "error-box")
            body = ui.tags.details(ui.tags.summary("Viss kopsavilkums"), summary_view(text))
        title = ui.div(title, class_=None if ok else "summary-bad")  # bez Excel — virsraksts sarkanā fonā
        ui.modal_show(ui.modal(excel, body, title=title, easy_close=True, size="l",
                               footer=ui.modal_button("Labi")))

    def show_row_result(run: dict) -> None:
        """Logs pēc rindas „Palaist VM”: katras palaistās rindas statuss un kļūdas teksts."""
        df = call(vm_data.latest_status, ctx.vm)
        rows = (df[(df["regcode"] == run["regcode"]) & (df["skripts"] == run["script"])]
                if df is not None and not df.empty else pd.DataFrame())
        items = [ui.tags.li(ui.strong(f"{r['banka'] or r['regcode']} ({r['produkts']}, {r['segments']}): "),
                            ui.span(r["statuss"], class_=status_class(r["statuss"])),
                            ui.div(r["kļūda"], class_="error-box mt-1") if r["statuss"] == "kļūda" and r["kļūda"] else None)
                 for _, r in rows.iterrows()]
        failed = any(r["statuss"] == "kļūda" for _, r in rows.iterrows())
        all_ok = not rows.empty and all(r["statuss"] == "izdevās" for _, r in rows.iterrows())
        head = (ui.div(ui.strong("Skrāpēšana pabeigta ar kļūdu."), class_="error-box mb-2") if failed else
                ui.p(ui.strong("Skrāpēšana pabeigta veiksmīgi."), class_="status-ok mb-2") if all_ok else
                ui.p(ui.strong("Skrāpēšana pabeigta."), class_="mb-2"))
        ui.modal_show(ui.modal(
            head, ui.tags.ul(*items) if items else ui.p("Produkta statuss nav atrasts.", class_="status-muted"),
            ui.p("Statuss tabulā ir atjaunots.", class_="status-muted small"),
            title=f"Skrāpēšana VM — {run['script']}.py", easy_close=True, footer=ui.modal_button("Labi")))

    def start(regcode: str = "", script: str = "") -> None:
        if not ctx.vm:
            return
        if call(vm_data.is_running, ctx.vm):
            ui.notification_show("Skrāpēšana VM jau notiek — pagaidi, līdz tā beidzas", type="warning")
            return
        previous = "" if regcode else ((call(vm_data.summary, ctx.vm) or {}).get("laiks") or "-")
        log_start[0] = call(vm_data.log_size, ctx.vm)  # logā — tikai šīs skrāpēšanas žurnāla rindas
        if call(vm_data.start_run, ctx.vm, regcode, script):
            started[0] = time.monotonic()
            all_banks[0] = previous
            one_row[0] = {"regcode": regcode, "script": script} if regcode else None
            running.set(True)
            # gaita atsevišķā logā; beigās tajā vietā atveras rezultāts (show_result / show_row_result)
            show_progress()

    def show_progress() -> None:
        row = one_row[0]
        title = f"Skrāpēšana VM — {row['script']}.py" if row else "Skrāpēšana VM"
        ui.modal_show(ui.modal(
            rake("Notiek skrāpēšana…" if row else "Notiek visu banku skrāpēšana…",
                 "Logu var aizvērt — skrāpēšana turpināsies, un beigās atvērsies rezultāts. "
                 "Žurnāla pēdējās rindas zemāk."),
            ui.output_ui("run_log"), title=title, size="l",
            footer=ui.modal_button("Aizvērt (skrāpēšana turpināsies)")))

    @reactive.effect
    @reactive.event(input.show_run)
    def _show_run():
        if running():
            show_progress()

    @reactive.effect
    @reactive.event(input.run_all)
    def _run_all():
        start()

    @reactive.effect
    @reactive.event(input.row_run)
    def _run_row():  # rindas poga „Palaist VM”
        df, n = status(), input.row_run()
        if df is not None and 0 <= n < len(df) and df.iloc[n]["statuss"] != STATUS_ROBOT:
            start(df.iloc[n]["regcode"], df.iloc[n]["skripts"])

    @render.ui
    def run_state():
        if need_vm(ctx):
            return ui.p("VM nav pieslēgta.", class_="status-muted")
        if not running():
            return ui.p("Šobrīd skrāpēšana nenotiek.", class_="status-muted")
        # Gaita ir logā (žurnāls vienlaikus var būt tikai vienā vietā)
        if all_banks[0] or one_row[0]:
            text = (f"Notiek skrāpēšana ({one_row[0]['script']}.py)…" if one_row[0]
                    else "Notiek visu banku skrāpēšana…")
            return ui.div(ui.p(ui.strong(text)),
                          ui.input_action_button("show_run", "Rādīt skrāpēšanas gaitu", class_="btn-outline-primary btn-sm mb-2"))
        # Skrāpēšanu sāka cits (piem., cron) — animācija nepārzīmējas (citādi sāktos no jauna); žurnāls atjaunojas atsevišķi
        return ui.div(rake("Notiek skrāpēšana…", "žurnāla pēdējās rindas zemāk"), ui.output_ui("run_log"))

    @render.ui
    def run_log():
        if not running():
            return None
        reactive.invalidate_later(5)
        text = call(vm_data.log_tail, ctx.vm, since=log_start[0])
        return ui.div(text or "Skrāpēšana sākas…", class_="log-box")

    @render.ui
    def summary():
        ctx.refresh()
        input.reload()
        if not ctx.vm:
            return None
        data = call(vm_data.summary, ctx.vm)
        if not data:
            return ui.p("Kopsavilkuma vēl nav — VM vēl nav palaista.", class_="status-muted")
        email = data.get("epasts", "")
        email_text = f"E-pasts: {email}" + (f" — {data['epasta_kļūda']}" if data.get("epasta_kļūda") else "")
        text = data.get("teksts", "")
        no_excel = "nav izveidots" in data.get("temats", "") or excel_line(text).startswith("Excel fails netika")
        # Redzams temats un rinda par Excel failu; pārējais (katra rinda, brīdinājumi) — sakļauts, lai skats kompakts
        line = excel_line(text)
        return ui.div(ui.div(ui.strong(data.get("temats", "")), class_="summary-bad" if no_excel else None),
                      ui.div(line, class_="summary-box mt-2 " + ("summary-bad" if no_excel else "summary-good"))
                      if line else None,
                      ui.tags.details(ui.tags.summary("Detalizēts kopsavilkums", class_="mt-2"), summary_view(text)),
                      ui.p(email_text, class_="status-ok mt-2" if email == "nosūtīts" else "status-muted mt-2"))

    @render.ui
    def no_vm():
        return need_vm(ctx)

    def latest_excel() -> str:
        files = call(vm_data.excel_files, ctx.vm) if ctx.vm else None
        return files[0] if files else ""

    @render.download_button(filename=lambda: latest_excel() or "likmes.xlsx")
    def download_excel():
        name = latest_excel()
        if not name:
            ui.notification_show("VM vēl nav neviena veiksmīgi izveidota Excel faila", type="warning")
            return
        data = call(ctx.vm.read_bytes, f"output/{name}")
        if data:
            yield data

    picked = reactive.Value(None)  # rinda, kurai zem tabulas redzama kļūda un palaišana (vm_data.ROW_KEY vērtības)
    pick_id, run_id = module.resolve_id("row_pick"), module.resolve_id("row_run")

    @render.ui
    def status_table():
        """Tabula ar Excel filtru katrā kolonnā (filtrē pārlūkā); rindu izvēlas ar pogu „Apskatīt”."""
        df = status()
        if df is None:
            return None
        def button(label: str, input_id: str, n: int, cls: str, title: str):
            return ui.tags.button(label, type="button", class_=f"btn btn-sm {cls} row-btn", title=title,
                                  onclick=f"Shiny.setInputValue({json.dumps(input_id)}, {n}, {{priority: 'event'}})")
        actions = [ui.div(button("Apskatīt", pick_id, n, "btn-outline-secondary", "Kļūdas teksts un produkta dati"),
                          # „Traucē robots” — likmes ievada manuāli, skriptu VM nepalaiž, tāpēc pogas nav
                          None if df.iloc[n]["statuss"] == STATUS_ROBOT else
                          button("Palaist VM", run_id, n, "btn-outline-primary",
                                 "Palaist skrāpēšanu VM tikai šim produktam (rezultātu tabulas netiek veidotas)"),
                          class_="d-flex gap-1")
                   for n in range(len(df))]
        return excel_grid.table(df[COLUMNS].rename(columns={"produkts": "produkta veids"}), key="vm_status", actions=actions,
                                numbers=[COLUMNS.index("likmju_skaits")], colors={"statuss": bank_rows.STATUS_COLORS})

    @reactive.effect
    @reactive.event(input.row_pick)
    def _pick():
        df, n = status(), input.row_pick()
        if df is not None and 0 <= n < len(df):
            picked.set(tuple(df.iloc[n][vm_data.ROW_KEY]))

    @render.ui
    def hidden_note():
        found = all_status()
        if found is None or found[1].empty:
            return None
        names = ", ".join(f"{r['banka']} ({r['skripts']}.py)" for _, r in found[1].iterrows())
        return ui.p(f"Nav parādīti {len(found[1])} produkti ar kļūdu, kas nav nevienā rezultātu tabulā: {names}. "
                    "Tās redzamas sadaļā „Veikt izmaiņas” → „Banku produkti” → „Skripti neietekmē rezultātu tabulas”.",
                    class_="status-muted small mt-2")

    def selected_row():
        """Izvēlētā rinda pēc atslēgas (pēc pārlādes rindu secība var mainīties)."""
        df, key = status(), picked()
        if df is None or key is None:
            return None
        hits = df[(df[vm_data.ROW_KEY] == pd.Series(key, index=vm_data.ROW_KEY)).all(axis=1)]
        return None if hits.empty else hits.iloc[0]

    @render.ui
    def details():
        row = selected_row()
        if row is None:
            return ui.p("Spied „Apskatīt” tabulas rindā, lai redzētu kļūdas tekstu; „Palaist VM” — skrāpēšana tikai šim produktam.",
                        class_="status-muted mt-2")
        parts = [
            ui.h6(f"{row['banka']} — {row['produkts']}, {row['segments']}"),
            ui.p("Statuss: ", ui.span(row["statuss"], class_=status_class(row["statuss"])),
                 f" · {row['laiks']}" if row["laiks"] else "", " · skripts ", ui.code(f"{row['skripts']}.py"),
                 " · ", ui.a("bankas lapa", href=row["saite"], target="_blank")),
        ]
        if row["kļūda"]:
            parts.append(ui.div(row["kļūda"], class_="error-box"))
        return ui.div(*parts, class_="mt-3")
