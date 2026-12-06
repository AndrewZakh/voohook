"""A Windows-honest rmtree: git marks loose object files read-only, which
plain shutil.rmtree cannot delete (WinError 5, Access denied). POSIX is
unaffected (infra/7 triage)."""

from __future__ import annotations

import os
import shutil
import stat
import sys
from pathlib import Path


def robust_rmtree(path: Path) -> None:
    def _force(func, target: str, _exc) -> None:
        os.chmod(target, stat.S_IWRITE)
        func(target)

    if sys.version_info >= (3, 12):
        shutil.rmtree(path, onexc=_force)
    else:  # pragma: no cover - the 3.11 floor only
        shutil.rmtree(path, onerror=_force)
