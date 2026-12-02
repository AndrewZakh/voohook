"""Shared configuration plumbing.

Both subcommands keep their own schema and validation; what they share is
the mechanics: the ConfigError type, config-file discovery
(--config flag → environment variable → well-known names in the repo root),
dataclass section loading, and the small field validators.
Everything here is schema-agnostic.
"""

from __future__ import annotations

import os
import re
from dataclasses import fields
from pathlib import Path
from typing import Optional, Sequence


class ConfigError(ValueError):
    """Raised on an invalid or missing configuration file."""


VALID_ON_ERROR = ("fail", "warn")

# The unified config name: one file that may carry both domains' sections
# (the version domain reads it as its last candidate before the built-in
# defaults, the submodule domain as its fallback after env.yml).
UNIFIED_CONFIG = "voohook.yml"


def find_config(
    explicit: Optional[str],
    env_var: str,
    candidates: Sequence[str],
    repo_root: Path,
) -> Optional[Path]:
    """Locate a config file: the --config flag, then $env_var, then the
    well-known names in the repository root (first match wins).

    None means "no file found" — what that implies (run with defaults?
    nothing to do?) is deliberately the caller's decision: the version hook
    falls back to built-in defaults, the submodule hook quietly exits.
    """
    explicit_or_env = explicit or os.environ.get(env_var)
    if explicit_or_env:
        path = Path(explicit_or_env)
        if not path.is_file():
            raise ConfigError(f"config file not found: {path}")
        return path
    for name in candidates:
        path = repo_root / name
        if path.is_file():
            return path
    return None


def load_section(target: object, name: str, raw: dict, where: str) -> None:
    """Fill the dataclass instance ``target`` from the mapping ``raw[name]``.

    Unknown keys are rejected (config rot must be loud); a non-mapping
    section is an error. Type validation of individual fields stays with the
    caller — the schemas differ per subcommand.
    """
    section = raw.get(name)
    if section is None:
        return
    if not isinstance(section, dict):
        raise ConfigError(f"{where}: {name} must be a mapping")
    known = {f.name for f in fields(target)}
    for key, value in section.items():
        if key not in known:
            raise ConfigError(f"{where}: unknown option '{name}.{key}'")
        setattr(target, key, value)


def require_non_empty_str(value: object, option: str, where: str) -> None:
    if not isinstance(value, str) or not value:
        raise ConfigError(f"{where}: {option} must be a non-empty string")


def require_bool(value: object, option: str, where: str) -> None:
    if not isinstance(value, bool):
        raise ConfigError(f"{where}: {option} must be a boolean")


def require_regex(value: object, option: str, where: str) -> None:
    require_non_empty_str(value, option, where)
    try:
        re.compile(value)  # type: ignore[arg-type]
    except re.error as exc:
        raise ConfigError(f"{where}: {option}: {exc}") from exc


def validate_on_error(value: object, option: str, where: str) -> None:
    if value not in VALID_ON_ERROR:
        raise ConfigError(f"{where}: {option} must be one of {list(VALID_ON_ERROR)}")
