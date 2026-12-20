"""Lietotnes datu slāņa testi (bez Shiny un bez īstas VM): vm_data, vm_files, backup."""
import base64
import io
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))

import bank_rows  # noqa: E402
import excel_grid  # noqa: E402
import sheet_edit  # noqa: E402
import vm_data  # noqa: E402
import vm_files  # noqa: E402
import vm_git  # noqa: E402
from runner.history import save_run  # noqa: E402
from runner.sheets import SheetDef  # noqa: E402
from scrapers.base import load_banks  # noqa: E402
from scrapers.models import EntryResult, Rate  # noqa: E402
from sync import backup  # noqa: E402
from sync.vm import secret_key_text  # noqa: E402
from bank_rows import check_cell  # noqa: E402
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


def test_sheet_tabs_like_excel(vm):
    """Cilnes pa Excel lapām: pa kreisi skripts un statuss, pa labi kolonnas kā Excel failā ar pēdējām likmēm."""
    table, _ = vm_files.banks_table(vm)
    latest = bank_rows.latest_rates(vm_data.all_rates(vm))
    sheets, _ = vm_files.read_sheets(vm)
    scripts = vm_files.bank_scripts(vm)
    assert bank_rows.tabs(sheets)[0] == "Latvijas majsaimn kraj"
    assert bank_rows.tabs(sheets)[-2:] == [bank_rows.INFO_TAB, bank_rows.NO_EXCEL_TAB]  # Info — aiz rezultātu tabulām

    term, refs = bank_rows.tab_view("Latvija majsaimn. term", table, scripts, latest, sheets)
    assert list(term.columns[:6]) == ["Skripts", "Statuss", "Laiks", "KREDITIESTADE", "1 month", "3 months"]
    citadele = term[term["Skripts"] == "citadele_noguldijums.py"].iloc[0]
    assert (citadele["3 months"], citadele["24 months"], citadele["1 month"]) == ("1.75", "2.2", "")  # jaunākās
    assert refs[list(term["Skripts"]).index("citadele_noguldijums.py")] == (3, "citadele_noguldijums")

    savings, _ = bank_rows.tab_view("Latvijas majsaimn kraj", table, scripts, latest, sheets)
    assert list(savings.columns[3:]) == ["KREDITIESTADE", "Nosaukums", "Procentu likme"]
    failed = savings[savings["Skripts"] == "citadele_krajkonts.py"].iloc[0]
    assert failed["Statuss"] == "kļūda" and failed["Procentu likme"] == "2"  # pēdējā zināmā likme
    assert bank_rows.number_columns(savings) == [5]

    # Tabula ar Excel filtru: pogas pirmajā kolonnā (bez filtra), filtra poga katrā datu kolonnā
    html = str(excel_grid.table(savings, key="Latvijas majsaimn kraj", actions=["A"] * len(savings),
                                numbers=[5], colors={"Statuss": {"kļūda": "#f8d7da"}},
                                groups=[("Darbības ar skriptiem", 3), ("Rezultāts", 3)]))
    assert html.count('class="xf-btn"') == len(savings.columns) and 'data-col="Skripts"' in html
    # Grupu virsraksti: pirmajai grupai pieder arī pogu kolonna (1 + 3), otrā atdalīta ar līniju
    assert '<th colspan="4" class="xf-g0">Darbības ar skriptiem</th>' in html
    assert '<th colspan="3" class="xf-g1 xf-split">Rezultāts</th>' in html
    assert '<th class="xf-actions xf-g0">Darbības</th>' in html and "background-color: #f8d7da" in html

    assert bank_rows.tab_view("Baltija majsaimn", table, scripts, latest, sheets)[0].empty
    # Info kā Excel faila lapa: rezultātu tabulu secībā, krājkontiem „Krājkonti”, noguldījumiem mazākā summa
    info, info_refs = bank_rows.tab_view(bank_rows.INFO_TAB, table, scripts, latest, sheets)
    assert list(info.columns) == ["Skripts", "Statuss", "Laiks", "VEIDS", "KREDITIESTADE", "MIN_SUMMA", "SAIKNE"]
    assert info["VEIDS"].iloc[0] == "Latvijas majsaimn kraj" and set(info[info["VEIDS"] == "Latvijas majsaimn kraj"]["MIN_SUMMA"]) == {"Krājkonti"}
    assert len(info) == len(info_refs) and (info["SAIKNE"].str.startswith("http")).all()
    assert bank_rows.number_columns(info) == [5]
    assert bank_rows.tab_view(bank_rows.NO_EXCEL_TAB, table, scripts, latest, sheets)[1] == [(None, "swedbank_common")]
    # Sarkana ir tikai cilne, kurā ir rinda ar kļūdu
    assert bank_rows.error_tabs(table, sheets) == {"Latvijas majsaimn kraj", bank_rows.INFO_TAB}
    table.loc[4, "lapas"] = ""
    assert bank_rows.error_tabs(table, sheets) == {bank_rows.NO_EXCEL_TAB}
    # Dzeltena — cilne ar rindu „Traucē robots”
    robot = table.copy()
    robot.loc[4, "statuss"] = "Traucē robots"
    assert bank_rows.error_tabs(robot, sheets, "Traucē robots") == {bank_rows.NO_EXCEL_TAB}
    assert bank_rows.error_tabs(robot, sheets) == set()
    # Rinda bez lapas un skripts bez rindas — abi cilnē „Skripti neietekmē rezultātu tabulas”
    df, refs = bank_rows.tab_view(bank_rows.NO_EXCEL_TAB, table, scripts, latest, sheets)
    assert refs == [(4, "citadele_krajkonts"), (None, "swedbank_common")]
    assert list(df["Statuss"]) == ["kļūda", bank_rows.HELPER] and df.loc[1, "Banka"] == ""
    assert list(df.columns) == ["Skripts", "Statuss", "Laiks", "Banka", "Produkts", "Segments", "Valsts"]


