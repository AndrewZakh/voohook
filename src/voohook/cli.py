"""voohook command line: `voohook version`, `voohook submodule`,
the umbrella entries `voohook pre-commit` / `voohook pre-push`,
and the combined CI validator `voohook --check`.

The umbrella is the install target: `.git/hooks/pre-commit` runs
`exec voohook pre-commit "$@"`, `.git/hooks/pre-push` runs
`exec voohook pre-push "$@"` — both scripts never need rewriting.
"""

import argparse
import sys
from pathlib import Path
from typing import Callable, Optional, Sequence

from .core import git as core_git
from .core.exitcodes import EXIT_CONFIG_ERROR, EXIT_OK
from .core.output import configure_logging, prefixed
from .submodule import cli as submodule_cli
from .submodule import pre_commit as submodule_pre_commit
from .submodule import pre_push as submodule_pre_push
from .submodule.config import ConfigError as SubmoduleConfigError
from .submodule.config import load_config as load_submodule_config
from .version import cli as version_cli
from .version import pre_commit as version_pre_commit


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="voohook",
        description="Git hooks that keep your version and your submodule pins honest.",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="CI validator: run both checks, exit 0 only when both pass",
    )
    parser.add_argument(
        "--repo", default=".", help="path inside the target repository (used by --check)"
    )
    parser.add_argument("-v", "--verbose", action="count", default=0, help="debug output")
    parser.add_argument("-q", "--quiet", action="store_true", help="warnings only")
    sub = parser.add_subparsers(dest="command")
    version_parser = sub.add_parser(
        "version", help="branch-driven semver bump (pre-commit)"
    )
    version_cli.add_arguments(version_parser)
    submodule_parser = sub.add_parser(
        "submodule", help="submodule pin enforcement (pre-commit / --push)"
    )
    submodule_cli.add_arguments(submodule_parser)
    sub.add_parser(
        "pre-commit", help="the pre-commit hook: version bump, then submodule verdicts"
    )
    pre_push_parser = sub.add_parser(
        "pre-push", help="the pre-push hook: no dangling submodule commits reach the remote"
    )
    # git passes the destination remote name and URL; accepted, not used
    pre_push_parser.add_argument("push_remote", nargs="*", help=argparse.SUPPRESS)
    return parser


def _first_nonzero(stages: Sequence[Callable[[], int]]) -> int:
    """Run stages in order; the first nonzero exit wins, the rest are skipped."""
    for stage in stages:
        code = stage()
        if code != EXIT_OK:
            return code
    return EXIT_OK


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    configure_logging(quiet=args.quiet, verbose=args.verbose)

    if args.command == "version":
        return version_cli.run(args)
    if args.command == "submodule":
        return submodule_cli.run(args)
    if args.command == "pre-commit":
        # version first: it writes (bump + git add) — the read-only submodule
        # verdicts must see the index exactly as this commit will carry it
        return _first_nonzero([version_pre_commit, submodule_pre_commit])
    if args.command == "pre-push":
        return _first_nonzero([submodule_pre_push])

    if args.command is None and not args.check:
        build_parser().print_help()
        return EXIT_CONFIG_ERROR

    return _combined_check(Path(args.repo))


def _combined_check(repo: Path) -> int:
    """`voohook --check`: the version check, then the submodule check —
    exit 0 only when both pass (the first failure wins, like the umbrella)."""
    try:
        root = core_git.repo_root(repo.resolve())
    except core_git.GitError as exc:
        print(prefixed("voohook", str(exc)), file=sys.stderr)
        return EXIT_CONFIG_ERROR

    code = version_cli.check_flow(root)
    if code != EXIT_OK:
        return code

    try:
        sub_cfg = load_submodule_config(None, repo_root=root)
    except (SubmoduleConfigError, core_git.GitError) as exc:
        print(prefixed("voohook", str(exc)), file=sys.stderr)
        return EXIT_CONFIG_ERROR
    if sub_cfg is None:
        return EXIT_OK  # nothing pinned: the submodule check passes quietly
    from .submodule.hook import Reporter

    return submodule_cli.pre_commit_flow(
        sub_cfg, repo=root, reporter=Reporter(quiet=True), check=True
    )


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
