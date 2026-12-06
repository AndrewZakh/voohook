"""The domain engine: which components a branch speaks for, and their bumps.

The contract is docs/version-domains.md (decided 2026-12-06): the product
keeps its release-train rhythm; a domain is selected by the branch-name
slug; the first version_files entry is the domain's source of truth; bumps
inherit the matched class's kind unless overridden; the integration branch
catches domains up per domain.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional

from ..core import git as gittools
from .config import DomainConfig, VersionFileConfig
from .versions import RegexVersion, VersionSpec
from .yamlfile import read_key


@dataclass
class DomainResult:
    """What one domain did (or, in dry-run/check mode, would do)."""

    name: str
    bump: Optional[str] = None
    base: Optional[RegexVersion] = None
    local: Optional[RegexVersion] = None
    version: Optional[RegexVersion] = None  # None = nothing to write
    files: List[str] = field(default_factory=list)


def select_domains(branch: str, domains: List[DomainConfig]) -> List[DomainConfig]:
    """All domains whose slug matches the branch name (several = all bump)."""
    return [domain for domain in domains if re.search(domain.match, branch)]


def entry_spec(entry: VersionFileConfig, master_regex: str) -> VersionSpec:
    """The spec a mirror entry's value lives under."""
    if entry.key is not None:
        return VersionSpec(entry.parse_regex or master_regex)
    return VersionSpec(entry.regex)


def domain_spec(domain: DomainConfig, master_regex: str) -> VersionSpec:
    """The spec of the domain's source of truth (the FIRST entry)."""
    return entry_spec(domain.version_files[0], master_regex)


def _entry_path(entry: VersionFileConfig) -> str:
    return entry.file if entry.key is not None else entry.path


def entry_value_from_text(
    text: str, entry: VersionFileConfig, master_regex: str
) -> Optional[RegexVersion]:
    """The entry's current value parsed out of file text, or None.

    Key mirrors read the yq-style path; text mirrors take the first
    re.MULTILINE match. A value that exists but does not parse raises
    VersionError/VersionFileError — rot must be loud, never silently reset.
    """
    if entry.key is not None:
        value = read_key(text, entry.key)
        if value is None:
            return None
        return entry_spec(entry, master_regex).parse(value)
    match = re.compile(entry.regex, re.MULTILINE).search(text)
    if match is None:
        return None
    return entry_spec(entry, master_regex).parse(match.group(0))


def entry_value_at_ref(
    root: Path, ref: str, entry: VersionFileConfig, master_regex: str
) -> Optional[RegexVersion]:
    """The entry's value in a git ref, or None when the file/value is absent."""
    text = gittools.read_file_from_ref(root, ref, _entry_path(entry))
    if text is None:
        return None
    return entry_value_from_text(text, entry, master_regex)


def entry_value_in_worktree(
    root: Path, entry: VersionFileConfig, master_regex: str
) -> Optional[RegexVersion]:
    """The entry's current working-tree value, or None when absent."""
    path = root / _entry_path(entry)
    if not path.exists():
        return None
    return entry_value_from_text(path.read_text(encoding="utf-8"), entry, master_regex)