SHEETS = [SheetDef("Noguldījumi", "noguldījums", (1, 12)), SheetDef("Visi", "noguldījums", (12,)),
          SheetDef("Krājkonti", "krājkonts")]


def test_row_sheets_and_message():
    row = {"regcode": "1", "url": "https://a.lv", "segments": "Mājsaimniecība", "valsts": "LV",
           "produkts": "noguldījums", "skripts": "a_noguldijums", "lapas": "Visi;Noguldījumi"}
    assert bank_rows.row_sheets(row, SHEETS) == ["Noguldījumi", "Visi"]
    assert bank_rows.row_sheets(row | {"lapas": "Krājkonti;Nav"}, SHEETS) == []  # cits veids / nav sarakstā
    assert bank_rows.sheets_text(row | {"lapas": ""}, SHEETS) == bank_rows.NOT_INCLUDED
    assert bank_rows.sheet_choices(SHEETS, "krājkonts") == {"Krājkonti": "Krājkonti (krājkonts)"}
    assert bank_rows.join_sheets(["Visi", "Nav", "Noguldījumi"], SHEETS) == "Noguldījumi;Visi;Nav"
    message = bank_rows.change_message("Citadele", row, row | {"url": "https://b.lv", "lapas": "Visi"}, "jauna lapa")
    assert message == "banks.csv: Citadele (noguldījums, Mājsaimniecība) — mainīts: saite, rezultātu tabulas; jauna lapa"
    assert bank_rows.change_message("X", None, row, "").endswith("pievienota rinda")
    with pytest.raises(ValueError, match="saite"):
        bank_rows.clean_values(row | {"url": "a.lv"}, ["a_noguldijums"], SHEETS)
    assert bank_rows.clean_values(row, ["a_noguldijums"], SHEETS)["lapas"] == "Noguldījumi;Visi"


def test_row_order_in_sheet():
    """▲/▼: rindas vieta katrā lapā atsevišķi („lapa:N”); pārējās lapas un formas labošana vietas nemaina."""
    base = {"regcode": "1", "url": "https://a.lv", "segments": "Mājsaimniecība", "valsts": "LV",
            "produkts": "noguldījums", "skripts": "s", "nosaukums": "", "statuss": "", "laiks": ""}
    table = pd.DataFrame([base | {"banka": "A", "lapas": "Noguldījumi;Visi"},
                          base | {"banka": "B", "lapas": "Noguldījumi;Visi"},
                          base | {"banka": "C", "lapas": "Noguldījumi"}])
    order = lambda t, title: [r["banka"] for _, r in bank_rows.ordered_part(SHEETS[[s.title for s in SHEETS].index(title)], t, SHEETS)]
    assert order(table, "Noguldījumi") == ["A", "B", "C"]  # pēc noklusējuma — pēc nosaukuma
    moved = bank_rows.move_in_sheet(table, SHEETS, "Noguldījumi", 2, -1)
    assert list(moved["lapas"]) == ["Noguldījumi:1;Visi", "Noguldījumi:3;Visi", "Noguldījumi:2"]
    assert order(moved, "Noguldījumi") == ["A", "C", "B"] and order(moved, "Visi") == ["A", "B"]
    with pytest.raises(ValueError):
        bank_rows.move_in_sheet(moved, SHEETS, "Noguldījumi", 0, -1)
    # Forma: lapu izvēle saglabā vietas; pārdēvēšana tāpat
    assert bank_rows.join_sheets(["Visi", "Noguldījumi"], SHEETS, "Noguldījumi:3;Visi") == "Noguldījumi:3;Visi"
    assert bank_rows.check_sheets("Visi;Noguldījumi:2", "noguldījums", SHEETS) == "Noguldījumi:2;Visi"
    assert list(sheet_edit.rename_in_banks(moved, "Noguldījumi", "N")["lapas"])[2] == "N:2"
    assert list(sheet_edit.remove_from_banks(moved, "Noguldījumi")["lapas"])[:2] == ["Visi", "Visi"]


