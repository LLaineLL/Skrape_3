"""Likmju izmaiņas starp skrāpēšanas notikumiem un grafiks (16. funkcija).

Salīdzina katras bankas produkta/segmenta pēdējo skrāpēšanas notikumu ar iepriekšējo, kurā šī rinda
tika skrāpēta (arī tad, ja starplaikā bija vienas bankas skrāpēšanas notikumi).
"""
import pandas as pd
import plotly.graph_objects as go

GROUP = ["regcode", "segments", "produkts"]
CHANGE_COLUMNS = ["banka", "produkts", "segments", "paveids", "termiņš", "iepriekš", "tagad",
                  "izmaiņa", "iepriekšējais datums", "pēdējais datums", "statuss"]
CHANGED, NEW, REMOVED, SAME = "mainījusies", "jauna", "vairs nav", "bez izmaiņām"


def _term(value) -> str:
    return "—" if pd.isna(value) else f"{int(value)} mēn."


def rate_changes(rates: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for _, group in rates.groupby(GROUP, sort=True):
        times = sorted(group["laiks"].unique())
        if len(times) < 2:
            continue  # nav ar ko salīdzināt
        prev_t, last_t = times[-2], times[-1]
        g = group.assign(term=group["termiņš_mēn"].fillna(0).astype(int))  # krājkontiem termiņš 0
        prev = g[g["laiks"] == prev_t].set_index("term")["likme"]
        last = g[g["laiks"] == last_t].set_index("term")["likme"]
        info = g[g["laiks"] == last_t].iloc[0]
        for term in sorted(set(prev.index) | set(last.index)):
            old, new = prev.get(term), last.get(term)
            if old is None:
                state = NEW
            elif new is None:
                state = REMOVED
            else:
                state = CHANGED if round(float(new) - float(old), 4) != 0 else SAME
            rows.append({
                "banka": info["banka"], "produkts": info["produkts"], "segments": info["segments"],
                "paveids": info["paveids"], "termiņš": _term(term or None),
                "iepriekš": old, "tagad": new,
                "izmaiņa": round(float(new) - float(old), 2) if old is not None and new is not None else None,
                "iepriekšējais datums": pd.Timestamp(prev_t).strftime("%Y-%m-%d"),
                "pēdējais datums": pd.Timestamp(last_t).strftime("%Y-%m-%d"),
                "statuss": state,
            })
    return pd.DataFrame(rows, columns=CHANGE_COLUMNS)


def series_choices(rates: pd.DataFrame) -> dict[str, str]:
    """Izvēlnei: {"regcode|segments|produkts": "Banka — produkts, segments"}."""
    first = rates.drop_duplicates(GROUP).sort_values(["banka", "produkts", "segments"])
    return {f"{r.regcode}|{r.segments}|{r.produkts}": f"{r.banka} — {r.produkts}, {r.segments}"
            for r in first.itertuples()}


def chart_html(rates: pd.DataFrame, key: str) -> str:
    """Likmju vēstures līniju grafiks (viena līnija katram termiņam). Plotly JS ielādē lapa."""
    regcode, segment, product = key.split("|")
    part = rates[(rates["regcode"] == regcode) & (rates["segments"] == segment)
                 & (rates["produkts"] == product)].sort_values("laiks")
    fig = go.Figure()
    for term, line in part.groupby(part["termiņš_mēn"].fillna(0).astype(int), sort=True):
        fig.add_trace(go.Scatter(x=line["laiks"], y=line["likme"], mode="lines+markers",
                                 name=_term(term or None)))
    times = sorted(part["laiks"].unique())
    # Ja skrāpēšanas notikumu maz, atzīmes tieši pie tiem (citādi Plotly atkārto vienu datumu vairākas reizes)
    ticks = dict(tickmode="array", tickvals=times) if len(times) <= 12 else {}
    fig.update_layout(height=380, margin=dict(l=40, r=20, t=30, b=40), yaxis_title="Likme, %",
                      legend_title="Termiņš", template="plotly_white", hovermode="x unified",
                      xaxis=dict(tickformat="%Y-%m-%d", hoverformat="%Y-%m-%d %H:%M", **ticks))
    return fig.to_html(full_html=False, include_plotlyjs=False, config={"displaylogo": False})
