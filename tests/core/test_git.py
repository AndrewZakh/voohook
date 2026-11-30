"""voohook.core.git — the wrappers are thin, so the tests talk to real git."""

import subprocess
from pathlib import Path

import pytest

from tests.conftest import run_git
from voohook.core import git as g
from voohook.core.git import GitError

GITLINK_SHA = "1234567890abcdef1234567890abcdef12345678"


def test_repo_root_from_a_subdirectory(repo: Path) -> None:
    nested = repo / "a" / "b"
    nested.mkdir(parents=True)
    assert g.repo_root(nested) == g.repo_root(repo)


def test_repo_root_outside_git_raises(tmp_path: Path) -> None:
    with pytest.raises(GitError):
        g.repo_root(tmp_path)


def test_current_branch_and_detached_head(repo: Path) -> None:
    assert g.current_branch(repo) == "main"
    run_git(["checkout", "-q", "--detach", "HEAD"], repo)
    assert g.current_branch(repo) is None


def test_ref_exists(repo: Path) -> None:
    assert g.ref_exists(repo, "main")
    assert g.ref_exists(repo, "HEAD~0")
    assert not g.ref_exists(repo, "no-such-ref")


def test_is_merge_in_progress(repo: Path) -> None:
    assert not g.is_merge_in_progress(repo)
    # stage a real conflict: both branches rewrite the same line
    run_git(["checkout", "-qb", "other"], repo)
    (repo / "env.yml").write_text("version: v0.0.2\n", encoding="utf-8")
    run_git(["commit", "-qam", "other"], repo)
    run_git(["checkout", "-q", "main"], repo)
    (repo / "env.yml").write_text("version: v0.0.3\n", encoding="utf-8")
    run_git(["commit", "-qam", "main"], repo)
    subprocess.run(["git", "merge", "--no-ff", "other"], cwd=repo, capture_output=True)
    assert g.is_merge_in_progress(repo)
    run_git(["merge", "--abort"], repo)
    assert not g.is_merge_in_progress(repo)


def test_read_file_from_ref(repo: Path) -> None:
    assert g.read_file_from_ref(repo, "HEAD", "env.yml") == "version: v0.0.1\n"
    assert g.read_file_from_ref(repo, "HEAD", "no-such-file") is None


def test_staged_text_tracks_the_index_not_the_worktree(repo: Path) -> None:
    assert g.staged_text(repo, "env.yml") == "version: v0.0.1\n"
    (repo / "env.yml").write_text("version: v9.9.9\n", encoding="utf-8")
    assert g.staged_text(repo, "env.yml") == "version: v0.0.1\n"  # unstaged
    g.stage(repo, "env.yml")
    assert g.staged_text(repo, "env.yml") == "version: v9.9.9\n"
    assert g.staged_text(repo, "never-tracked.txt") is None


def test_index_and_tree_gitlink(repo: Path) -> None:
    assert g.index_gitlink(repo, "libs/x") is None
    run_git(["update-index", "--add", "--cacheinfo", f"160000,{GITLINK_SHA},libs/x"], repo)
    assert g.index_gitlink(repo, "libs/x") == ("160000", GITLINK_SHA)
    run_git(["commit", "-qm", "add gitlink"], repo)
    assert g.tree_gitlink(repo, "HEAD", "libs/x") == ("160000", GITLINK_SHA)
    assert g.tree_gitlink(repo, "HEAD", "env.yml") != ("160000", GITLINK_SHA)


def test_remote_helpers(repo_with_remote) -> None:
    repo, _bare = repo_with_remote
    assert g.has_remote(repo, "origin")
    assert not g.has_remote(repo, "upstream")
    assert "main" in g.ls_remote_heads(repo, "origin")
    g.fetch(repo, "origin", "main")
    assert "main" in g.remote_heads_local(repo, "origin")
    run_git(["checkout", "-qb", "feature/x"], repo)
    run_git(["push", "-q", "origin", "feature/x"], repo)
    assert "feature/x" in g.ls_remote_heads(repo, "origin")


def test_fetch_missing_branch_raises(repo_with_remote) -> None:
    repo, _bare = repo_with_remote
    with pytest.raises(GitError):
        g.fetch(repo, "origin", "no-such-branch")


def test_rev_list_touching(repo: Path) -> None:
    touching = g.rev_list_touching(repo, base=None, tip="main", path="env.yml")
    assert len(touching) == 1  # the init commit
    assert g.rev_list_touching(repo, base=None, tip="main", path="other") == []


def test_submodule_checkout_without_submodules(repo: Path) -> None:
    assert g.submodule_checkout(repo, "libs/absent") is None
    assert g.sub_fetch(repo, "libs/absent") is None
