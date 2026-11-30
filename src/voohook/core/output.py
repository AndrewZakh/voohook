"""Consistent human-facing output across both subcommands.

Human logs go to stderr (stdout stays clean for --json and --graph output);
messages are prefixed with the subcommand name ("voohook: …") so hook output
is attributable when several hooks run in one commit.
"""

from __future__ import annotations

import logging


def configure_logging(quiet: bool, verbose: int) -> None:
    """INFO by default, DEBUG with -v, WARNING with -q; plain messages."""
    level = logging.WARNING if quiet else (logging.DEBUG if verbose else logging.INFO)
    # force=True: the last word is ours even when pytest or another hook
    # configured the root logger first
    logging.basicConfig(level=level, format="%(message)s", force=True)


def prefixed(prog: str, message: str) -> str:
    """The one-line message shape every voohook entry point uses."""
    return f"{prog}: {message}"
