"""Submodule pin enforcement (port of submodule-hook).

Read-only: verifies env.yml pins against the index and the remote,
blocks on divergence, never rewrites anything.
"""

import logging

from ..core.exitcodes import EXIT_OK

log = logging.getLogger("voohook")


def pre_commit() -> int:
    """The submodule stage of the pre-commit umbrella (task submodule/1).

    Not ported yet: the stage reports and skips, so the umbrella stays
    installable while the domains land one by one.
    """
    log.info("voohook: submodule not ported yet — stage skipped (submodule/1)")
    return EXIT_OK


def pre_push() -> int:
    """The pre-push stage: no dangling submodule commits reach the remote
    (task submodule/1). Not ported yet — reports and skips."""
    log.info("voohook: submodule --push not ported yet — stage skipped (submodule/1)")
    return EXIT_OK