def test_pivot_view_groups_by_bank_and_sheet():
    """„Skriptu pārvaldība”: Banka → Lapa → Paveids → Skripts; rinda katrā savā lapā; skripts bez rindas — bankai."""
    base = {"regcode": "1", "url": "https://a.lv", "segments": "Mājsaimniecība", "valsts": "LV",
            "produkts": "noguldījums", "nosaukums": "", "statuss": "izdevās", "laiks": ""}
    table = pd.DataFrame([base | {"banka": "B", "skripts": "b_noguldijums", "lapas": "Visi;Noguldījumi"},
                          base | {"banka": "A", "skripts": "a_noguldijums", "lapas": ""},
                          base | {"banka": "B", "skripts": "b_cits", "lapas": "Noguldījumi", "nosaukums": "Cits"}])
    df, refs = bank_rows.pivot_view(table, ["a_noguldijums", "b_noguldijums", "b_cits", "b_common"],
                                    pd.DataFrame(), SHEETS, {"b_cits": "Krājkase"})
    assert list(df.columns) == bank_rows.PIVOT_COLUMNS
    assert df[["Banka", "Lapa", "Paveids", "Skripts"]].values.tolist() == [
        ["A", bank_rows.NO_SHEET, "", "a_noguldijums.py"],
        ["B", "Noguldījumi", "Cits (skriptā PAVEIDS: Krājkase)", "b_cits.py"],  # rindas nosaukums — kā Excel
        ["B", "Noguldījumi", "", "b_noguldijums.py"],
        ["B", "Visi", "", "b_noguldijums.py"],
        ["B", bank_rows.NO_SHEET, "", "b_common.py"]]
    assert refs[0] == (1, "a_noguldijums") and refs[-1] == (None, "b_common")
    assert df["Statuss"].iloc[-1] == bank_rows.HELPER


@pytest.mark.parametrize("value, message", [("Krājkonti", "krājkonts lapa"), ("Nav", "nav rezultātu tabulu sarakstā")])
def test_check_sheets_rejects(value, message):
    with pytest.raises(ValueError, match=message):
        bank_rows.check_sheets(value, "noguldījums", SHEETS)


def test_sheet_edit_rename_delete_and_kind():
    """Cilne „Veikt izmaiņas” → „Rezultātu tabulu saraksts”: pārdēvēšana un dzēšana maina rindu kolonnu "lapas"; veidu nevar mainīt, ja ir rindas."""
    banks = pd.DataFrame([{"produkts": "noguldījums", "lapas": "Noguldījumi;Visi"},
                          {"produkts": "krājkonts", "lapas": "Krājkonti"}])
    table = sheet_edit.sheets_table(SHEETS, banks)
    assert list(table["Tabula (Excel lapa)"]) == ["Noguldījumi", "Visi", "Krājkonti", "Info"]
    assert list(table["Rindas"])[:3] == [1, 1, 1]
    assert list(sheet_edit.rename_in_banks(banks, "Visi", "Kopā")["lapas"]) == ["Noguldījumi;Kopā", "Krājkonti"]
    assert list(sheet_edit.rename_in_banks(banks, "Visi", "Noguldījumi")["lapas"])[0] == "Noguldījumi"
    assert list(sheet_edit.remove_from_banks(banks, "Krājkonti")["lapas"]) == ["Noguldījumi;Visi", ""]
    assert "noņem lapu" in sheet_edit.kind_problem(banks, "Visi", "krājkonts")
    assert sheet_edit.kind_problem(banks, "Visi", "noguldījums") == ""
    assert [s.title for s in sheet_edit.move(SHEETS, 2, -1)] == ["Noguldījumi", "Krājkonti", "Visi"]
    with pytest.raises(ValueError, match="Info"):
        sheet_edit.move(SHEETS, 2, 1)
    with pytest.raises(ValueError, match="atkārtojas"):
        sheet_edit.checked(SHEETS + [SheetDef("visi", "krājkonts")])
    assert sheet_edit.form_sheet(" Jauna ", "noguldījums", "12, 1") == SheetDef("Jauna", "noguldījums", (1, 12))
    assert sheet_edit.form_sheet("K", "krājkonts", "x") == SheetDef("K", "krājkonts")
    old, new = SHEETS[1], SheetDef("Kopā", "noguldījums", (6, 12))
    assert sheet_edit.change_message(old, new, "", 1) == (
        "excel_lapas.csv: lapa „Kopā” — mainīts: nosaukums „Visi” → „Kopā”, termiņi 6;12; mainītas 1 banku saraksta rindas")


