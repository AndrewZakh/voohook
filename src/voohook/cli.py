"""voohook command line: `voohook version`, `voohook submodule`,
and the combined CI validator `voohook --check`.

Migration skeleton — the subcommands land from the parent projects
task by task; the registry lives in .jearless/tasks.yml.
"""

import argparse
import sys
from typing import Optional, Sequence

from .core.exitcodes import EXIT_CONFIG_ERROR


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
    sub = parser.add_subparsers(dest="command")
    sub.add_parser("version", help="branch-driven semver bump (pre-commit)")
    sub.add_parser("submodule", help="submodule pin enforcement (pre-commit / --push)")
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = build_parser().parse_args(argv)

    if args.command is None and not args.check:
        build_parser().print_help()
        return EXIT_CONFIG_ERROR

    print(
        "voohook: not implemented yet — migration in progress, "
        "see .jearless/tasks.yml",
        file=sys.stderr,
    )
    return EXIT_CONFIG_ERROR


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
