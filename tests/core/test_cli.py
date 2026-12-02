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


def test_pre_commit_umbrella_skips_unported_domains() -> None:
    assert main(["pre-commit"]) == EXIT_OK


def test_pre_push_umbrella_skips_unported_domains() -> None:
    assert main(["pre-push"]) == EXIT_OK


def test_bare_invocation_prints_help_and_exits_2(capsys) -> None:
    assert main([]) == EXIT_CONFIG_ERROR
    assert "voohook" in capsys.readouterr().out


def test_domain_subcommands_still_report_not_implemented(capsys) -> None:
    assert main(["version"]) == EXIT_CONFIG_ERROR
    assert "not implemented" in capsys.readouterr().err
