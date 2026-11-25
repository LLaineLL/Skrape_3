"""VM vietējais Git (scrapers/ un config/) un rezerves kopija.

Katra nosūtīšana no Posit = viens commit ar autoru un aprakstu, pēc tam push uz
rezerves repozitoriju (BACKUP_REPO_URL). Neizdevies push labojumu neatceļ — tas tiek
atkārtots nākamajā commit vai iknedēļas palaidienā. `git pull` šeit nekad netiek izsaukts:
rezerves repozitorijs ir tikai kopija avārijas atjaunošanai.

Palaišana (VM to dara likmes-cmd):
    python -m runner.git_sync commit --autors "Vārds" --apraksts "Citadele: labots termiņu parsētājs"
    python -m runner.git_sync push
"""
import argparse
import json
import logging
import os
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path

log = logging.getLogger(__name__)

TRACKED = ["scrapers", "config", ".gitignore"]
STATUS_FILE = "git_statuss.json"
BRANCH = "main"
# Bez jautājumiem terminālī; jaunu servera atslēgu pieņem pirmajā reizē
GIT_ENV = {"GIT_SSH_COMMAND": "ssh -o BatchMode=yes -o StrictHostKeyChecking=accept-new",
           "GIT_TERMINAL_PROMPT": "0"}


class GitError(Exception):
    pass


def _git(repo: Path, *args: str, timeout: int = 60) -> str:
    result = subprocess.run(
        ["git", "-c", "user.name=likmes-vm", "-c", "user.email=likmes-vm@localhost", *args],
        cwd=repo, capture_output=True, text=True, encoding="utf-8", timeout=timeout,
        env={**os.environ, **GIT_ENV},
    )
    if result.returncode != 0:
        raise GitError((result.stderr or result.stdout).strip())
    return result.stdout.strip()


def _author(name: str) -> str:
    # Git autoram vajag e-pastu; lietotājiem to neglabājam, tāpēc vietējs aizvietotājs
    slug = re.sub(r"[^a-z0-9]+", ".", name.lower()).strip(".") or "lietotajs"
    return f"{name} <{slug}@likmes.local>"


def commit(repo: Path, author: str, message: str) -> str | None:
    """Saglabā izmaiņas scrapers/ un config/. Atgriež commit id vai None, ja izmaiņu nav."""
    if not author.strip() or not message.strip():
        raise GitError("Autors un apraksts ir obligāti")
    _git(repo, "add", "--all", "--", *TRACKED)
    if not _git(repo, "status", "--porcelain", "--", *TRACKED):
        return None
    _git(repo, "commit", "--author", _author(author.strip()), "-m", message.strip())
    return _git(repo, "rev-parse", "--short", "HEAD")


def push(repo: Path, status_path: Path) -> dict:
    """Nosūta visus commit uz rezerves repozitoriju un saglabā rezultātu lietotnei."""
    url = os.getenv("BACKUP_REPO_URL", "").strip()
    status = {"laiks": datetime.now().isoformat(timespec="seconds"), "izdevās": False, "kļūda": ""}
    if not url:
        status["kļūda"] = "BACKUP_REPO_URL nav iestatīts"
    else:
        try:
            _git(repo, "push", url, f"HEAD:refs/heads/{BRANCH}", timeout=120)
            status["izdevās"] = True
        except (GitError, subprocess.TimeoutExpired) as e:
            status["kļūda"] = str(e)
    if status["kļūda"]:
        log.error("Rezerves kopijas push neizdevās: %s", status["kļūda"])
    Path(status_path).parent.mkdir(parents=True, exist_ok=True)
    Path(status_path).write_text(json.dumps(status, ensure_ascii=False, indent=1), encoding="utf-8")
    return status


def push_pending(repo: Path, status_path: Path) -> dict | None:
    """Atkārto push, ja iepriekšējais neizdevās (vai vēl nav mēģināts)."""
    try:
        previous = json.loads(Path(status_path).read_text(encoding="utf-8"))
        if previous.get("izdevās"):
            return None
    except (FileNotFoundError, json.JSONDecodeError):
        pass
    return push(repo, status_path)


def main() -> None:
    from dotenv import load_dotenv

    from .run_all import app_dir

    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    repo = app_dir()
    load_dotenv(repo / ".env")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    status_path = repo / "data" / STATUS_FILE

    parser = argparse.ArgumentParser(description="VM vietējais Git un rezerves kopija")
    sub = parser.add_subparsers(dest="command", required=True)
    c = sub.add_parser("commit")
    c.add_argument("--autors", required=True)
    c.add_argument("--apraksts", required=True)
    sub.add_parser("push")
    args = parser.parse_args()

    if args.command == "commit":
        try:
            commit_id = commit(repo, args.autors, args.apraksts)
        except GitError as e:
            print(f"KĻŪDA: commit neizdevās: {e}")
            sys.exit(1)
        print(f"COMMIT: {commit_id}" if commit_id else "COMMIT: nav izmaiņu")
    status = push(repo, status_path)
    # Labojums VM ir spēkā arī tad, ja push neizdevās — tāpēc izejas kods 0
    print("PUSH: izdevās" if status["izdevās"] else f"PUSH: neizdevās — {status['kļūda']}")


if __name__ == "__main__":
    main()
