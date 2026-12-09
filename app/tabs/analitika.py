"""Cilne „Analītika”: likmju izmaiņas pret iepriekšējo skrāpēšanas notikumu un vēstures grafiks (16.)."""
from shiny import module, reactive, render, ui

import analytics
import vm_data
from .common import Ctx, call, need_vm


@module.ui
def tab_ui():
    return ui.layout_columns(
        ui.card(
            ui.card_header("Izmaiņas salīdzinājumā ar iepriekšējo skrāpēšanas notikumu"),
            ui.output_ui("no_vm"),
            ui.input_switch("only_changes", "Rādīt tikai izmaiņas", value=True),
            ui.output_ui("changes_info"),
            ui.output_data_frame("changes"),
        ),
        ui.card(
            ui.card_header("Likmju vēsture"),
            ui.input_select("series", "Banka un produkts", choices={}, width="100%"),
            ui.output_ui("chart"),
        ),
        col_widths=[12, 12],
    )


@module.server
def tab_server(input, output, session, ctx: Ctx):
    @reactive.calc
    def rates():
        ctx.refresh()
        return call(vm_data.all_rates, ctx.vm) if ctx.vm else None

    @reactive.calc
    def changes_df():
        df = rates()
        return None if df is None else analytics.rate_changes(df)

    @reactive.effect
    def _series_choices():
        df = rates()
        if df is not None and not df.empty:
            ui.update_select("series", choices=analytics.series_choices(df))

    @render.ui
    def no_vm():
        return need_vm(ctx)

    @render.ui
    def changes_info():
        df = changes_df()
        if df is None:
            return None
        if df.empty:
            return ui.p("Vēl nav ar ko salīdzināt — vajadzīgi vismaz divi skrāpēšanas notikumi.", class_="status-muted")
        changed = (df["statuss"] != analytics.SAME).sum()
        if not changed:
            return ui.p(f"Kopš iepriekšējā skrāpēšanas notikuma neviena likme nav mainījusies ({len(df)} likmes salīdzinātas).",
                        class_="status-ok")
        return ui.p(f"Mainījušās, jaunas vai izņemtas likmes: {changed} no {len(df)}.")

    @render.data_frame
    def changes():
        df = changes_df()
        if df is None or df.empty:
            return None
        if input.only_changes():
            df = df[df["statuss"] != analytics.SAME]
        if df.empty:
            return None  # paskaidrojums ir changes_info
        df = df.reset_index(drop=True)
        up = [i for i, v in enumerate(df["izmaiņa"]) if v is not None and v == v and v > 0]
        down = [i for i, v in enumerate(df["izmaiņa"]) if v is not None and v == v and v < 0]
        styles = [{"rows": up, "cols": [7], "style": {"color": "#1e7b34", "font-weight": "600"}},
                  {"rows": down, "cols": [7], "style": {"color": "#b42318", "font-weight": "600"}}]
        return render.DataGrid(df, width="100%", styles=[s for s in styles if s["rows"]])

    @render.ui
    def chart():
        df = rates()
        key = input.series()
        if df is None or df.empty or not key:
            return ui.p("Nav datu grafikam.", class_="status-muted")
        return ui.HTML(analytics.chart_html(df, key))
