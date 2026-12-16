"""Skripta drošības pārbaude pirms testa: testa process darbojas ar to pašu OS lietotāju kā lietotne, tāpēc
skripts, ko uzrakstījis MI (ko var ietekmēt bankas lapas teksts), nedrīkst piekļūt failiem, vides mainīgajiem
vai procesiem (piem., /proc/<pid>/environ ar lietotnes atslēgām).

Tā ir pamata aizsardzība (atļauto importu saraksts + aizliegtie nosaukumi), nevis pilna izolācija:
apzināti slēptu kodu tā var nepamanīt, tāpēc kopā ar to — MI tēriņu limits un atslēgu maiņas iespēja.
"""
import ast

# Moduļi, kas vajadzīgi likmju nolasīšanai; relatīvie imports (.base, .models, <banka>_common) atļauti vienmēr
ALLOWED_IMPORTS = {
    "re", "json", "math", "decimal", "datetime", "time", "dataclasses", "typing", "collections",
    "itertools", "functools", "html", "string", "unicodedata", "urllib.parse",
    "bs4", "httpx", "lxml", "lxml.html", "lxml.etree", "playwright.sync_api",
}
# Iebūvētās funkcijas, ar kurām var lasīt failus vai izpildīt/apslēpt citu kodu
FORBIDDEN_NAMES = {
    "open", "eval", "exec", "compile", "__import__", "getattr", "setattr", "delattr", "globals", "locals",
    "vars", "breakpoint", "input", "help", "exit", "quit",
}
# Atribūti, caur kuriem no atļauta moduļa var nokļūt līdz OS (piem., base.os.environ)
FORBIDDEN_ATTRS = {
    "os", "sys", "subprocess", "importlib", "builtins", "environ", "getenv", "system", "popen",
    "spawn", "execv", "execve", "fork", "pathlib", "Path", "shutil", "socket", "ctypes", "open",
    "read_text", "read_bytes", "write_text", "write_bytes", "set_input_files",
}
# Teksts, kas norāda uz lietotnes noslēpumiem vai lokāliem failiem
FORBIDDEN_TEXT = ("/proc", "environ", ".env", ".ssh", "id_rsa", "id_ed25519", "file://","api_key", "ssh_key")


def _module_ok(name: str) -> bool:
    return name in ALLOWED_IMPORTS or any(name.startswith(m + ".") for m in ("bs4", "lxml", "playwright.sync_api"))


def check(files: dict[str, str]) -> str:
    """files — {nosaukums: teksts}. Atgriež "" vai pirmās problēmas aprakstu (fails, rinda, kas un kāpēc)."""
    for name, text in files.items():
        try:
            tree = ast.parse(text)
        except SyntaxError:
            continue  # sintakses kļūdu parāda pats tests ar precīzu rindu
        for node in ast.walk(tree):
            problem = _node_problem(node)
            if problem:
                return (f"{name}.py, {getattr(node, 'lineno', '?')}. rinda: {problem}. Drošības dēļ tests netiek "
                        f"palaists — skripts drīkst tikai lejupielādēt bankas lapu (httpx/Playwright) un nolasīt "
                        f"likmes. Atļautie moduļi: {', '.join(sorted(ALLOWED_IMPORTS))} un .base, .models, "
                        f"<banka>_common.")
    return ""


def _node_problem(node: ast.AST) -> str:
    if isinstance(node, ast.Import):
        bad = [a.name for a in node.names if not _module_ok(a.name)]
        return f"neatļauts imports {', '.join(bad)}" if bad else ""
    if isinstance(node, ast.ImportFrom):
        if node.level == 0 and not _module_ok(node.module or ""):
            return f"neatļauts imports {node.module}"
        return ""
    if isinstance(node, ast.Name):
        if node.id in FORBIDDEN_NAMES:
            return f"neatļauta funkcija {node.id}()"
        if node.id.startswith("__") and node.id.endswith("__") and node.id != "__name__":
            return f"neatļauts nosaukums {node.id}"
    if isinstance(node, ast.Attribute):
        if node.attr in FORBIDDEN_ATTRS:
            return f"neatļauts atribūts .{node.attr}"
        if node.attr.startswith("__"):
            return f"neatļauts atribūts .{node.attr}"
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        low = node.value.lower()
        found = next((t for t in FORBIDDEN_TEXT if t in low), "")
        if found:
            return f"teksts „{found}” (lokāli faili vai noslēpumi)"
    return ""
