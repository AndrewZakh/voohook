"""The `voohook submodule` subcommand (port of submodule-hook's CLI).

Read-only verdicts: the pre-commit pin check and the pre-push
dangling-commit check. Exit codes follow the shared contract.
"""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path
from typing import List, Optional, Sequence

from ..core import git as gittools
from ..core.exitcodes import EXIT_BLOCKED, EXIT_CONFIG_ERROR, EXIT_OK
from ..core.output import configure_logging
from .config import AppConfig, ConfigError, load_config
from .hook import Reporter, run_hook, run_push_hook

log = logging.getLogger("voohook")


def add_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--config", help="path to the YAML config (default: env.yml in the repository root)"
    )
    parser.add_argument(
        "--repo", default=".", help="path inside the target git repository (default: cwd)"
    )
    parser.add_argument(
        "--push",
        action="store_true",
        help="pre-push mode: read pushed refs from stdin and verify the submodule "
        "commits they reference exist on the submodules' remotes",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="validator mode for CI: verify pins read-only; exit 1 if the pre-commit "
        "hook would block (submodule_hook.on_error=warn is ignored)",
    )
    parser.add_argument("--remote", help="override submodule_hook.remote")
    parser.add_argument(
        "--no-fetch",
        action="store_true",
        help="work offline: no fetch, use existing remote-tracking refs",
    )
    parser.add_argument("--on-error", choices=["fail", "warn"], help="override submodule_hook.on_error")
    # git passes the destination remote name and URL to the pre-push hook;
    # they are not used but must be accepted
    parser.add_argument("push_remote", nargs="*", help=argparse.SUPPRESS)


def run(args: argparse.Namespace) -> int:
    try:
        root = gittools.repo_root(Path(args.repo).resolve())
        cfg = load_config(args.config, repo_root=root)
    except (ConfigError, gittools.GitError) as exc:
        print(f"voohook: {exc}", file=sys.stderr)
        return EXIT_CONFIG_ERROR
    if cfg is None:
        return EXIT_OK  # no env.yml / no submodules section: nothing is pinned
    _apply_overrides(cfg, args)

    reporter = Reporter(quiet=getattr(args, "quiet", False))
    if args.push:
        return push_flow(cfg, repo=root, reporter=reporter)
    return pre_commit_flow(cfg, repo=root, reporter=reporter, check=args.check)


def pre_commit_flow(
    cfg: AppConfig, repo: Path, reporter: Reporter, check: bool = False
) -> int:
    """The shared pre-commit path: direct CLI, CI --check, and the umbrella."""
    if check:
        cfg.hook.on_error = "fail"  # the validator is always strict
    try:
        result = run_hook(cfg, repo=repo, reporter=reporter)
    except ConfigError as exc:
        print(f"voohook: {exc}", file=sys.stderr)
        return EXIT_CONFIG_ERROR
    except gittools.GitError as exc:
        if not check and cfg.hook.on_error == "warn":
            print(f"voohook: {exc} (on_error=warn, continuing)", file=sys.stderr)
            return EXIT_OK
        print(f"voohook: {exc}", file=sys.stderr)
        return EXIT_BLOCKED

    if result.hard_failures:
        if check:
            reporter.error(
                "voohook: pin check failed — the pre-commit hook would block: "
                f"{', '.join(result.hard_failures)} (fix commands above)"
            )
            return EXIT_BLOCKED
        if cfg.hook.on_error == "warn":
            print(
                "voohook: on_error=warn — the commit is allowed through, "
                "but the config and submodule diverged: " + ", ".join(result.hard_failures),
                file=sys.stderr,
            )
            return EXIT_OK
        reporter.error(
            "voohook: commit blocked — config and submodule diverged: "
            f"{', '.join(result.hard_failures)} (fix commands above)"
        )
        return EXIT_BLOCKED
    if check:
        reporter.info("voohook: pin check passed")
    return EXIT_OK


def push_flow(
    cfg: AppConfig, repo: Path, reporter: Reporter, ref_lines: Optional[List[str]] = None
) -> int:
    """The shared pre-push path; ref_lines default to stdin (git passes them)."""
    if ref_lines is None:
        ref_lines = sys.stdin.read().splitlines()
    try:
        result = run_push_hook(cfg, repo=repo, ref_lines=ref_lines, reporter=reporter)
    except gittools.GitError as exc:
        if cfg.hook.on_error == "warn":
            print(f"voohook: {exc} (on_error=warn, continuing)", file=sys.stderr)
            return EXIT_OK
        print(f"voohook: {exc}", file=sys.stderr)
        return EXIT_BLOCKED
    if result.failures:
        if cfg.hook.on_error == "warn":
            print(
                "voohook: on_error=warn — the push is allowed through, "
                "but there are dangling submodule commits: " + ", ".join(result.failures),
                file=sys.stderr,
            )
            return EXIT_OK
        reporter.error(
            "voohook: push blocked — dangling submodule commits (fix commands above)"
        )
        return EXIT_BLOCKED
    return EXIT_OK


def build_parser() -> argparse.ArgumentParser:
    """A standalone parser (tests, direct use): `voohook submodule` flags."""
    parser = argparse.ArgumentParser(
        prog="voohook submodule",
        description="Submodule pin enforcement: keep submodules on the commits pinned in env.yml.",
    )
    parser.add_argument("-v", "--verbose", action="count", default=0, help="debug output")
    parser.add_argument("-q", "--quiet", action="store_true", help="suppress informational output")
    add_arguments(parser)
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    configure_logging(quiet=args.quiet, verbose=args.verbose)
    return run(args)


def _apply_overrides(cfg: AppConfig, args: argparse.Namespace) -> None:
    if args.remote:
        cfg.hook.remote = args.remote
    if args.no_fetch:
        cfg.hook.fetch = False
    if args.on_error:
        cfg.hook.on_error = args.on_error
