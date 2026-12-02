"""Branch-driven semver bumps (port of auto-version-hook onto voohook.core).

Writes: bumps the version in env.yml and its `version_files` mirrors,
`git add`s them. Surfaces as `voohook version` and as the first stage of
the `voohook pre-commit` umbrella.
"""

import logging
import sys
from pathlib import Path

from ..core import git as gittools
from ..core.exitcodes import EXIT_BLOCKED, EXIT_CONFIG_ERROR, EXIT_OK
from ..core.output import prefixed
from .config import AppConfig, ConfigError, load_config
from .hook import HookError, HookResult, run_hook
from .versions import VersionError
from .yamlfile import VersionFileError

log = logging.getLogger("voohook")

__all__ = [
    "AppConfig",
    "ConfigError",
    "HookError",
    "HookResult",
    "load_config",
    "pre_commit",
    "run_hook",
]


def pre_commit() -> int:
    """The version stage of the pre-commit umbrella: bump, mirror, stage.

    Exit codes follow the shared contract: 0 fine (warnings allowed),
    1 blocked, 2 config/usage problems.
    """
    try:
        root = gittools.repo_root(Path("."))
        cfg = load_config(None, repo_root=root)
    except (ConfigError, gittools.GitError) as exc:
        print(prefixed("voohook", str(exc)), file=sys.stderr)
        return EXIT_CONFIG_ERROR

    try:
        run_hook(cfg, repo=root)
    except (HookError, gittools.GitError, VersionError, VersionFileError) as exc:
        if cfg.hooks.on_error == "warn":
            log.warning("voohook: %s (on_error=warn, continuing)", exc)
            return EXIT_OK
        print(prefixed("voohook", str(exc)), file=sys.stderr)
        return EXIT_BLOCKED
    return EXIT_OK
