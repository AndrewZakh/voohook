"""Submodule pin enforcement (port of submodule-hook onto voohook.core).

Read-only: verifies env.yml pins against the index and the remote,
blocks on divergence, never rewrites anything. Surfaces as
`voohook submodule` and as the second stage of the `voohook pre-commit`
umbrella (plus the whole `voohook pre-push` umbrella).
"""

import logging
import sys
from pathlib import Path

from ..core import git as gittools
from ..core.exitcodes import EXIT_CONFIG_ERROR, EXIT_OK
from .cli import pre_commit_flow, push_flow
from .config import AppConfig, ConfigError, load_config
from .hook import Reporter, run_hook, run_push_hook  # noqa: F401  (re-exports)

log = logging.getLogger("voohook")

__all__ = [
    "AppConfig",
    "ConfigError",
    "Reporter",
    "load_config",
    "pre_commit",
    "pre_push",
    "run_hook",
    "run_push_hook",
]


def _load(repo_cwd: Path):
    """(root, cfg|None) for the umbrella; config problems exit 2."""
    root = gittools.repo_root(repo_cwd)
    return root, load_config(None, repo_root=root)


def pre_commit() -> int:
    """The submodule stage of the pre-commit umbrella: read-only pin verdicts.

    No config / no submodules section is a quiet 0 — the umbrella must not
    punish repositories that simply pin nothing.
    """
    try:
        root, cfg = _load(Path("."))
    except (ConfigError, gittools.GitError) as exc:
        print(f"voohook: {exc}", file=sys.stderr)
        return EXIT_CONFIG_ERROR
    if cfg is None:
        return EXIT_OK
    return pre_commit_flow(cfg, repo=root, reporter=Reporter())


def pre_push() -> int:
    """The pre-push umbrella: no dangling submodule commits reach the remote."""
    try:
        root, cfg = _load(Path("."))
    except (ConfigError, gittools.GitError) as exc:
        print(f"voohook: {exc}", file=sys.stderr)
        return EXIT_CONFIG_ERROR
    if cfg is None:
        return EXIT_OK
    return push_flow(cfg, repo=root, reporter=Reporter())
