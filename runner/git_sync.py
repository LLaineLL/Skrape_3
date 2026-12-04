"""VM vietējais Git (scrapers/ un config/): izmaiņu vēsture un iespēja atsaukt labojumu.

Katra nosūtīšana no Posit = viens commit ar autoru un aprakstu. Rezerves kopiju uz
GitHub/GitLab nosūta Posit lietotne, nevis VM, tāpēc VM nav ne push, ne `git pull`.

Palaišana (VM to dara likmes-cmd):
    python -m runner.git_sync commit --autors "Vārds" --apraksts "Citadele: labots termiņu parsētājs"
"""
import argparse
import os
import re
import subprocess
import sys
from pathlib import Path

TRACKED = ["scrapers", "config", ".gitignore"]


class GitError(Exception):
    pass


def _git(repo: Path, *args: str, timeout: int = 60) -> str:
    result = subprocess.run(
        ["git", "-c", "user.name=likmes-vm", "-c", "user.email=likmes-vm@localhost", *args],
        cwd=repo, capture_output=True, text=True, encoding="utf-8", timeout=timeout,
        env={**os.environ, "GIT_TERMINAL_PROMPT": "0"},
    )
    if result.returncode != 0:
        raise GitError((result.stderr or result.stdout).strip())
    return result.stdout.strip()


def author_line(name: str) -> str:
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
    _git(repo, "commit", "--author", author_line(author.strip()), "-m", message.strip())
    return _git(repo, "rev-parse", "--short", "HEAD")


def main() -> None:
    from .run_all import app_dir

    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description="VM vietējais Git")
    sub = parser.add_subparsers(dest="command", required=True)
    c = sub.add_parser("commit")
    c.add_argument("--autors", required=True)
    c.add_argument("--apraksts", required=True)
    args = parser.parse_args()

    try:
        commit_id = commit(app_dir(), args.autors, args.apraksts)
    except GitError as e:
        print(f"KĻŪDA: commit neizdevās: {e}")
        sys.exit(1)
    print(f"COMMIT: {commit_id}" if commit_id else "COMMIT: nav izmaiņu")


if __name__ == "__main__":
    main()
