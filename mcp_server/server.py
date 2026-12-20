"""MCP serveris (25. funkcija): veiksmīgo Excel failu likmes MI klientiem, piem., Claude pārlūkā.

Darbojas VM kā atsevišķs lietotājs `likmes-mcp` (vm/setup_mcp.sh) un tikai lasa `output/likmes_*.xlsx`.
Rīkiem nav failu ceļu, komandu vai rakstīšanas — tikai rezultātu tabulas nosaukums, kolonna, banka, datums.
Piekļuve: adresē slepens žetons (https://<MCP_HOST>/<MCP_TOKEN>/mcp); citas adreses — 404.
Datu lasīšana un anomālijas — tie paši moduļi, ko lietotnes analītika (excel_data, anomalies).
"""
import os
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
# VM: excel_data/anomalies/bank_rows ir blakus (tos ieliek setup_mcp.sh); lokāli — mapē app/
sys.path[:0] = [str(HERE), str(HERE.parent / "app"), str(HERE.parent)]

import pandas as pd  # noqa: E402
from mcp.server.mcpserver import MCPServer  # noqa: E402
from mcp.server.mcpserver.exceptions import ToolError  # noqa: E402  (teksts nonāk līdz MI)
from mcp.server.transport_security import TransportSecuritySettings  # noqa: E402
from mcp_types import ToolAnnotations  # noqa: E402
from starlette.applications import Starlette  # noqa: E402

import anomalies  # noqa: E402
import excel_data as xd  # noqa: E402

PORT = 8765           # tikai 127.0.0.1; no interneta pieejams caur Caddy (HTTPS, ports 443)
MIN_TOKEN = 32        # zīmes; īsāku žetonu neļauj, lai adresi nevar uzminēt
MAX_ROWS = 3000       # rindas vienā atbildē (CSV)
DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2}")
READ_ONLY = ToolAnnotations(read_only_hint=True, destructive_hint=False, idempotent_hint=True,
                            open_world_hint=False)
INSTRUCTIONS = (
    "Latvijas un Baltijas banku noguldījumu un krājkontu procentu likmes (%, EUR) no iknedēļas Excel failiem; "
    "iekļauti tikai veiksmīgie faili. Sāc ar list_results: tas parāda failu datumus, rezultātu tabulas, "
    "kolonnas (noguldījumiem termiņi „N months”, krājkontiem „Procentu likme”) un bankas. "
    "Atbildi lietotājam latviešu valodā.")


class LocalFiles:
    """Tā pati saskarne kā lietotnes VM klientam (listdir, read_many), bet tikai lasīšana no lokālās mapes."""

    def __init__(self, root: Path) -> None:
        self.root = Path(root)

    def listdir(self, rel: str) -> list[str]:
        p = self.root / rel
        return sorted(x.name for x in p.iterdir()) if p.is_dir() else []

    def read_many(self, rels: list[str]) -> dict[str, bytes]:
        return {r: (self.root / r).read_bytes() for r in rels if (self.root / r).is_file()}


def _csv(df: pd.DataFrame) -> str:
    more = f"\n… vēl {len(df) - MAX_ROWS} rindas (sašaurini ar parametriem)" if len(df) > MAX_ROWS else ""
    return df.head(MAX_ROWS).to_csv(index=False, float_format="%.2f") + more


