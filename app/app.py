"""Shiny lietotne: banku likmju rezultāti, banku saraksts, skripti un saziņa ar VM.

Palaišana lokāli (no projekta mapes):   shiny run app/app.py
Iestatījumi: lokāli .env fails projekta mapē, Posit Connect — Vars/secrets (sk. .env.example).
"""
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
for path in (ROOT, HERE):  # scrapers/, runner/, sync/ un lietotnes moduļi
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

import plotly.offline  # noqa: E402
from dotenv import load_dotenv  # noqa: E402
from shiny import App, reactive, ui  # noqa: E402

load_dotenv(ROOT / ".env")

from sync.vm import VMClient, VMError  # noqa: E402
from tabs import analitika, faili, iestatijumi, lapas, parskats, skripti  # noqa: E402
from tabs.common import Ctx, release_all  # noqa: E402

try:
    VM, VM_ERROR = VMClient.from_env(), ""
except VMError as e:
    VM, VM_ERROR = None, str(e)

# Plotly bibliotēka no Python pakotnes (bez ārējiem pakalpojumiem); Posit diskā — tikai pagaidu mapē
PLOTLY_DIR = Path(tempfile.mkdtemp(prefix="likmes_plotly_"))
(PLOTLY_DIR / "plotly.min.js").write_text(plotly.offline.get_plotlyjs(), encoding="utf-8")

TABS = [  # (cilnes nosaukums, modulis, id)
    ("Darbības ar skriptiem", skripti, "skripti"),
    ("Darbības Virtuālajā mašīnā (VM)", parskats, "parskats"),
    ("Analītika", analitika, "analitika"),
    ("Faili", faili, "faili"),
    ("Excel lapas", lapas, "lapas"),
    ("Iestatījumi", iestatijumi, "iestatijumi"),
]

def versioned(name: str) -> str:
    """Saite ar faila versiju: pēc lietotnes atjaunināšanas pārlūks neizmanto veco kopiju no keša."""
    return f"{name}?v={int((HERE / 'www' / name).stat().st_mtime)}"


head = ui.head_content(
    ui.tags.link(rel="stylesheet", href="codemirror/codemirror.css"),
    ui.tags.link(rel="stylesheet", href=versioned("styles.css")),
    ui.tags.script(src="codemirror/codemirror.js"),
    ui.tags.script(src="codemirror/mode/python/python.js"),
    ui.tags.script(src="plotly/plotly.min.js"),
    ui.tags.script(src=versioned("editor.js")),
)

app_ui = ui.page_navbar(
    *[ui.nav_panel(title, module.tab_ui(tab_id)) for title, module, tab_id in TABS],
    ui.nav_spacer(),
    ui.nav_control(ui.input_text("user", None, placeholder="Tavs vārds", width="11rem")),
    title="Banku likmes",
    window_title="Banku likmes",
    header=head,
    lang="lv",
    id="nav",
)


def server(input, output, session):
    # Posit Connect nodod pieteikušos lietotāju; lokāli vārdu ievada saskarnē
    if session.user:
        ui.update_text("user", value=session.user)
    ctx = Ctx(vm=VM, vm_error=VM_ERROR, user=lambda: (input.user() or "").strip(), refresh=reactive.Value(0))
    for _, module, tab_id in TABS:
        module.tab_server(tab_id, ctx=ctx)
    # Aizverot lapu, šīs sesijas bloķēšanas atzīmes tiek noņemtas (citādi tās beidzas pēc 60 min)
    session.on_ended(lambda: release_all(ctx))


app = App(app_ui, server, static_assets={"/": HERE / "www", "/plotly": PLOTLY_DIR})
