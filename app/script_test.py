"""Skripta tests lietotnes vidē (17. funkcija): sintakse, atsevišķs process, laika limits.

Testa process saņem tikai skriptu tekstus un vienu banks.csv rindu — nekādus slepenos
mainīgos (VM atslēgu, MI atslēgu). Tas neraksta vēsturē un nemaina failus VM.
"""
import ast
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

import code_guard
from script_runner import MARK

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
TIMEOUT = 120
LOCAL_MODULES = ("__init__.py", "base.py", "models.py")  # kopīgie moduļi no lietotnes koda
# Tikai tas, kas vajadzīgs Python un pārlūkam; slepenie mainīgie netiek nodoti
SAFE_ENV = ("PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP", "TMPDIR", "LOCALAPPDATA", "APPDATA",
            "USERPROFILE", "HOME", "LANG", "LC_ALL", "PLAYWRIGHT_BROWSERS_PATH")
RATE_COLUMNS = {"term_months": "termiņš_mēn", "rate": "likme", "variant": "paveids", "currency": "valūta",
                "min_amount": "min_summa", "max_amount": "maks_summa", "valid_from": "spēkā_no"}

_chromium_lock = threading.Lock()
_chromium_ready = False


@dataclass
class TestResult:
    ok: bool
    rates: pd.DataFrame
    error: str = ""
    trace: str = ""
    seconds: float = 0.0
    output: str = ""  # ko skripts drukāja (atkļūdošanai)


def syntax_error(text: str, name: str) -> tuple[int, str] | None:
    """(rindas nr., kļūdas teksts) vai None, ja sintakse pareiza."""
    try:
        compile(text, f"{name}.py", "exec")
    except SyntaxError as e:
        return e.lineno or 1, f"{name}.py {e.lineno}. rinda: {e.msg}"
    return None


def helper_names(text: str) -> set[str]:
    """Bankas palīgfaili, ko skripts importē (piem., `from .swedbank_common import ...`)."""
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return set()
    return {n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.level == 1
            and n.module and n.module not in ("base", "models")}


def collect_files(vm, script: str, overrides: dict[str, str]) -> dict[str, str]:
    """Skripts un tā palīgfaili: no overrides (redaktora saturs) vai no VM."""
    files = dict(overrides)
    queue = [script]
    while queue:
        name = queue.pop()
        if name not in files:
            files[name] = vm.read_text(f"scrapers/{name}.py")
        queue += [h for h in helper_names(files[name]) if h not in files]
    return files


def ensure_chromium() -> str:
    """Lejupielādē Chromium, ja tā nav (lietotnes failu sistēma var būt pagaidu). Atgriež kļūdu vai ""."""
    global _chromium_ready
    with _chromium_lock:
        if _chromium_ready:
            return ""
        r = subprocess.run([sys.executable, "-m", "playwright", "install", "chromium"],
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=900)
        _chromium_ready = r.returncode == 0
        return "" if _chromium_ready else f"Chromium neizdevās lejupielādēt: {(r.stderr or r.stdout)[-500:]}"


def run_test(files: dict[str, str], script: str, entry: dict, timeout: int = TIMEOUT) -> TestResult:
    """Palaiž skriptu atsevišķā procesā pagaidu mapē. files — {nosaukums bez .py: teksts}."""
    empty = pd.DataFrame(columns=list(RATE_COLUMNS.values()))
    problem = code_guard.check(files)  # pirms palaišanas: skripts nedrīkst piekļūt failiem un noslēpumiem
    if problem:
        return TestResult(False, empty, problem)
    if any("render_page" in t or "playwright" in t for t in files.values()):
        error = ensure_chromium()
        if error:
            return TestResult(False, empty, error)
    with tempfile.TemporaryDirectory(prefix="likmes_tests_") as tmp:
        package = Path(tmp) / "scrapers"
        package.mkdir()
        for name in LOCAL_MODULES:
            shutil.copy(ROOT / "scrapers" / name, package / name)
        for name, text in files.items():
            (package / f"{name}.py").write_text(text, encoding="utf-8")
        env = {k: os.environ[k] for k in SAFE_ENV if k in os.environ}
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        try:
            proc = subprocess.run([sys.executable, "-I", str(HERE / "script_runner.py"), tmp],
                                  input=json.dumps({"script": script, "entry": entry}), cwd=tmp, env=env,
                                  capture_output=True, text=True, encoding="utf-8", errors="replace",
                                  timeout=timeout)
        except subprocess.TimeoutExpired:
            return TestResult(False, empty, f"Tests pārsniedza {timeout} s laika limitu", seconds=timeout)
    lines = proc.stdout.splitlines()
    marked = [line for line in lines if line.startswith(MARK)]
    if not marked:
        return TestResult(False, empty, "Testa process beidzās bez rezultāta", proc.stderr[-1500:])
    data = json.loads(marked[-1][len(MARK):])
    rates = pd.DataFrame(data["rates"]).rename(columns=RATE_COLUMNS) if data["rates"] else empty
    rates = rates.reindex(columns=list(RATE_COLUMNS.values()))
    trace = data["trace"].replace(tmp, "").replace(str(Path(tmp)), "")
    output = "\n".join(line for line in lines if not line.startswith(MARK))[-2000:]
    return TestResult(data["ok"], rates, data["error"], trace, data["seconds"], output)