def build(root: Path) -> MCPServer:
    files = LocalFiles(root)
    mcp = MCPServer("Banku likmes", instructions=INSTRUCTIONS)

    def data() -> pd.DataFrame:
        return xd.load_results(files)

    def pick_file(df: pd.DataFrame, date: str) -> str:
        """Datums → faila nosaukums; tukšs — jaunākais. Ceļu no lietotāja nepieņem — tikai datumu."""
        names = xd.files(df)
        if not names:
            raise ToolError("VM vēl nav neviena Excel faila.")
        if not date:
            return names[0]
        name = f"likmes_{date.strip()}.xlsx"
        if not DATE_RE.fullmatch(date.strip()) or name not in names:
            raise ToolError(f"Faila ar datumu „{date}” nav. Ir: {', '.join(xd.file_date(n) for n in names)}")
        return name

    def check_sheet(df: pd.DataFrame, name: str, sheet: str) -> None:
        if sheet not in xd.sheets(df, name):
            raise ToolError(f"Rezultātu tabulas „{sheet}” failā {xd.file_date(name)} nav. "
                             f"Ir: {'; '.join(xd.sheets(df, name))}")

    @mcp.tool(annotations=READ_ONLY)
    def list_results() -> str:
        """Pieejamo Excel failu datumi un jaunākā faila rezultātu tabulas: veids, kolonnas, bankas."""
        return xd.overview(data())

    @mcp.tool(annotations=READ_ONLY)
    def get_table(sheet: str, date: str = "") -> str:
        """Viena rezultātu tabula kā Excel failā (CSV). sheet — tabulas nosaukums no list_results;
        date — GGGG-MM-DD, tukšs — jaunākais fails."""
        df = data()
        name = pick_file(df, date)
        check_sheet(df, name, sheet)
        return f"Fails {xd.file_date(name)}, tabula „{sheet}”:\n" + _csv(xd.wide(df, name, sheet))

    @mcp.tool(annotations=READ_ONLY)
    def rate_history(sheet: str, column: str = "", bank: str = "") -> str:
        """Likmes visos Excel failos pēc datuma (CSV: datums, banka, nosaukums, kolonna, likme).
        column — piem. „12 months” vai „Procentu likme”, tukšs — visas; bank — bankas nosaukuma daļa."""
        df = data()
        part = df[(df["lapa"] == sheet) & (df["banka"] != "") & df["likme"].notna()]
        if part.empty:
            raise ToolError(f"Rezultātu tabulā „{sheet}” likmju nav. Tabulas: {'; '.join(df['lapa'].unique())}")
        if column:
            part = part[part["kolonna"] == column]
        if bank:
            part = part[part["banka"].str.contains(bank, case=False, regex=False)]
        return _csv(part[["datums", "banka", "nosaukums", "kolonna", "likme"]].sort_values(["datums", "banka"]))

    @mcp.tool(annotations=READ_ONLY)
    def compare_files(date: str = "", previous: str = "") -> str:
        """Likmes, kas mainījušās starp diviem Excel failiem, visās rezultātu tabulās (CSV: tabula, banka,
        kolonna, bija, tagad; jauna likme — bija tukšs). Tukši datumi — jaunākais pret iepriekšējo."""
        df = data()
        name = pick_file(df, date)
        names = xd.files(df)
        if previous:
            old = pick_file(df, previous)
        elif names.index(name) + 1 < len(names):
            old = names[names.index(name) + 1]
        else:
            return f"Ir tikai fails {xd.file_date(name)} — nav ar ko salīdzināt."
        parts = [xd.compare(df, name, old, s).assign(tabula=s) for s in xd.sheets(df, name)]
        changes = pd.concat(parts, ignore_index=True) if parts else pd.DataFrame()
        head = f"{xd.file_date(name)} pret {xd.file_date(old)}: "
        if changes.empty:
            return head + "likmes nav mainījušās."
        return head + f"{len(changes)} izmaiņas.\n" + _csv(changes[["tabula", "banka", "kolonna", "bija", "tagad"]])

    @mcp.tool(annotations=READ_ONLY)
    def find_anomalies() -> str:
        """Neparastas izmaiņas jaunākajā Excel failā pret iepriekšējo (tie paši noteikumi kā lietotnē):
        izmaiņa ≥ 0,5 p.p., pazudušas/jaunas likmes, likme ārpus 0–10 %, garākam termiņam zemāka likme."""
        result = anomalies.report(data())
        return result["summary"] if isinstance(result, dict) else result

    return mcp


def create_app(root: Path, host: str, token: str) -> Starlette:
    """ASGI lietotne. host — publiskais nosaukums (Host galvene, ko pārbauda); token — adreses slepenā daļa."""
    if len(token) < MIN_TOKEN or not re.fullmatch(r"[A-Za-z0-9_-]+", token):
        raise SystemExit(f"MCP_TOKEN jābūt vismaz {MIN_TOKEN} zīmēm (burti, cipari, _ -); sk. vm/setup_mcp.sh")
    if not host:
        raise SystemExit("MCP_HOST nav iestatīts (piem. 34-1-2-3.sslip.io)")
    # claude.ai savienojas no Anthropic servera (bez Origin galvenes); pārlūka lapu pieprasījumi ar svešu Origin — atteikti
    security = TransportSecuritySettings(enable_dns_rebinding_protection=True, allowed_hosts=[host])
    return build(root).streamable_http_app(streamable_http_path=f"/{token}/mcp", stateless_http=True,
                                           json_response=True, transport_security=security)


def main() -> None:
    import uvicorn

    root = Path(os.environ.get("APP_DIR", HERE.parent))
    app = create_app(root, os.environ.get("MCP_HOST", ""), os.environ.get("MCP_TOKEN", ""))
    # access_log=False: adresē ir žetons, tas nedrīkst nonākt žurnālā
    uvicorn.run(app, host="127.0.0.1", port=PORT, access_log=False, proxy_headers=True,
                forwarded_allow_ips="127.0.0.1")


if __name__ == "__main__":
    main()
