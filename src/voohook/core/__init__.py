"""Shared plumbing for both subcommands: git wrappers, config discovery
and validation helpers, exit codes, logging conventions.

Nothing hook-specific lives here: no branch_flow, no submodule verdicts —
policy belongs to voohook.version and voohook.submodule.
"""

from .config import ConfigError, find_config, load_section
from .exitcodes import EXIT_BLOCKED, EXIT_CONFIG_ERROR, EXIT_OK
from .git import GitError

__all__ = [
    "ConfigError",
    "GitError",
    "find_config",
    "load_section",
    "EXIT_OK",
    "EXIT_BLOCKED",
    "EXIT_CONFIG_ERROR",
]
