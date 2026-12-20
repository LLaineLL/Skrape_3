"""Rezerves kopija: VM scrapers/ un config/ satura kopija privātā Git repozitorijā.

Sūta lietotne (nevis VM). Lietotnes failu sistēma var būt pagaidu, tāpēc katru reizi
zara main pēdējā versija tiek ielādēta pagaidu mapē, saturs aizvietots ar pašreizējo VM saturu
(pilna kopija), izveidots commit un izpildīts push. Tā rezerves kopija vienmēr sakrīt ar VM.

Iestatījumi: BACKUP_REPO_URL (git@... vai https://...), BACKUP_SSH_KEY (ceļš vai atslēgas teksts).
"""
import os
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from runner.git_sync import author_line

from .vm import VMError, secret_key_text

BRANCH = "main"


@dataclass
class BackupResult:
    ok: bool
    message: str
    time: str = ""

    def __post_init__(self) -> None:
        self.time = self.time or datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _git(cwd: Path, env: dict, *args: str) -> str:
    result = subprocess.run(
        ["git", "-c", "user.name=likmes-lietotne", "-c", "user.email=likmes-lietotne@localhost", *args],
        cwd=cwd, env=env, capture_output=True, text=True, encoding="utf-8", timeout=120,
    )
    if result.returncode != 0:
        raise RuntimeError((result.stderr or result.stdout).strip())
    return result.stdout.strip()


def _ssh_env(work: Path) -> dict:
    """Git vide ar deploy key; atslēgas teksts tiek ierakstīts pagaidu failā ar tiesībām 600."""
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0"}
    value = os.getenv("BACKUP_SSH_KEY", "").strip()
    if not value:
        return env  # piem., lokāls ceļš testos
    # Atslēgu vienmēr pārraksta pagaidu failā: secret_key_text atpazīst ceļu, PEM un base64.
    # Garu base64 nedrīkst pārbaudīt ar Path.is_file() — Linux met „File name too long”.
    key_file = work / "deploy_key"
    # write_bytes: Windows write_text ierakstītu CRLF, un ssh tādu atslēgu nepieņem („invalid format”)
    key_file.write_bytes(secret_key_text(value).replace("\r\n", "\n").encode("utf-8"))
    key_file.chmod(0o600)
    env["GIT_SSH_COMMAND"] = (f'ssh -i "{key_file.as_posix()}" -o IdentitiesOnly=yes '
                              "-o BatchMode=yes -o StrictHostKeyChecking=accept-new")
    return env


def push_snapshot(files: dict[str, bytes], author: str, message: str) -> BackupResult:
    """files — {relatīvais ceļš: saturs} no VM (scrapers/, config/). Kļūdas tiek atgrieztas, nevis izmestas."""
    url = os.getenv("BACKUP_REPO_URL", "").strip()
    if not url:
        return BackupResult(False, "BACKUP_REPO_URL nav iestatīts — rezerves kopija netika nosūtīta")
    with tempfile.TemporaryDirectory(prefix="likmes_rezerve_") as tmp:
        work = Path(tmp)
        repo = work / "repo"
        try:
            env = _ssh_env(work)
            repo.mkdir()
            _git(repo, env, "init", "--quiet")
            _git(repo, env, "remote", "add", "origin", url)
            # ls-remote kļūda = nav savienojuma; tukša atbilde = jauns, tukšs repozitorijs
            if _git(repo, env, "ls-remote", "--heads", "origin", BRANCH):
                _git(repo, env, "fetch", "--quiet", "--depth", "1", "origin", BRANCH)
                _git(repo, env, "checkout", "--quiet", "-B", BRANCH, "FETCH_HEAD")
            else:
                _git(repo, env, "checkout", "--quiet", "--orphan", BRANCH)
            for item in repo.iterdir():  # pilna kopija: vecos failus izdzēš, paliek tikai .git
                if item.name != ".git":
                    shutil.rmtree(item) if item.is_dir() else item.unlink()
            for rel, data in files.items():
                path = repo / rel
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(data)
            _git(repo, env, "add", "--all")
            if not _git(repo, env, "status", "--porcelain"):
                return BackupResult(True, "Rezerves kopija jau sakrīt ar VM")
            _git(repo, env, "commit", "--quiet", "--author", author_line(author), "-m", message)
            _git(repo, env, "push", "--quiet", "origin", f"HEAD:refs/heads/{BRANCH}")
        except (RuntimeError, VMError, OSError, subprocess.TimeoutExpired) as e:
            return BackupResult(False, f"Rezerves kopija neizdevās: {e}")
    return BackupResult(True, "Rezerves kopija nosūtīta")
