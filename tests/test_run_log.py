"""Visu banku skrāpēšanas ieraksti ārējai sistēmai (runner/run_log.py) un vm/likmes-export."""
import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from runner import run_all, run_log
from scrapers.models import EntryResult, Rate

ROOT = Path(__file__).resolve().parents[1]


def records(base: Path) -> list[dict]:
    path = base / "logs" / run_log.RECORD_FILE
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()] if path.exists() else []


@pytest.fixture
def app(tmp_path, monkeypatch):
    """Pagaidu VM mape ar programmas banku sarakstu; skrāpēšana aizstāta (bez interneta)."""
    (tmp_path / "config").mkdir()
    for name in ("banks.csv", "excel_lapas.csv"):
        (tmp_path / "config" / name).write_text((ROOT / "config" / name).read_text(encoding="utf-8"), encoding="utf-8")
    monkeypatch.setenv("APP_DIR", str(tmp_path))
    for key in ("SMTP_HOST", "EMAIL_TO"):
        monkeypatch.delenv(key, raising=False)
    failing: set[str] = set()

    def fake_scrape(entries, registry, *manual):
        def rate(e):
            return Rate(e.regcode, e.country, e.segment, e.product, "P", "EUR",
                        None if e.product == "krājkonts" else 12, 2.0, e.url)
        return [EntryResult(e, e.script, [] if e.script in failing else [rate(e)],
                            "ScrapeError: tabula nav atrasta" if e.script in failing else None) for e in entries]
    monkeypatch.setattr(run_all, "scrape_all", fake_scrape)
    return tmp_path, failing


def test_records_only_full_runs(app):
    base, failing = app
    assert run_all.run() == 0
    ok = records(base)[-1]
    assert ok["statuss"] == "izdevās" and ok["excel"].startswith("likmes_") and ok["excel_iemesls"] == ""
    assert ok["rindas"]["kopa"] == ok["rindas"]["izdevas"] > 0 and ok["kludas"] == []

    run_all.run(scripts=["citadele_krajkonts"])  # vienas bankas palaišana ārējai sistēmai nav vajadzīga
    assert len(records(base)) == 1

    failing.add("citadele_krajkonts")
    assert run_all.run() == 1
    bad = records(base)[-1]
    assert bad["statuss"] == "kļūda" and bad["excel"] is None
    assert bad["excel_iemesls"].startswith("neizdevās 1 no ")
    assert bad["kludas"][0]["skripts"] == "citadele_krajkonts"
    assert bad["kludas"][0]["kluda"] == "ScrapeError: tabula nav atrasta"


def test_crash_is_recorded(app, monkeypatch):
    base, _ = app

    def broken(*args):
        raise RuntimeError("datubāze bojāta")
    monkeypatch.setattr(run_all.db, "read_entries", broken)
    assert run_all.run() == 3
    crash = records(base)[-1]
    assert crash["statuss"] == "avārija" and crash["excel"] is None
    assert crash["excel_iemesls"].startswith("RuntimeError: datubāze bojāta")
    assert run_all.run(scripts=["citadele_krajkonts"]) == 3 and len(records(base)) == 1  # tikai visu banku


def test_append_keeps_last(tmp_path):
    for i in range(5):
        run_log.append(tmp_path, {"n": i}, keep=3)
    lines = (tmp_path / run_log.RECORD_FILE).read_text(encoding="utf-8").splitlines()
    assert [json.loads(line)["n"] for line in lines] == [2, 3, 4]


def _bash() -> str | None:
    git_bash = Path(r"C:\Program Files\Git\bin\bash.exe")  # Windows: Git bash, nevis WSL bash.exe
    return str(git_bash) if os.name == "nt" and git_bash.exists() else shutil.which("bash")


@pytest.fixture
def export(tmp_path):
    bash = _bash()
    if not bash:
        pytest.skip("bash nav pieejams")
    app_dir = tmp_path.as_posix()
    script = tmp_path / "likmes-export"
    text = (ROOT / "vm" / "likmes-export").read_text(encoding="utf-8").replace("\r\n", "\n")
    script.write_bytes(text.replace("@APP_DIR@", app_dir).encode("utf-8"))
    (tmp_path / "logs").mkdir()
    (tmp_path / "output").mkdir()

    def call(*args, ssh_command=None):
        env = {k: v for k, v in os.environ.items() if k != "SSH_ORIGINAL_COMMAND"}
        if ssh_command is not None:
            env["SSH_ORIGINAL_COMMAND"] = ssh_command
        return subprocess.run([bash, str(script), *args], capture_output=True, env=env, timeout=30)
    return tmp_path, call


def test_export_last_records_and_excel(export):
    base, call = export
    assert call("pedejais").returncode == 0  # ierakstu vēl nav — tukša atbilde, nevis kļūda
    for i in range(4):
        run_log.append(base / "logs", {"n": i})
    out = call(ssh_command="pedejais").stdout.decode("utf-8").splitlines()
    assert [json.loads(line)["n"] for line in out] == [2, 3]  # noklusējums — pēdējie 2
    assert len(call("pedejais", "3").stdout.splitlines()) == 3

    (base / "output" / "likmes_2026-12-14.xlsx").write_bytes(b"PK\x03\x04dati")
    got = call(ssh_command="excel likmes_2026-12-14.xlsx")
    assert got.returncode == 0 and got.stdout == b"PK\x03\x04dati"
    assert call("excel", "likmes_2026-12-15.xlsx").returncode == 1  # nav tāda faila


@pytest.mark.parametrize("command", [
    "", "run", "pedejais 0", "pedejais 11", "pedejais 2 3", "pedejais $(id)",
    "excel ../.env", "excel likmes_2026-12-14.xlsx.bak", "excel /etc/passwd", "excel likmes_*.xlsx",
    "pedejais; cat /etc/passwd", "bash",
])
def test_export_rejects(export, command):
    _, call = export
    result = call(ssh_command=command)
    assert result.returncode == 2 and result.stdout == b""
