"""VM vietējā Git vēsture (skatīšanās) un divu versiju salīdzinājums (27. funkcija)."""
import difflib
import html

import pandas as pd

from sync.vm import VMError

GIT_SEP = "\x1f"  # atdalītājs, kas nevar būt commit aprakstā


def git_log(vm, rel: str) -> pd.DataFrame:
    result = vm.run(["git", "log", "--date=format:%Y-%m-%d %H:%M",
                     f"--format=%h{GIT_SEP}%ad{GIT_SEP}%an{GIT_SEP}%s", "--", rel], timeout=60)
    rows = [line.split(GIT_SEP) for line in result.out.splitlines() if line.count(GIT_SEP) == 3]
    return pd.DataFrame(rows, columns=["versija", "laiks", "autors", "apraksts"])


def git_show(vm, rev: str, rel: str) -> str:
    result = vm.run(["git", "show", f"{rev}:{rel}"], timeout=60)
    if not result.ok:
        raise VMError(f"Versiju {rev} nevar nolasīt: {result.err}")
    return result.out


def diff_html(old: str, new: str, old_label: str, new_label: str) -> str:
    """Divu versiju salīdzinājums blakus (tikai mainītās vietas ar 3 rindu kontekstu)."""
    if old == new:
        return "<p>Versijas ir vienādas.</p>"
    table = difflib.HtmlDiff(tabsize=4).make_table(  # garās rindas lauž pārlūks (styles.css)
        old.splitlines(), new.splitlines(), html.escape(old_label), html.escape(new_label),
        context=True, numlines=3)
    return f'<div class="diff-wrap">{table}</div>'
