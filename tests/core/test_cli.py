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
