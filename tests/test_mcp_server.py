"""MCP serveris (25.): žetons adresē, Host pārbaude, tikai lasīšanas rīki ar datiem no Excel failiem."""
import json

import pytest
from starlette.testclient import TestClient

from mcp_server import server  # pievieno app/ ceļam
import excel_data  # noqa: E402
from tests.test_analytics import excel  # noqa: E402

HOST, TOKEN = "mcp.test", "t" * 40
HEADERS = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json"}


@pytest.fixture
def client(tmp_path):
    excel_data._cache.clear()
    excel(tmp_path, "2026-12-01", 2.0, None, 1.0)
    excel(tmp_path, "2026-12-08", 2.25, 2.7, 1.0)
    with TestClient(server.create_app(tmp_path, HOST, TOKEN), base_url=f"https://{HOST}") as c:
        yield c


def rpc(client, method, params=None, path=f"/{TOKEN}/mcp", **kw):
    body = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}}
    return client.post(path, content=json.dumps(body), headers=HEADERS | kw.pop("headers", {}), **kw)


def call(client, tool, **args) -> str:
    r = rpc(client, "tools/call", {"name": tool, "arguments": args})
    assert r.status_code == 200, r.text
    result = r.json()["result"]
    return result["content"][0]["text"] if result["content"] else ""


def test_rejects_short_token_and_missing_host(tmp_path):
    with pytest.raises(SystemExit):
        server.create_app(tmp_path, HOST, "short")
    with pytest.raises(SystemExit):
        server.create_app(tmp_path, "", TOKEN)


def test_only_secret_path_and_own_host(client):
    assert rpc(client, "tools/list", path="/mcp").status_code == 404
    assert rpc(client, "tools/list", path=f"/{'x' * 40}/mcp").status_code == 404
    assert rpc(client, "tools/list", headers={"Host": "evil.example"}).status_code in (400, 421)
    assert rpc(client, "tools/list", headers={"Origin": "https://evil.example"}).status_code in (400, 403)


def test_tools_are_read_only(client):
    tools = rpc(client, "tools/list").json()["result"]["tools"]
    assert {t["name"] for t in tools} == {"list_results", "get_table", "rate_history", "compare_files",
                                          "find_anomalies"}
    assert all(t["annotations"]["readOnlyHint"] for t in tools)


def test_tool_results(client):
    assert "2026-12-08, 2026-12-01" in call(client, "list_results")
    table = call(client, "get_table", sheet="Term")
    assert "2026-12-08" in table and "Banka B" in table and "2.70" in table
    history = call(client, "rate_history", sheet="Term", column="3 months", bank="banka a")
    assert "2026-12-01,Banka A,,3 months,2.00" in history and "2.25" in history
    changes = call(client, "compare_files")
    assert "Term,Banka A,3 months,2.0" in changes and "Banka B" in changes  # jauna likme
    assert "Anomālij" in call(client, "find_anomalies")


def test_bad_arguments_give_readable_errors(client):
    r = rpc(client, "tools/call", {"name": "get_table", "arguments": {"sheet": "Nav", "date": "../.env"}})
    text = json.dumps(r.json(), ensure_ascii=False)
    assert "nav" in text.lower() and ".env\"" not in text.split("Ir:")[-1]
