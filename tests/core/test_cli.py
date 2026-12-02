"""Umbrella entries: dispatch, aggregation, and the migration stubs."""

from voohook.cli import _first_nonzero, main
from voohook.core.exitcodes import EXIT_BLOCKED, EXIT_CONFIG_ERROR, EXIT_OK


def test_first_nonzero_wins_and_stops() -> None:
    calls = []

    def ok() -> int:
        calls.append("ok")
        return EXIT_OK

    def blocked() -> int:
        calls.append("blocked")
        return EXIT_BLOCKED

    def never() -> int:
        calls.append("never")
        return EXIT_CONFIG_ERROR

    assert _first_nonzero([ok, blocked, never]) == EXIT_BLOCKED
    assert calls == ["ok", "blocked"]  # early stop: later stages never run


def test_first_nonzero_all_ok() -> None:
    assert _first_nonzero([lambda: EXIT_OK, lambda: EXIT_OK]) == EXIT_OK


def test_pre_commit_umbrella_outside_a_repo(tmp_path, monkeypatch) -> None:
    # isolated cwd: the umbrella must never touch the host repository
    # (a bare main(["pre-commit"]) once bumped the real repo's env.yml)
    monkeypatch.chdir(tmp_path)
    assert main(["pre-commit"]) == EXIT_CONFIG_ERROR


def test_pre_push_umbrella_outside_a_repo(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    # the submodule stage is real now: outside a repo it fails with exit 2
    assert main(["pre-push"]) == EXIT_CONFIG_ERROR


def test_bare_invocation_prints_help_and_exits_2(capsys) -> None:
    assert main([]) == EXIT_CONFIG_ERROR
    assert "voohook" in capsys.readouterr().out


def test_version_subcommand_is_implemented(tmp_path) -> None:
    # version/1 landed: outside a git repository it fails with exit 2 —
    # the config/repo error, not the migration "not implemented" answer
    assert main(["version", "--repo", str(tmp_path / "nowhere")]) == EXIT_CONFIG_ERROR


def test_submodule_subcommand_is_implemented(tmp_path) -> None:
    # submodule/1 landed: outside a git repository — exit 2, not "not implemented"
    assert main(["submodule", "--repo", str(tmp_path / "nowhere")]) == EXIT_CONFIG_ERROR


# --- the combined CI validator (`voohook --check`) ---


def _mini_repo(tmp_path):
    """A trunk repo with a bare origin: main at v0.0.1."""
    import subprocess

    def git(*args, cwd):
        subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True)

    bare = tmp_path / "origin.git"
    work = tmp_path / "work"
    git("init", "--bare", "-b", "main", str(bare), cwd=tmp_path)
    git("init", "-b", "main", str(work), cwd=tmp_path)
    git("config", "user.email", "t@example.com", cwd=work)
    git("config", "user.name", "t", cwd=work)
    (work / "env.yml").write_text("version: v0.0.1\n", encoding="utf-8")
    git("add", "env.yml", cwd=work)
    git("commit", "-m", "init", cwd=work)
    git("remote", "add", "origin", str(bare), cwd=work)
    git("push", "-q", "-u", "origin", "main", cwd=work)
    return work


def test_combined_check_passes_on_main(tmp_path):
    work = _mini_repo(tmp_path)
    assert main(["--check", "--repo", str(work)]) == EXIT_OK


def test_combined_check_blocks_stale_feature(tmp_path):
    import subprocess

    work = _mini_repo(tmp_path)
    subprocess.run(["git", "checkout", "-q", "-b", "feature/x"], cwd=work, check=True,
                   capture_output=True)
    # the hook never ran: the feature still carries main's version — stale
    assert main(["--check", "--repo", str(work)]) == EXIT_BLOCKED


def test_combined_check_without_env_yml_is_quiet_ok(tmp_path):
    import subprocess

    work = _mini_repo(tmp_path)
    (work / "env.yml").unlink()
    subprocess.run(["git", "rm", "-q", "env.yml"], cwd=work, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-qm", "drop env"], cwd=work, check=True, capture_output=True)
    subprocess.run(["git", "push", "-q", "origin", "main"], cwd=work, check=True,
                   capture_output=True)
    assert main(["--check", "--repo", str(work)]) == EXIT_OK


def test_combined_check_outside_a_repo(tmp_path):
    assert main(["--check", "--repo", str(tmp_path / "nowhere")]) == EXIT_CONFIG_ERROR
