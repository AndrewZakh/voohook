"""voohook command line: `voohook version`, `voohook submodule`,
the umbrella entries `voohook pre-commit` / `voohook pre-push`,
and the combined CI validator `voohook --check`.

The umbrella is the install target: `.git/hooks/pre-commit` runs
`exec voohook pre-commit "$@"` and never needs rewriting — domains that are
not ported yet report and skip (task registry: .jearless/tasks.yml).
"""

import argparse
import sys
from typing import Callable, Optional, Sequence

from .core.exitcodes import EXIT_CONFIG_ERROR, EXIT_OK
from .core.output import configure_logging
from .submodule import cli as submodule_cli
from .submodule import pre_commit as submodule_pre_commit
from .submodule import pre_push as submodule_pre_push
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

    print(
        "voohook: not implemented yet — migration in progress, see .jearless/tasks.yml",
        file=sys.stderr,
    )
    return EXIT_CONFIG_ERROR


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
