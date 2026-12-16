"""Vai VM ir šīs lietotnes VM koda versija (cilne „Iestatījumi”).

Salīdzina tos pašus failus, ko sūta poga „Atjaunināt VM kodu” (runner/*.py un kopīgos moduļus
scrapers/), un komandu likmes-cmd, ko VM uzstāda tikai vm/setup.sh. Rindu beigas (CRLF/LF)
netiek ņemtas vērā: Windows datorā Git failus var izņemt ar CRLF, bet saturs ir tas pats.
"""
from dataclasses import dataclass, field

from sync.vm import VMError
from vm_files import COMMON_MODULES, ROOT

COMMAND_PATH = "/usr/local/bin/likmes-cmd"


@dataclass
class CodeStatus:
    differ: list[str] = field(default_factory=list)    # VM ir cita versija
    missing: list[str] = field(default_factory=list)   # VM faila nav
    command: str = "same"                              # same / differ / unknown (likmes-cmd)
    error: str = ""                                    # pārbaude neizdevās (VM nav sasniedzama u. c.)

    @property
    def up_to_date(self) -> bool:
        return not self.differ and not self.missing and self.command != "differ"

    @property
    def outdated(self) -> bool:
        """VM kods noteikti atšķiras (ja pārbaude neizdevās, to nezina)."""
        return not self.error and not self.up_to_date


def _same(a: bytes, b: bytes) -> bool:
    return a.replace(b"\r\n", b"\n") == b.replace(b"\r\n", b"\n")


def app_code_files() -> list[str]:
    """Faili, ko „Atjaunināt VM kodu” vienmēr nosūta (ceļi VM mapē)."""
    common = [f"scrapers/{n}" for n in COMMON_MODULES if (ROOT / "scrapers" / n).exists()]
    return common + [f"runner/{p.name}" for p in sorted((ROOT / "runner").glob("*.py"))]


def code_status(vm) -> CodeStatus:
    status = CodeStatus()
    rels = app_code_files()
    on_vm = vm.read_many(rels)  # visi faili vienā komandā — pārbaude notiek, atverot lietotni
    for rel in rels:
        if rel not in on_vm:
            status.missing.append(rel)
        elif not _same(on_vm[rel], (ROOT / rel).read_bytes()):
            status.differ.append(rel)
    try:  # setup.sh komandā ieliek VM mapes ceļu
        result = vm.run(["cat", COMMAND_PATH], timeout=30)
    except (VMError, OSError):  # komandu nevar nolasīt — failu salīdzinājums tik un tā ir noderīgs
        result = None
    if result is None or not result.ok:
        status.command = "unknown"
    else:
        local = (ROOT / "vm" / "likmes-cmd").read_bytes().replace(b"@APP_DIR@", str(vm.app_dir).encode())
        status.command = "same" if _same(result.out.encode("utf-8"), local) else "differ"
    return status