def test_sheets_and_rows_one_commit(vm, monkeypatch):
    """Lapas pārdēvēšana: excel_lapas.csv un banku saraksts — viens commit."""
    monkeypatch.setattr(vm_files, "backup_now", lambda *a: None)
    sheets, sheets_sum = vm_files.read_sheets(vm)
    banks_text, banks_sum = vm_files.read_banks_file(vm)
    banks = pd.read_csv(io.StringIO(banks_text), dtype=str, keep_default_na=False)
    new_sheets = [SheetDef("LV term", s.kind, s.terms) if s.title == "Latvija majsaimn. term" else s for s in sheets]
    new_banks = sheet_edit.rename_in_banks(banks, "Latvija majsaimn. term", "LV term")
    vm_files.save_files(vm, {vm_files.SHEETS_PATH: (sheet_edit.sheets_csv(new_sheets), sheets_sum),
                             vm_files.BANKS_FILE: (new_banks.to_csv(index=False, lineterminator="\n"), banks_sum)},
                        "Laine", "pārdēvēta lapa")
    assert sorted(git(vm.root, "show", "--name-only", "--format=", "HEAD").split()) == [
        "config/banks.csv", "config/excel_lapas.csv"]
    assert vm_files.read_sheets(vm)[0][2].title == "LV term"
    assert vm_files.banks_table(vm)[0]["lapas"].tolist().count("LV term") == 2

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


def test_old_vm_gives_clear_error(vm, monkeypatch):
    """Vecā likmes-cmd nezina komandu sheets — skaidrs VMError, nevis lietotnes kļūda."""
    from sync.vm import CmdResult, VMError
    monkeypatch.setattr(vm, "likmes_cmd", lambda *a, **k: CmdResult(2, "", "Lietošana: likmes-cmd run …"))
    with pytest.raises(VMError, match="VM kods ir vecāks"):
        vm_files.read_sheets(vm)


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
    ("valsts", " lt ", "LT"), ("segments", "Uzņēmums", "Uzņēmums"),
    ("skripts", "a_noguldijums", "a_noguldijums"), ("url", "https://a.lv", "https://a.lv"),
])
def test_check_cell_ok(column, value, expected):
    """Rindas lauka pārbaude cilnē „Rinda un Excel”: derīga vērtība tiek normalizēta."""
    assert check_cell(column, value, ["a_noguldijums"]) == expected


