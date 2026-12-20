"""Tabula kā Excel lapa ar automātisko filtru: katras kolonnas virsrakstā poga ▾ ar vērtību sarakstu.

Filtrēšana notiek pārlūkā (www/excel_filter.js), tāpēc rindu pogas un to numuri nemainās. Filtri tiek
atcerēti katrai tabulai (key, piem., cilnes nosaukums) arī pēc tabulas pārzīmēšanas.
"""
import pandas as pd
from htmltools import Tag, tags

ACTIONS = "Darbības"


def _classes(*names: str | None) -> str | None:
    return " ".join(n for n in names if n) or None


def table(df: pd.DataFrame, key: str, actions: list | None = None, numbers: list[int] | None = None,
          colors: dict[str, dict[str, str]] | None = None, groups: list[tuple[str, int]] | None = None,
          merged: list[str] | None = None, actions_last: bool = False,
          row_colors: list[str | None] | None = None) -> Tag:
    """df — šūnu teksts; actions — pogas katrai rindai (pirmā kolonna, bez filtra);
    numbers — kolonnu numuri df, kas līdzināti pa labi; colors — {kolonna: {vērtība: fona krāsa}};
    groups — virsraksti virs kolonnām [(teksts, df kolonnu skaits)], pirmajai grupai pieder arī pogu kolonna;
    grupas tiek iekrāsotas (xf-g0, xf-g1) un atdalītas ar biezāku līniju;
    merged — kolonnas (pēc kārtas no kreisās), kurās atkārtota vērtība netiek rādīta, kā apvienotās šūnas;
    actions_last — pogu kolonna pēdējā (bez grupām); row_colors — katras rindas fona krāsa (vai None)."""
    numbers, colors, merged = set(numbers or []), colors or {}, set(merged or [])
    group_of, starts = [], set()  # katras df kolonnas grupas nr. un grupu pirmās kolonnas
    for g, (_, size) in enumerate(groups or []):
        starts.add(len(group_of))
        group_of += [g] * size
    group_of += [None] * (len(df.columns) - len(group_of))

    def cls(i: int, *extra: str | None) -> str | None:  # grupas krāsa un atdalītājs (ne pirmajai grupai)
        g = group_of[i]
        return _classes(f"xf-g{g}" if g is not None else None, "xf-split" if i in starts and i else None, *extra)

    first = actions is not None and not actions_last
    action_head = [tags.th(ACTIONS, class_=_classes("xf-actions", "xf-g0" if groups else None))] if actions is not None else []
    head = action_head if first else []
    head += [tags.th(tags.span(str(c)), tags.button("▾", type="button", class_="xf-btn",
                                                     title=f"Filtrēt kolonnu „{c}”"),
                     class_=cls(i, "xf-merged" if c in merged else None), **{"data-col": str(c)})
             for i, c in enumerate(df.columns)]
    head += action_head if actions is not None and actions_last else []
    head_rows = [tags.tr(*head)]
    if groups:
        extra = 1 if actions is not None else 0  # pogu kolonna — pirmajā grupā
        head_rows.insert(0, tags.tr(*[
            tags.th(label, colspan=size + (extra if g == 0 else 0), class_=_classes(f"xf-g{g}", "xf-split" if g else None))
            for g, (label, size) in enumerate(groups)], class_="xf-groups"))
    body = []
    for n, row in enumerate(df.itertuples(index=False)):
        cells = [tags.td(actions[n], class_="xf-actions")] if first else []
        for i, (column, value) in enumerate(zip(df.columns, row)):
            text = "" if value is None or (isinstance(value, float) and pd.isna(value)) else str(value)
            color = colors.get(column, {}).get(text)
            cells.append(tags.td(text, class_=_classes("num" if i in numbers else None,
                                                       "xf-split" if i in starts and i else None),
                                 style=f"background-color: {color}" if color else None))
        if actions is not None and actions_last:
            cells.append(tags.td(actions[n], class_="xf-actions"))
        color = row_colors[n] if row_colors else None
        body.append(tags.tr(*cells, style=f"background-color: {color}" if color else None))
    return tags.div(
        tags.div(tags.table(tags.thead(*head_rows), tags.tbody(*body), class_="xf-table", **{"data-key": key}),
                 class_="xf-wrap"),
        tags.div(class_="xf-count"),  # „Rādītas N no M rindām” (aizpilda excel_filter.js)
        tags.p("Tabulā nav rindu.", class_="status-muted small mt-2") if df.empty else None,
    )
