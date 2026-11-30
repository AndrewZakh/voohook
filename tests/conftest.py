"""Fixtures: throwaway git repositories, as the parent projects' e2e tests do."""

import subprocess
from pathlib import Path

import pytest


def run_git(args, cwd: Path) -> None:
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True)


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    """A fresh repo on main with one committed env.yml."""
    root = tmp_path / "repo"
    root.mkdir()
    run_git(["init", "-q", "-b", "main"], root)
    run_git(["config", "user.email", "test@example.com"], root)
    run_git(["config", "user.name", "test"], root)
    run_git(["config", "commit.gpgsign", "false"], root)
    (root / "env.yml").write_text("version: v0.0.1\n", encoding="utf-8")
    run_git(["add", "env.yml"], root)
    run_git(["commit", "-qm", "init"], root)
    return root


@pytest.fixture
def repo_with_remote(tmp_path: Path, repo: Path):
    """The repo plus a bare clone wired up as its `origin`."""
    bare = tmp_path / "origin.git"
    run_git(["clone", "-q", "--bare", str(repo), str(bare)], tmp_path)
    run_git(["remote", "add", "origin", str(bare)], repo)
    run_git(["fetch", "-q", "origin"], repo)
    return repo, bare
