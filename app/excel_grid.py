"""Tabula kā Excel lapa ar automātisko filtru: katras kolonnas virsrakstā poga ▾ ar vērtību sarakstu.

Filtrēšana notiek pārlūkā (www/excel_filter.js), tāpēc rindu pogas un to numuri nemainās. Filtri tiek
atcerēti katrai tabulai (key, piem., cilnes nosaukums) arī pēc tabulas pārzīmēšanas.
"""
import pandas as pd
from htmltools import Tag, tags

ACTIONS = "Darbības"


def table(df: pd.DataFrame, key: str, actions: list | None = None, numbers: list[int] | None = None,
          colors: dict[str, dict[str, str]] | None = None) -> Tag:
    """df — šūnu teksts; actions — pogas katrai rindai (pirmā kolonna, bez filtra);
    numbers — kolonnu numuri df, kas līdzināti pa labi; colors — {kolonna: {vērtība: fona krāsa}}."""
    numbers, colors = set(numbers or []), colors or {}
    head = [tags.th(ACTIONS, class_="xf-actions")] if actions is not None else []
    head += [tags.th(tags.span(str(c)), tags.button("▾", type="button", class_="xf-btn",
                                                     title=f"Filtrēt kolonnu „{c}”"), **{"data-col": str(c)})
             for c in df.columns]
    body = []
    for n, row in enumerate(df.itertuples(index=False)):
        cells = [tags.td(actions[n], class_="xf-actions")] if actions is not None else []
        for i, (column, value) in enumerate(zip(df.columns, row)):
            text = "" if value is None or (isinstance(value, float) and pd.isna(value)) else str(value)
            color = colors.get(column, {}).get(text)
            cells.append(tags.td(text, class_="num" if i in numbers else None,
                                 style=f"background-color: {color}" if color else None))
        body.append(tags.tr(*cells))
    return tags.div(
        tags.div(tags.table(tags.thead(tags.tr(*head)), tags.tbody(*body), class_="xf-table", **{"data-key": key}),
                 class_="xf-wrap"),
        tags.div(class_="xf-count"),  # „Rādītas N no M rindām” (aizpilda excel_filter.js)
        tags.p("Tabulā nav rindu.", class_="status-muted small mt-2") if df.empty else None,
    )
