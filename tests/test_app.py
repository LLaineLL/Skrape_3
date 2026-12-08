"""Lietotnes datu slāņa testi (bez Shiny un bez īstas VM): vm_data, vm_files, analytics, backup."""
import base64
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))

import analytics  # noqa: E402
import vm_data  # noqa: E402
import vm_files  # noqa: E402
import vm_git  # noqa: E402
from runner.history import save_run  # noqa: E402
from scrapers.base import load_banks  # noqa: E402
from scrapers.models import EntryResult, Rate  # noqa: E402
from sync import backup  # noqa: E402
from sync.vm import secret_key_text  # noqa: E402
from tabs.bankas import check_cell  # noqa: E402
from tests.fake_vm import FakeVM  # noqa: E402


def git(repo, *args) -> str:
    return subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True,
                          encoding="utf-8", check=True).stdout.strip()


def result(entry, name, rates=(), error=None) -> EntryResult:
    return EntryResult(entry, name, [
        Rate(entry.regcode, entry.country, entry.segment, entry.product, "Paveids", "EUR", term, rate, entry.url)
        for term, rate in rates], error)


@pytest.fixture
def vm(tmp_path):
    root = tmp_path / "vm"
    (root / "scrapers").mkdir(parents=True)
    shutil.copytree(ROOT / "config", root / "config")
    for f in (ROOT / "scrapers").glob("*.py"):
        shutil.copy(f, root / "scrapers" / f.name)
    shutil.copy(ROOT / "vm" / "vm.gitignore", root / ".gitignore")
    git(root, "init", "-q", "-b", "main")
    git(root, "add", "-A")
    git(root, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "sākums")

    entries = load_banks(root / "config" / "banks.csv")
    dep, sav = entries[3], entries[4]  # Citadele noguldījums un krājkonts
    history = root / "data" / "vesture"
    full = [result(e, f"Banka {i}", [(None if e.product == "krājkonts" else 12, 2.0)]) for i, e in enumerate(entries)]
    full[3] = result(dep, "Citadele", [(3, 1.5), (12, 2.0)])
    save_run(full, datetime(2026, 12, 1, 6, 0, 0), history)
    # Vienas bankas palaidiens: noguldījums mainījies, krājkontam kļūda
    save_run([result(dep, "Citadele", [(3, 1.75), (12, 2.0), (24, 2.2)]),
              result(sav, "Citadele", error="ScrapeError: tabula nav atrasta")],
             datetime(2026, 12, 2, 9, 30, 0), history)
    return FakeVM(root)


def test_latest_status_merges_partial_runs(vm):
    df = vm_data.latest_status(vm)
    assert len(df) == 5
    citadele_sav = df[df["skripts"] == "citadele_krajkonts"].iloc[0]
    assert citadele_sav["statuss"] == "kļūda" and "tabula" in citadele_sav["kļūda"]
    assert citadele_sav["laiks"] == "2026-12-02 09:30"
    assert (df[df["skripts"] == "swedbank_noguldijums"]["laiks"] == "2026-12-01 06:00").all()


def test_new_banks_row_is_not_run(vm, monkeypatch):
    monkeypatch.setattr(vm_files, "backup_now", lambda *a: None)
    text, checksum = vm_files.read_banks_file(vm)
    text += "LT,https://www.swedbank.lt/x,Mājsaimniecība,LT,krājkonts,swedbank_krajkonts,\n"
    vm_files.save_files(vm, {"config/banks.csv": (text, checksum)}, "Laine", "jauna rinda")
    df = vm_data.latest_status(vm)
    assert df.iloc[-1]["statuss"] == vm_data.NOT_RUN and df.iloc[-1]["banka"] == "LT"
    assert (df["statuss"] != vm_data.NOT_RUN).sum() == 5  # pārējām rindām statuss saglabājies


def test_rate_changes(vm):
    changes = analytics.rate_changes(vm_data.all_rates(vm))
    dep = changes[changes["produkts"] == "noguldījums"].set_index("termiņš")
    assert dep.loc["3 mēn.", "statuss"] == analytics.CHANGED and dep.loc["3 mēn.", "izmaiņa"] == 0.25
    assert dep.loc["12 mēn.", "statuss"] == analytics.SAME
    assert dep.loc["24 mēn.", "statuss"] == analytics.NEW
    chart = analytics.chart_html(vm_data.all_rates(vm), "40103303559|Mājsaimniecība|noguldījums")
    assert "Plotly.newPlot" in chart and chart.count('"mode":"lines+markers"') == 3  # 3, 12, 24 mēn.


def test_scripts_overview(vm):
    df = vm_files.scripts_overview(vm_files.bank_scripts(vm), vm_data.latest_status(vm)).set_index("skripts")
    assert "base.py" not in df.index
    assert df.loc["citadele_krajkonts.py", "statuss"] == "kļūda"
    assert df.loc["swedbank_noguldijums.py", "statuss"] == "izdevās"
    assert df.loc["swedbank_common.py", "statuss"] == "palīgfails"


