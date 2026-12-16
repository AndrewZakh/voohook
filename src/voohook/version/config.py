"""Configuration: dataclasses, YAML loading, validation (v2, branch_flow).

The config file is optional: defaults implement the conventions from
docs/branch-flow-design.md — v1.2.3 versions, and the branch_flow with
main/staging/patch/feature/tech classes.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field, fields
from pathlib import Path
from typing import List, Optional

import yaml

from ..core.config import (
    UNIFIED_CONFIG,
    ConfigError,
    find_config,
    load_section,
    require_bool,
    require_non_empty_str,
    require_regex,
    validate_on_error,
)
from .flow import (
    IGNORE,
    INCREMENT,
    KEEP,
    POLICIES,
    BranchClass,
    find_class,
)
from .versions import VersionError, VersionSpec
from .yamlpath import PathError, parse_path

log = logging.getLogger("voohook")

CONFIG_ENV_VAR = "AUTO_VERSION_HOOK_CONFIG"
# The legacy names keep winning; voohook.yml is the additive last candidate
# before the built-in defaults — existing repositories see no change.
CONFIG_CANDIDATES = (
    "version-hook.yml",
    "version-hook.yaml",
    ".version-hook.yml",
    ".version-hook.yaml",
    UNIFIED_CONFIG,
)
DESIGN_DOC = "docs/branch-flow-design.md"
_LEGACY_TOP_LEVEL = ("bump",)
_LEGACY_MESSAGE = (
    "v1 options are no longer supported ({options}); the config is v2 now: "
    "branch_flow replaces protected_branch/bump.rules/ignore_branches_regex, "
    f"see {DESIGN_DOC}"
)
_VERSION_KEYS = {"version", "git", "branch_flow", "hooks", "version_files", "domains"}


def _shadow_warning(chosen: Optional[Path], repo_root: Path) -> None:
    """A voohook.yml carrying our keys but beaten by a legacy name deserves a warning.

    Silent when the unified file holds none of our keys: a voohook.yml adopted
    for the pins next to a legacy version config is a legitimate split, not a
    shadow.
    """
    if chosen is None or chosen.name == UNIFIED_CONFIG:
        return
    unified = repo_root / UNIFIED_CONFIG
    if not unified.is_file():
        return
    try:
        raw = yaml.safe_load(unified.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError:
        return  # its own load attempt will complain properly
    if isinstance(raw, dict) and _VERSION_KEYS & set(raw):
        log.warning(
            "voohook: %s contains version configuration, but %s has priority "
            "for the version domain — edit the winning file or remove the "
            "shadowed keys",
            unified.name,
            chosen.name,
        )


DEFAULT_PARSE_REGEX = r"^v(?P<major>\d+)\.(?P<minor>\d+)\.(?P<patch>\d+)$"

# a match pattern with none of these is a bare word: substring semantics
# anywhere in the branch name (the #81 trap the anchor warning teaches)
_REGEX_META = re.compile(r"[\^$.*+?()\[\]{}|\\]")


def _default_flow() -> List[BranchClass]:
    """v1.0.0: the default graph is trunk-based (feature -> main, no staging).
    Classic GitFlow teams add a `staging` class and point `feature` at it —
    see docs/branch-flow-design.md."""
    return [
        BranchClass(name="main", regex=r"^(master|main)$", protected=True, policy=KEEP),
        BranchClass(name="patch", regex=r"^patch", target="main", policy=INCREMENT, bump="patch"),
        BranchClass(
            name="feature", regex=r"^feat(ure)?", target="main", policy=INCREMENT, bump="minor"
        ),
        BranchClass(
            name="tech", regex=r"^(devops|tech|docs).+", target="main", policy=IGNORE
        ),
    ]


@dataclass
class VersionConfig:
    file: str = "env.yml"
    # yq-style path: app.build.version, items[0].version, labels."app.version"
    key: str = "version"
    # Decomposes the version string into named groups (whole string must
    # match). Bumpable parts are the groups named in branch_flow bump fields.
    parse_regex: str = DEFAULT_PARSE_REGEX


@dataclass
class GitConfig:
    remote: str = "origin"
    fetch: bool = True


@dataclass
class HookSettings:
    auto_stage: bool = True
    on_error: str = "fail"
    skip_merges: bool = True  # do not act on merge commits (MERGE_HEAD present)


@dataclass
class VersionFileConfig:
    """A file that mirrors the master version (see :class:`VersionConfig`).

    Two mutually exclusive forms:

    * a text mirror — ``path`` + ``regex``: the regex is matched with
      re.MULTILINE; its named groups (which must be a subset of
      version.parse_regex groups) are replaced by the new version's group
      values. The first match is bumped unless replace_all.
    * a key mirror — ``file`` + ``key`` (+ an optional ``parse_regex``
      override): a yq-style key in a YAML file, read and written the same
      comment-preserving way the master itself is.
    """

    path: Optional[str] = None
    regex: Optional[str] = None
    replace_all: bool = False
    file: Optional[str] = None
    key: Optional[str] = None
    parse_regex: Optional[str] = None


@dataclass
class TriggerConfig:
    """One path rule of a domain's triggers (D2b).

    The FIRST rule whose paths match a staged file classifies it (order is
    priority — carve-outs come before the directory catch-all). ``bump`` is
    the effect: the kind a path-only selection takes — ``inherited`` (the
    branch class's kind), an explicit parse-group name of the domain's
    source of truth, or ``ignore`` (the rule carves files out entirely).
    """

    paths: List[str] = field(default_factory=list)
    bump: str = "inherited"


@dataclass
class DomainConfig:
    """One independently-versioned component (docs/version-domains.md).

    ``match`` selects the domain by branch-name slug (re.search — several
    domains may match and all then bump; none matches = the product only).
    It may be omitted on a domain that declares ``triggers`` — a
    **path-only** domain, name-blind: selection is the staged paths alone
    (the shape sibling-image directories want, where slugs collide by
    substring). ``bump`` overrides the matched branch_flow class's bump
    kind; the
    default ``inherited`` takes it as-is. ``triggers`` (D2b) add selection
    by staged paths — the passenger channel. ``version_files`` reuses the
    mirror forms; the FIRST entry is the domain's source of truth: the live
    base is read from it (at the resolved target ref, falling back to the
    working tree), it is the hand-edit channel and the no-downgrade floor,
    and every entry is written. ``product_neutral`` (D9) marks a domain
    whose changes never affect the product's contract (an emulator, a test
    bench): it behaves like any domain, and ``--json`` carries the flag.
    ``rollback`` declares that this domain's version may legitimately move
    BACKWARDS by hand — the shape of a domain wrapping a third-party
    version (``<upstream>-<revision>``: an upstream rollback). On such a
    domain a value staged by hand in the source of truth IS the truth: the
    hook never moves it, it only makes the mirrors equal to it. Without
    the flag the no-downgrade rule stands and a hand-set lower value is
    refused (the guard against a typo in the key).
    """

    name: str
    match: Optional[str] = None  # None = path-only (triggers required)
    bump: Optional[str] = None
    triggers: List[TriggerConfig] = field(default_factory=list)
    version_files: List[VersionFileConfig] = field(default_factory=list)
    product_neutral: bool = False
    rollback: bool = False


@dataclass
class AppConfig:
    version: VersionConfig = field(default_factory=VersionConfig)
    git: GitConfig = field(default_factory=GitConfig)
    branch_flow: List[BranchClass] = field(default_factory=_default_flow)
    version_files: List[VersionFileConfig] = field(default_factory=list)
    domains: List[DomainConfig] = field(default_factory=list)
    hooks: HookSettings = field(default_factory=HookSettings)
    source: Optional[Path] = None


def load_config(explicit: Optional[str], repo_root: Path) -> AppConfig:
    path = find_config(explicit, CONFIG_ENV_VAR, CONFIG_CANDIDATES, repo_root)
    _shadow_warning(path, repo_root)
    log.debug(
        "voohook: version domain config: %s",
        path if path is not None else "built-in defaults",
    )
    cfg = AppConfig()
    if path is None:
        _validate(cfg, None)
        return cfg

    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError as exc:
        raise ConfigError(f"invalid YAML in {path}: {exc}") from exc
    if not isinstance(raw, dict):
        raise ConfigError(f"config root must be a mapping: {path}")

    legacy = [option for option in _LEGACY_TOP_LEVEL if option in raw]
    if isinstance(raw.get("git"), dict) and "protected_branch" in raw["git"]:
        legacy.append("git.protected_branch")
    if legacy:
        raise ConfigError(f"{path}: " + _LEGACY_MESSAGE.format(options=", ".join(legacy)))

    version_raw = raw.get("version")
    if isinstance(version_raw, str):
        # The unified form: a plain string means the master version lives in
        # this very file (a mapping stays the section form — file/key/regex —
        # with the master wherever it points, env.yml by default).
        if not version_raw.strip():
            raise ConfigError(f"{path}: version must not be an empty string")
        try:
            cfg.version.file = path.resolve().relative_to(repo_root).as_posix()
        except ValueError:  # an explicit --config outside the repository
            cfg.version.file = path.name
        raw.pop("version")

    load_section(cfg.version, "version", raw, str(path))
    load_section(cfg.git, "git", raw, str(path))
    load_section(cfg.hooks, "hooks", raw, str(path))
    _load_flow(cfg, raw, path)
    _load_version_files(cfg, raw, path)
    _load_domains(cfg, raw, path)

    # submodules/submodule_hook belong to the submodule domain; in a unified
    # voohook.yml they sit next to ours and are none of our business
    unknown = set(raw) - {
        "version",
        "git",
        "branch_flow",
        "hooks",
        "version_files",
        "domains",
        "submodules",
        "submodule_hook",
    }
    if unknown:
        raise ConfigError(f"{path}: unknown section(s): {', '.join(sorted(unknown))}")

    _validate(cfg, path)
    cfg.source = path
    return cfg


def _load_flow(cfg: AppConfig, raw: dict, path: Path) -> None:
    flow_raw = raw.get("branch_flow")
    if flow_raw is None:
        return
    if not isinstance(flow_raw, list) or not flow_raw:
        raise ConfigError(f"{path}: branch_flow must be a non-empty list")
    classes: List[BranchClass] = []
    known = {f.name for f in fields(BranchClass)}
    for index, item in enumerate(flow_raw):
        if not isinstance(item, dict):
            raise ConfigError(f"{path}: branch_flow[{index}] must be a mapping")
        unknown = set(item) - known
        if unknown:
            raise ConfigError(
                f"{path}: branch_flow[{index}]: unknown option(s): {', '.join(sorted(unknown))}"
            )
        classes.append(BranchClass(**item))
    cfg.branch_flow = classes


def _parse_mirror_entries(
    entries_raw: object, path: Path, label: str
) -> List[VersionFileConfig]:
    """Shared parser for version_files lists (product-level and per-domain)."""
    if not isinstance(entries_raw, list) or not entries_raw:
        raise ConfigError(f"{path}: {label} must be a non-empty list")
    known = {f.name for f in fields(VersionFileConfig)}
    entries: List[VersionFileConfig] = []
    for index, item in enumerate(entries_raw):
        if not isinstance(item, dict):
            raise ConfigError(f"{path}: {label}[{index}] must be a mapping")
        unknown = set(item) - known
        if unknown:
            raise ConfigError(
                f"{path}: {label}[{index}]: unknown option(s): {', '.join(sorted(unknown))}"
            )
        entries.append(VersionFileConfig(**item))
    return entries


def _load_version_files(cfg: AppConfig, raw: dict, path: Path) -> None:
    entries_raw = raw.get("version_files")
    if entries_raw is None:
        return
    cfg.version_files = _parse_mirror_entries(entries_raw, path, "version_files")


def _load_domains(cfg: AppConfig, raw: dict, path: Path) -> None:
    domains_raw = raw.get("domains")
    if domains_raw is None:
        return
    if not isinstance(domains_raw, list) or not domains_raw:
        raise ConfigError(f"{path}: domains must be a non-empty list")
    known = {f.name for f in fields(DomainConfig)}
    domains: List[DomainConfig] = []
    for index, item in enumerate(domains_raw):
        if not isinstance(item, dict):
            raise ConfigError(f"{path}: domains[{index}] must be a mapping")
        unknown = set(item) - known
        if unknown:
            raise ConfigError(
                f"{path}: domains[{index}]: unknown option(s): {', '.join(sorted(unknown))}"
            )
        if item.get("bump") == "inherited":
            item = {**item, "bump": None}  # the explicit default == no override
        for flag in ("product_neutral", "rollback"):
            if flag in item and not isinstance(item[flag], bool):
                raise ConfigError(f"{path}: domains[{index}]: {flag} must be a boolean")
        triggers_raw = item.get("triggers")
        if triggers_raw is not None:
            item = {**item, "triggers": _parse_triggers(triggers_raw, path, f"domains[{index}]")}
        mirror_raw = item.get("version_files")
        if mirror_raw is not None:
            item = {
                **item,
                "version_files": _parse_mirror_entries(
                    mirror_raw, path, f"domains[{index}].version_files"
                ),
            }
        domains.append(DomainConfig(**item))
    cfg.domains = domains


def _parse_triggers(triggers_raw: object, path: Path, label: str) -> List[TriggerConfig]:
    if not isinstance(triggers_raw, list) or not triggers_raw:
        raise ConfigError(f"{path}: {label}.triggers must be a non-empty list")
    known = {f.name for f in fields(TriggerConfig)}
    triggers: List[TriggerConfig] = []
    for index, item in enumerate(triggers_raw):
        if not isinstance(item, dict):
            raise ConfigError(f"{path}: {label}.triggers[{index}] must be a mapping")
        unknown = set(item) - known
        if unknown:
            raise ConfigError(
                f"{path}: {label}.triggers[{index}]: unknown option(s): {', '.join(sorted(unknown))}"
            )
        triggers.append(TriggerConfig(**item))
    return triggers


def _validate(cfg: AppConfig, path: Optional[Path]) -> None:
    where = str(path) if path else "defaults"

    require_non_empty_str(cfg.version.file, "version.file", where)
    try:
        spec = VersionSpec(cfg.version.parse_regex)
    except VersionError as exc:
        raise ConfigError(f"{where}: version.parse_regex: {exc}") from exc
    try:
        parse_path(cfg.version.key)
    except PathError as exc:
        raise ConfigError(f"{where}: version.key: {exc}") from exc

    require_non_empty_str(cfg.git.remote, "git.remote", where)
    require_bool(cfg.git.fetch, "git.fetch", where)

    require_bool(cfg.hooks.auto_stage, "hooks.auto_stage", where)
    validate_on_error(cfg.hooks.on_error, "hooks.on_error", where)
    require_bool(cfg.hooks.skip_merges, "hooks.skip_merges", where)

    _validate_flow(cfg.branch_flow, spec, where)
    _validate_version_files(cfg.version_files, spec, where)
    _validate_domains(cfg, spec, where)


def _validate_flow(flow: List[BranchClass], spec: VersionSpec, where: str) -> None:
    if not flow:
        raise ConfigError(f"{where}: branch_flow must not be empty")

    names = [cls.name for cls in flow]
    for name in names:
        if not isinstance(name, str) or not name:
            raise ConfigError(f"{where}: branch_flow class names must be non-empty strings")
    duplicates = sorted({name for name in names if names.count(name) > 1})
    if duplicates:
        raise ConfigError(f"{where}: duplicate branch_flow class names: {', '.join(duplicates)}")

    group_names = set(spec.group_names)
    for cls in flow:
        require_regex(cls.regex, f"branch_flow[{cls.name}].regex", where)
        if cls.policy not in POLICIES:
            raise ConfigError(
                f"{where}: branch_flow[{cls.name}].policy must be one of {list(POLICIES)}, got {cls.policy!r}"
            )
        require_bool(cls.protected, f"branch_flow[{cls.name}].protected", where)
        require_bool(cls.reset_lower_parts, f"branch_flow[{cls.name}].reset_lower_parts", where)
        require_bool(cls.newest, f"branch_flow[{cls.name}].newest", where)
        if cls.target is not None and cls.target not in names:
            raise ConfigError(
                f"{where}: branch_flow[{cls.name}].target {cls.target!r} is not a class name"
            )
        if cls.protected:
            if cls.policy != KEEP:
                raise ConfigError(
                    f"{where}: branch_flow[{cls.name}]: protected classes must use policy 'keep'"
                )
            if cls.bump is not None:
                raise ConfigError(
                    f"{where}: branch_flow[{cls.name}]: protected classes must not have bump"
                )
        else:
            if cls.target is None:
                raise ConfigError(
                    f"{where}: branch_flow[{cls.name}]: non-protected classes need a target"
                )
            if cls.policy not in (INCREMENT, IGNORE):
                raise ConfigError(
                    f"{where}: branch_flow[{cls.name}]: non-protected classes must use "
                    f"'increment' or 'ignore'"
                )
        if cls.policy == INCREMENT:
            if not isinstance(cls.bump, str) or not cls.bump:
                raise ConfigError(
                    f"{where}: branch_flow[{cls.name}]: policy 'increment' needs a bump group"
                )
            if cls.bump not in group_names:
                raise ConfigError(
                    f"{where}: branch_flow[{cls.name}].bump {cls.bump!r}: "
                    f"version.parse_regex has no group named {cls.bump!r}"
                )

    for cls in flow:
        walked = [cls.name]
        current = cls
        while current.target:
            nxt = find_class(current.target, flow)
            if nxt is None:
                break  # already reported above
            if nxt.name in walked:
                raise ConfigError(
                    f"{where}: branch_flow has a cycle: {' -> '.join(walked + [nxt.name])}"
                )
            walked.append(nxt.name)
            current = nxt

    for i, earlier in enumerate(flow):
        for later in flow[i + 1:]:
            if earlier.matches(later.name):
                log.warning(
                    "config: class %r regex may capture branches meant for later class %r "
                    "(matching is order-dependent)",
                    earlier.name,
                    later.name,
                )

    for cls in flow:
        if not _is_branchlike(cls.name):
            log.warning(
                "config: class name %r does not look like a valid git branch name; "
                "exact remote-branch resolution (origin/%s) will never match it",
                cls.name,
                cls.name,
            )


_BRANCH_NAME_GUARD = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/-]*$")


def _is_branchlike(name: str) -> bool:
    """Close enough to git branch-name rules for the exact-resolution hint."""
    return bool(
        _BRANCH_NAME_GUARD.match(name)
        and ".." not in name
        and not name.endswith(("/", ".", ".lock"))
    )


def _validate_version_files(
    entries: List[VersionFileConfig], spec: VersionSpec, where: str
) -> None:
    """Mirror regex groups must match the master groups by name."""
    parse_groups = set(spec.group_names)
    for index, entry in enumerate(entries):
        label = f"version_files[{index}]"
        if entry.file is not None or entry.key is not None:
            _validate_key_mirror(entry, label, parse_groups, where)
            continue
        require_non_empty_str(entry.path, f"{label}.path", where)
        require_regex(entry.regex, f"{label}.regex", where)
        require_bool(entry.replace_all, f"{label}.replace_all", where)
        if entry.parse_regex is not None:
            raise ConfigError(
                f"{where}: {label}.parse_regex: only key mirrors (file+key) "
                "take a parse_regex"
            )
        extra = set(re.compile(entry.regex).groupindex) - parse_groups
        if extra:
            raise ConfigError(
                f"{where}: {label}.regex: group(s) {', '.join(sorted(extra))} "
                f"are not named groups of version.parse_regex; mirror groups must match "
                f"the master groups by name"
            )


def _validate_key_mirror(
    entry: VersionFileConfig, label: str, parse_groups: set, where: str
) -> None:
    """The key-mirror form: file + key (+ parse_regex), nothing else."""
    for option in ("path", "regex"):
        if getattr(entry, option) is not None:
            raise ConfigError(
                f"{where}: {label}.{option}: a key mirror (file+key) cannot take "
                f"{option} — the two mirror forms are mutually exclusive"
            )
    if entry.replace_all:
        raise ConfigError(
            f"{where}: {label}.replace_all: a YAML key is unique — "
            "replace_all is a text-mirror option"
        )
    require_non_empty_str(entry.file, f"{label}.file", where)
    require_non_empty_str(entry.key, f"{label}.key", where)
    try:
        parse_path(entry.key)
    except PathError as exc:
        raise ConfigError(f"{where}: {label}.key: {exc}") from exc
    if entry.parse_regex is None:
        return
    require_non_empty_str(entry.parse_regex, f"{label}.parse_regex", where)
    try:
        mirror_spec = VersionSpec(entry.parse_regex)
    except VersionError as exc:
        raise ConfigError(f"{where}: {label}.parse_regex: {exc}") from exc
    extra = set(mirror_spec.group_names) - parse_groups
    if extra:
        raise ConfigError(
            f"{where}: {label}.parse_regex: group(s) {', '.join(sorted(extra))} "
            f"are not named groups of version.parse_regex; mirror groups must match "
            f"the master groups by name"
        )


def _validate_domains(cfg: AppConfig, spec: VersionSpec, where: str) -> None:
    """A domain must be able to bump and to render every mirror it declares."""
    names = [domain.name for domain in cfg.domains]
    for domain in cfg.domains:
        require_non_empty_str(domain.name, "domains[].name", where)
    duplicates = sorted({name for name in names if names.count(name) > 1})
    if duplicates:
        raise ConfigError(f"{where}: duplicate domain names: {', '.join(duplicates)}")

    for domain in cfg.domains:
        label = f"domains[{domain.name}]"
        if domain.match is not None:
            require_regex(domain.match, f"{label}.match", where)
            if not _REGEX_META.search(domain.match):
                log.warning(
                    "voohook: %s: %s.match %r matches by substring anywhere "
                    "in the branch name — generated names (task slugs) hit "
                    "it by accident (issue #81); anchor it (e.g. "
                    "'(^|/)name([_-]|$)') or go path-only (omit match)",
                    where,
                    label,
                    domain.match,
                )
        elif not domain.triggers:
            raise ConfigError(
                f"{where}: {label}: declares neither match nor triggers — "
                "it can never be selected (path-only domains omit match, "
                "but must declare triggers)"
            )
        if not domain.version_files:
            raise ConfigError(
                f"{where}: {label}.version_files: a domain must declare its "
                "source of truth (the first entry)"
            )

        # the domain's format is the FIRST entry's spec (first-mirror-is-source)
        first = domain.version_files[0]
        if first.key is not None:
            if first.file == cfg.version.file and first.key == cfg.version.key:
                raise ConfigError(
                    f"{where}: {label}.version_files[0]: a domain's source of truth "
                    f"must not be the product master ({cfg.version.file}:{cfg.version.key})"
                )
            pattern = first.parse_regex or spec.pattern
        else:
            pattern = first.regex
        try:
            domain_spec = VersionSpec(pattern)
        except VersionError as exc:
            raise ConfigError(f"{where}: {label}.version_files[0]: {exc}") from exc
        domain_groups = set(domain_spec.group_names)

        for index, entry in enumerate(domain.version_files):
            entry_pattern = (
                entry.parse_regex or spec.pattern if entry.key is not None else entry.regex
            )
            extra = set(VersionSpec(entry_pattern).group_names) - domain_groups
            if extra:
                raise ConfigError(
                    f"{where}: {label}.version_files[{index}]: group(s) "
                    f"{', '.join(sorted(extra))} are not named groups of the domain's "
                    f"source of truth; mirror groups must be renderable from it"
                )

        if domain.bump is not None and domain.bump not in domain_groups:
            raise ConfigError(
                f"{where}: {label}.bump {domain.bump!r}: the domain's source of "
                f"truth has no group named {domain.bump!r}"
            )
        # the inherited case: every increment class's bump must be bumpable here
        for cls in cfg.branch_flow:
            if cls.policy != INCREMENT:
                continue
            kind = domain.bump or cls.bump
            if kind not in domain_groups:
                raise ConfigError(
                    f"{where}: {label}: class {cls.name!r} bumps {kind!r} but the "
                    "domain's source of truth has no such group; set the domain's "
                    "bump override"
                )
        _validate_triggers(domain, label, domain_groups, where)


def _validate_triggers(
    domain: DomainConfig, label: str, domain_groups: set, where: str
) -> None:
    """D2b: ordered path rules — compilable, bumpable, never all-ignore, and
    an earlier rule must not swallow a later one unseen."""
    if not domain.triggers:
        return
    if not any(trigger.bump != "ignore" for trigger in domain.triggers):
        raise ConfigError(
            f"{where}: {label}.triggers: every rule ignores — a domain must be "
            "able to fire"
        )
    for index, trigger in enumerate(domain.triggers):
        if not trigger.paths:
            raise ConfigError(
                f"{where}: {label}.triggers[{index}].paths: at least one path "
                "regex is required"
            )
        for position, pattern in enumerate(trigger.paths):
            require_non_empty_str(pattern, f"{label}.triggers[{index}].paths[{position}]", where)
            require_regex(pattern, f"{label}.triggers[{index}].paths[{position}]", where)
        if trigger.bump not in ("inherited", "ignore") and trigger.bump not in domain_groups:
            raise ConfigError(
                f"{where}: {label}.triggers[{index}].bump {trigger.bump!r}: the "
                "domain's source of truth has no group named "
                f"{trigger.bump!r}"
            )
    # the shadow warning — the branch_flow precedent applied to paths: an
    # earlier rule covering the later rule's literal territory may swallow
    # the paths that rule was written for (matching is order-dependent).
    # The later pattern is reduced to its leading literal chunk — a pattern
    # string is not a subject (its own ^ anchor would never match).
    for earlier in range(len(domain.triggers)):
        for later in range(earlier + 1, len(domain.triggers)):
            if any(
                re.search(before, _literal_prefix(after))
                for before in domain.triggers[earlier].paths
                for after in domain.triggers[later].paths
            ):
                log.warning(
                    "config: %s.triggers[%d] may swallow paths meant for the "
                    "later rule %d — carve-outs come first (matching is "
                    "order-dependent)",
                    label,
                    earlier,
                    later,
                )


def _literal_prefix(pattern: str) -> str:
    """The leading literal chunk of a regex, anchors stripped."""
    body = pattern.lstrip("^")
    for position, char in enumerate(body):
        if char in r"\.*+?()[]{}|$":
            return body[:position]
    return body
