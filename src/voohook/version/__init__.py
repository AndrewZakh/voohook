"""Branch-driven semver bumps (port of auto-version-hook).

Writes: bumps the version in env.yml and mirrors, git add's them.
"""

import logging

from ..core.exitcodes import EXIT_OK

log = logging.getLogger("voohook")


def pre_commit() -> int:
    """The version stage of the pre-commit umbrella (task version/1).

    Not ported yet: the stage reports and skips, so the umbrella stays
    installable while the domains land one by one.
    """
    log.info("voohook: version not ported yet — stage skipped (version/1)")
    return EXIT_OK