def test_save_files_commits_and_detects_conflict(vm, monkeypatch):
    monkeypatch.delenv("BACKUP_REPO_URL", raising=False)
    text, checksum = vm_files.read_banks_file(vm)
    new_text = text.replace("swedbank.lv/business", "swedbank.lv/biznesam")
    assert new_text != text
    res = vm_files.save_files(vm, {"config/banks.csv": (new_text, checksum)}, "Laine", "banks.csv: jauna saite")
    assert res.commit and not res.backup.ok  # rezerves kopija nav iestatīta
    assert git(vm.root, "log", "-1", "--format=%an|%s") == "Laine|banks.csv: jauna saite"
    with pytest.raises(vm_files.ConflictError):  # vecā kontrolsumma — cits jau mainījis
        vm_files.save_files(vm, {"config/banks.csv": (text, checksum)}, "Kolēģis", "atpakaļ")
    assert vm.read_text("config/banks.csv") == new_text == vm_files.read_banks_file(vm)[0]  # DB un Git kopija


def test_new_script_and_row_one_commit(vm, monkeypatch):
    """Jauns skripts + saraksta rinda = viens commit; ja saraksts atteikts, skripts netiek atstāts VM."""
    monkeypatch.setattr(vm_files, "backup_now", lambda *a: None)
    text, checksum = vm_files.read_banks_file(vm)
    text += "LT,https://www.x.lt/,Mājsaimniecība,LT,krājkonts,x_krajkonts,\n"
    rel = "scrapers/x_krajkonts.py"
    with pytest.raises(vm_files.ConflictError):
        vm_files.save_files(vm, {rel: ("PRODUCT = 'krājkonts'\n", None), "config/banks.csv": (text, "nepareiza")},
                            "Laine", "x")
    assert not (vm.root / rel).exists()
    vm_files.save_files(vm, {rel: ("PRODUCT = 'krājkonts'\n", None), "config/banks.csv": (text, checksum)},
                        "Laine", "x_krajkonts.py: jauns")
    changed = git(vm.root, "show", "--name-only", "--format=", "HEAD").split()
    assert sorted(changed) == ["config/banks.csv", rel]


def test_history_show_and_restore(vm):
    rel = "scrapers/citadele_krajkonts.py"
    original, checksum = vm_files.read_file(vm, rel)
    vm_files.save_files(vm, {rel: (original + "# labots\n", checksum)}, "Laine", "labojums")
    log = vm_git.git_log(vm, rel)
    assert list(log["apraksts"]) == ["labojums", "sākums"]
    old_version = log.iloc[1]["versija"]
    assert vm_git.git_show(vm, old_version, rel) == original
    assert "labots" in vm_git.diff_html(original, original + "# labots\n", "a", "b")
    _, current = vm_files.read_file(vm, rel)
    vm_files.save_files(vm, {rel: (vm_git.git_show(vm, old_version, rel), current)}, "Laine", "atjaunota")
    assert vm.read_text(rel) == original


def test_backup_snapshot_mirrors_vm(vm, tmp_path, monkeypatch):
    remote = tmp_path / "rezerve.git"
    git(tmp_path, "init", "-q", "--bare", str(remote))
    monkeypatch.setenv("BACKUP_REPO_URL", str(remote))
    monkeypatch.delenv("BACKUP_SSH_KEY", raising=False)
    assert vm_files.backup_now(vm, "Laine", "pirmā kopija").ok
    files = git(remote, "ls-tree", "-r", "--name-only", "main").splitlines()
    assert "config/banks.csv" in files and "scrapers/base.py" in files
    assert not any(f.startswith("data/") for f in files)

    (vm.root / "scrapers" / "swedbank_common.py").unlink()  # dzēsts VM → jāpazūd arī kopijā
    vm.likmes_cmd("commit", "Laine", "dzēsts")
    assert vm_files.backup_now(vm, "Laine", "dzēsts").ok
    assert "scrapers/swedbank_common.py" not in git(remote, "ls-tree", "-r", "--name-only", "main")
    assert git(remote, "log", "-1", "--format=%an|%s", "main") == "Laine|dzēsts"
    assert vm_files.backup_now(vm, "Laine", "vēlreiz").message.startswith("Rezerves kopija jau sakrīt")


def test_backup_without_url(monkeypatch):
    monkeypatch.delenv("BACKUP_REPO_URL", raising=False)
    assert not backup.push_snapshot({}, "Laine", "x").ok


def test_validate_banks_text():
    bad = "regcode,url,segments,valsts,produkts,skripts\n1,https://x,Citi,LV,noguldījums,a\n"
    assert "segments" in vm_files.validate_text(load_banks, bad)
    assert vm_files.validate_text(load_banks, (ROOT / "config" / "banks.csv").read_text(encoding="utf-8")) == ""


