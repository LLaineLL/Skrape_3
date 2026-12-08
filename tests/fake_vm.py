"""VM atdarinājums testiem: tā pati saskarne kā sync.vm.VMClient, bet lokālā mapē."""
import subprocess
from pathlib import Path, PurePosixPath

from runner import db, git_sync
from sync.vm import WRITABLE, CmdResult, VMError


class FakeVM:
    def __init__(self, root: Path) -> None:
        self.root = Path(root)
        self.host, self.user, self.port, self.app_dir = "fake", "posit", 22, PurePosixPath("/opt/likmes")
        self.started: list[list[str]] = []

    def _p(self, rel: str) -> Path:
        return self.root / rel

    def read_bytes(self, rel: str) -> bytes:
        return self._p(rel).read_bytes()

    def read_text(self, rel: str) -> str:
        return self.read_bytes(rel).decode("utf-8-sig")

    def listdir(self, rel: str) -> list[str]:
        p = self._p(rel)
        return sorted(x.name for x in p.iterdir()) if p.is_dir() else []

    def write_bytes(self, rel: str, data: bytes) -> None:
        if not rel.startswith(WRITABLE):
            raise VMError(f"Nedrīkst rakstīt {rel}")
        self._p(rel).parent.mkdir(parents=True, exist_ok=True)
        self._p(rel).write_bytes(data)

    def write_text(self, rel: str, text: str) -> None:
        self.write_bytes(rel, text.encode("utf-8"))

    def remove(self, rel: str) -> None:
        if not rel.startswith(WRITABLE):
            raise VMError(f"Nedrīkst dzēst {rel}")
        self._p(rel).unlink()

    def run(self, argv: list[str], timeout: int = 120) -> CmdResult:
        if argv[0] == "pgrep":
            return CmdResult(1, "", "")
        if argv[0] == "test":
            return CmdResult(0 if self._p(argv[-1]).exists() else 1, "", "")
        r = subprocess.run(argv, cwd=self.root, capture_output=True, text=True, encoding="utf-8")
        return CmdResult(r.returncode, r.stdout, r.stderr.strip())

    def start(self, argv: list[str]) -> None:
        self.started.append(argv)

    def likmes_cmd(self, *args: str, timeout: int = 120, input: str | None = None) -> CmdResult:
        if args[0] == "banks":
            conn = db.connect(self.root)
            out = f"KONTROLSUMMA: {db.checksum(conn)}\n{db.table_csv(conn)}"
            conn.close()
            return CmdResult(0, out, "")
        if args[0] == "banks-save":
            out = db.save(self.root, input or "", args[3], args[1], args[2])
            return CmdResult(0 if out.startswith(("COMMIT", "KONFLIKTS")) else 1, out + "\n", "")
        assert args[0] == "commit"
        commit_id = git_sync.commit(self.root, args[1], args[2])
        return CmdResult(0, f"COMMIT: {commit_id}\n" if commit_id else "COMMIT: nav izmaiņu\n", "")