@pytest.mark.parametrize("column, value", [
    ("segments", "Firma"), ("produkts", "kredīts"), ("valsts", "LAT"), ("url", "a.lv"),
    ("skripts", "nav_tada"), ("regcode", " "),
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


def test_locks_between_two_users(vm, monkeypatch):
    """Divi lietotāji: skriptu, ko labo cits, saglabāt nevar; banku sarakstu — arī (pārbauda VM)."""
    import vm_locks
    monkeypatch.setattr(vm_files, "backup_now", lambda *a: None)
    rel = "scrapers/citadele_krajkonts.py"
    assert vm_locks.take_lock(vm, "Laine", rel) == ""
    assert vm_locks.take_lock(vm, "Kolēģis", rel) == "Laine"
    assert vm_locks.other_holder(vm_locks.list_locks(vm), rel, "Kolēģis").startswith(
        "Skriptu citadele_krajkonts.py pašlaik labo Laine (kopš ")
    text, checksum = vm_files.read_file(vm, rel)
    with pytest.raises(vm_files.BlockedError, match="Laine"):
        vm_files.save_files(vm, {rel: (text + "# x\n", checksum)}, "Kolēģis", "x")
    assert vm_files.save_files(vm, {rel: (text + "# x\n", checksum)}, "Laine", "x").commit
    vm_locks.release_lock(vm, "Laine", rel)
    assert vm_locks.list_locks(vm) == {}

    assert vm_locks.take_lock(vm, "Laine", vm_locks.BANKS_OBJECT) == ""
    banks_text, banks_sum = vm_files.read_banks_file(vm)
    with pytest.raises(vm_files.BlockedError, match="Laine"):
        vm_files.save_files(vm, {vm_files.BANKS_FILE: (banks_text, banks_sum)}, "Kolēģis", "x")

def test_country_from_regcode():
    assert bank_rows.country_from_regcode("40003151743") == "LV"
    assert bank_rows.country_from_regcode(" lt ") == "LT"
    assert bank_rows.country_from_regcode("") == ""


def test_mi_rules_default_save_and_conflict(vm):
    import mi_rules
    text, checksum = mi_rules.read_rules(vm)
    assert text == mi_rules.DEFAULT_RULES and checksum is None  # VM faila vēl nav
    result = mi_rules.save_rules(vm, "Jauni noteikumi\r\n", None, "Laine", "MI noteikumi: tests")
    assert result.commit
    text, checksum = mi_rules.read_rules(vm)
    assert text == "Jauni noteikumi\n" and checksum
    with pytest.raises(vm_files.ConflictError):  # kāds cits jau saglabāja
        mi_rules.save_rules(vm, "Cits teksts", None, "Laine", "MI noteikumi: tests")
    with pytest.raises(ValueError):
        mi_rules.save_rules(vm, "   ", checksum, "Laine", "tukšs")


def test_vm_code_status(vm, monkeypatch):
    import vm_version
    from sync.vm import CmdResult
    for rel in vm_version.app_code_files():
        (vm.root / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(ROOT / rel, vm.root / rel)
    command = (ROOT / "vm" / "likmes-cmd").read_text(encoding="utf-8").replace("@APP_DIR@", str(vm.app_dir))
    monkeypatch.setattr(vm, "run", lambda argv, timeout=120: CmdResult(0, command.replace("\r\n", "\n"), ""))
    assert vm_version.code_status(vm).up_to_date
    (vm.root / "runner" / "export.py").write_text("# vecs\n", encoding="utf-8")
    (vm.root / "runner" / "notify.py").unlink()
    status = vm_version.code_status(vm)
    assert status.differ == ["runner/export.py"] and status.missing == ["runner/notify.py"]
    assert not status.up_to_date


def test_script_variants_from_vm_files(vm):
    """„Skriptu pārvaldība” paveidu nolasa no skripta faila (PAVEIDS), nevis tikai no pēdējām likmēm."""
    names = vm_files.bank_scripts(vm)
    variants = vm_files.script_variants(vm, names)
    assert variants and set(variants) <= set(names)
    assert vm_files.script_constant('PAVEIDS = "Krājkase"\n', "PAVEIDS") == "Krājkase"
    assert vm_files.script_constant("def (", "PAVEIDS") is None


def test_new_script_text_has_paveids():
    import script_edit
    assert script_edit.new_script_text("") == script_edit.NEW_SCRIPT_TEXT
    text = script_edit.new_script_text(' Krājkase "EUR" ')
    assert text.endswith('PAVEIDS = "Krājkase \\"EUR\\""\n')
    assert script_edit.script_name("a", "krājkonts") and compile(text, "x", "exec")


def test_segment_warning_by_sheet_name():
    assert bank_rows.sheet_segment("Latvijas uznem") == "Uzņēmums"
    assert bank_rows.sheet_segment("Krājkonti Mājsaimn. ārpus LV") == "Mājsaimniecība"
    assert bank_rows.sheet_segment("Baltija") is None
    assert "Latvijas uznem" in bank_rows.segment_warning("Mājsaimniecība", ["Latvijas uznem", "Baltija"])
    assert bank_rows.segment_warning("Uzņēmums", ["Latvijas uznem", "Baltija"]) == ""


def test_form_values_for_back_button():
    import script_edit
    row = {"regcode": "1", "url": "https://a.lv", "segments": "Uzņēmums", "produkts": "noguldījums",
           "lapas": "Latvijas uznem:2;Visi"}
    assert script_edit.form_values(" bigbank ", row, "Termiņnoguldījums ") == {
        "bank": "bigbank", "product": "noguldījums", "segment": "Uzņēmums", "regcode": "1",
        "url": "https://a.lv", "paveids": "Termiņnoguldījums", "sheets": ["Latvijas uznem", "Visi"]}
