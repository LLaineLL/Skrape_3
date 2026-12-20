"""Cilne „Faili”: Excel (tikai veiksmīgie pilnie skrāpēšanas notikumi) un vēstures CSV lejupielāde (15.)."""
from shiny import module, reactive, render, ui

import vm_data
from .common import Ctx, call, loading, need_vm


@module.ui
def tab_ui():
    return ui.layout_columns(
        ui.card(
            ui.card_header("Excel fails"),
            ui.output_ui("no_vm"),
            ui.p("Excel tiek izveidots tikai tad, ja skrāpēšana izdevusies visām bankām, kuru likmes nonāk "
                 "rezultātu tabulās (produkti cilnē „Skripti neietekmē rezultātu tabulas” netiek palaisti un to neaptur). "
                 "Pirmais sarakstā ir pēdējais veiksmīgais fails.", class_="status-muted"),
            loading("Ielādē failu sarakstu no VM…", module.resolve_id("file_count")),
            ui.output_ui("file_count"),
            ui.input_select("excel", "Fails", choices=[], width="100%"),
            ui.download_button("download_excel", "Lejupielādēt Excel", class_="btn-primary"),
        ),
        ui.card(
            ui.card_header("Vēstures CSV"),
            ui.p("Katra skrāpēšanas notikuma likmes (arī tad, ja kādai bankai neizdevās) vai banku statuss.",
                 class_="status-muted"),
            ui.input_select("run", "Skrāpēšanas notikums", choices=[], width="100%"),
            ui.input_radio_buttons("kind", None, {"likmes": "Likmes", "statuss": "Statuss"}, inline=True),
            ui.download_button("download_csv", "Lejupielādēt CSV", class_="btn-outline-primary"),
        ),
        col_widths=[6, 6],
    )


@module.server
def tab_server(input, output, session, ctx: Ctx):
    @reactive.calc
    def lists():
        ctx.refresh()
        if not ctx.vm or not ctx.opened("faili"):  # sarakstu lasa, kad cilni atver
            return None
        return call(vm_data.excel_files, ctx.vm) or [], call(vm_data.run_stamps, ctx.vm) or []

    @reactive.effect
    def _choices():
        found = lists()
        if found is None:
            return
        ui.update_select("excel", choices=found[0])
        ui.update_select("run", choices={s: vm_data.stamp_label(s) for s in reversed(found[1])})

    @render.ui
    def file_count():  # arī pazīme, ka saraksts nolasīts (paslēpj smilšu pulksteni)
        found = lists()
        if found is None:
            return None
        return ui.p(f"VM ir Excel failu: {len(found[0])}; skrāpēšanas notikumu vēsturē: {len(found[1])}.",
                    class_="small mb-1")

    @render.ui
    def no_vm():
        return need_vm(ctx)

    @render.download_button(filename=lambda: input.excel() or "likmes.xlsx")
    def download_excel():
        if ctx.vm and input.excel():
            data = call(ctx.vm.read_bytes, f"output/{input.excel()}")
            if data:
                yield data

    @render.download_button(filename=lambda: f"{input.kind()}_{input.run()}.csv")
    def download_csv():
        if ctx.vm and input.run():
            data = call(ctx.vm.read_bytes, f"{vm_data.HISTORY_DIR}/{input.kind()}_{input.run()}.csv")
            if data:
                yield data