def test_product_problems(vm):
    banks = vm_data.read_banks(vm)
    assert vm_files.product_problems(vm, banks) == ""  # esošās rindas ir pareizas
    bigbank = {"regcode": "40103200513", "url": "https://www.bigbank.lv/privatpersonam/noguldijumi/",
               "segments": "Mājsaimniecība", "valsts": "LV", "produkts": "noguldījums"}
    wrong = pd.concat([banks, pd.DataFrame([{**bigbank, "skripts": "citadele_krajkonts"}])], ignore_index=True)
    assert "7. rinda: skripts citadele_krajkonts.py paredzēts produktam „krājkonts”" in vm_files.product_problems(vm, wrong)
    helper = pd.concat([banks, pd.DataFrame([{**bigbank, "skripts": "swedbank_common"}])], ignore_index=True)
    assert "nav konstantes PRODUCT" in vm_files.product_problems(vm, helper)
    missing = pd.concat([banks, pd.DataFrame([{**bigbank, "skripts": "bigbank_noguldijums"}])], ignore_index=True)
    assert "VM nav atrasts" in vm_files.product_problems(vm, missing)


def test_start_run_arguments(vm):
    vm_data.start_run(vm, "40103303559", "citadele_krajkonts")
    assert vm.started[-1][-5:] == ["run", "--regcode", "40103303559", "--skripts", "citadele_krajkonts"]


def test_update_vm_code_keeps_bank_scripts(vm):
    (vm.root / "scrapers" / "citadele_krajkonts.py").write_bytes(b"# VM versija\n")
    (vm.root / "scrapers" / "swedbank_krajkonts.py").unlink()
    sent, _ = vm_files.update_vm_code(vm, "Laine")
    assert vm.read_text("scrapers/citadele_krajkonts.py") == "# VM versija\n"
    assert "scrapers/swedbank_krajkonts.py" in sent and "scrapers/base.py" in sent
    assert "runner/run_all.py" in sent


def test_secret_key_text(tmp_path):
    pem = "-----BEGIN OPENSSH PRIVATE KEY-----\nabc\n-----END OPENSSH PRIVATE KEY-----"
    key_file = tmp_path / "id"
    key_file.write_text(pem + "\n", encoding="utf-8")
    assert secret_key_text(str(key_file)) == pem + "\n"
    assert secret_key_text(pem.replace("\n", "\\n")) == pem + "\n"
    assert secret_key_text(base64.b64encode(pem.encode()).decode()) == pem


@pytest.mark.parametrize("column, value, expected", [
    ("valsts", " lt ", "LT"), ("segments", "Uzņēmums", "Uzņēmums"), ("baltija", "", ""),
    ("skripts", "a_noguldijums", "a_noguldijums"), ("url", "https://a.lv", "https://a.lv"),
])
def test_check_cell_ok(column, value, expected):
    """Tabulas šūnas pārbaude cilnē „Skriptu pārvaldība”: derīga vērtība tiek normalizēta."""
    assert check_cell(column, value, ["a_noguldijums"]) == expected


@pytest.mark.parametrize("column, value", [
    ("segments", "Firma"), ("produkts", "kredīts"), ("valsts", "LAT"), ("url", "a.lv"),
    ("skripts", "nav_tada"), ("baltija", "varbūt"), ("regcode", " "),
])
def test_check_cell_rejects(column, value):
    with pytest.raises(ValueError):
        check_cell(column, value, ["a_noguldijums"])


def test_delete_script_rules_and_commit(vm, monkeypatch):
    """„Dzēst skriptu”: palīgfailu, ko importē, un kopīgos moduļus nedrīkst; dzēšana = viens commit,
    kurā dzēsts skripts un banks.csv rindas, kas to izmanto."""
    monkeypatch.setattr(vm_files, "backup_now", lambda *a: None)
    assert "importē" in vm_files.delete_problem(vm, "swedbank_common")
    assert "nav bankas skripts" in vm_files.delete_problem(vm, "base")
    assert vm_files.delete_problem(vm, "citadele_krajkonts") == ""
    rel = "scrapers/citadele_krajkonts.py"
    rows, banks_checksum = vm_files.script_rows(vm, "citadele_krajkonts")
    assert list(rows.index) == [6]  # 6. rinda failā
    _, checksum = vm_files.read_file(vm, rel)
    with pytest.raises(vm_files.ConflictError):  # skripts mainījies kopš nolasīšanas
        vm_files.delete_script(vm, rel, "nepareiza", banks_checksum, "Tests", "dzēsts")
    with pytest.raises(vm_files.ConflictError):  # banks.csv mainījies kopš apstiprinājuma
        vm_files.delete_script(vm, rel, checksum, "nepareiza", "Tests", "dzēsts")
    before = len(load_banks(vm.root / "config" / "banks.csv"))
    result = vm_files.delete_script(vm, rel, checksum, banks_checksum, "Tests", "citadele_krajkonts.py: dzēsts")
    assert result.commit and not (vm.root / rel).exists()
    banks = load_banks(vm.root / "config" / "banks.csv")
    assert len(banks) == before - 1 and all(e.script != "citadele_krajkonts" for e in banks)
    changed = git(vm.root, "show", "--name-only", "--format=", "HEAD").split()
    assert sorted(changed) == ["config/banks.csv", rel]  # abi vienā commit
    assert git(vm.root, "status", "--porcelain") == ""
