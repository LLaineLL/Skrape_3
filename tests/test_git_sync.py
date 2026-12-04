"""VM vietējā Git testi ar pagaidu repozitoriju."""
import subprocess
from pathlib import Path

import pytest

from runner import git_sync

GITIGNORE = Path(__file__).resolve().parents[1] / "vm" / "vm.gitignore"


def git(repo, *args) -> str:
    return subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True,
                          encoding="utf-8", check=True).stdout.strip()


@pytest.fixture
def repo(tmp_path):
    """Imitē VM_APP_DIR: scrapers/, config/, runner/ un data/ — Git seko tikai pirmajiem diviem."""
    app = tmp_path / "app"
    for folder in ("scrapers", "config", "runner", "data"):
        (app / folder).mkdir(parents=True)
    (app / ".gitignore").write_text(GITIGNORE.read_text(encoding="utf-8"), encoding="utf-8")
    (app / "scrapers" / "a_krajkonts.py").write_text("PRODUCT = 'krājkonts'\n", encoding="utf-8")
    (app / "config" / "banks.csv").write_text("regcode,url\n", encoding="utf-8")
    (app / "runner" / "run_all.py").write_text("# netiek sekots\n", encoding="utf-8")
    (app / "data" / "x.csv").write_text("netiek sekots\n", encoding="utf-8")
    git(app, "init", "-q", "-b", "main")
    return app


def test_commit_tracks_only_scrapers_and_config(repo):
    assert git_sync.commit(repo, "Laine", "Sākotnējā uzstādīšana")
    files = git(repo, "ls-files").splitlines()
    assert sorted(files) == [".gitignore", "config/banks.csv", "scrapers/a_krajkonts.py"]
    assert git(repo, "log", "-1", "--format=%an|%s") == "Laine|Sākotnējā uzstādīšana"


def test_commit_without_changes(repo):
    git_sync.commit(repo, "Laine", "pirmais")
    assert git_sync.commit(repo, "Laine", "otrais") is None


def test_lock_files_are_ignored(repo):
    (repo / "scrapers" / ".locks").mkdir()
    (repo / "scrapers" / ".locks" / "a_krajkonts.lock").write_text("Laine", encoding="utf-8")
    git_sync.commit(repo, "Laine", "pirmais")
    assert "scrapers/.locks/a_krajkonts.lock" not in git(repo, "ls-files")


def test_empty_author_rejected(repo):
    with pytest.raises(git_sync.GitError):
        git_sync.commit(repo, " ", "apraksts")
