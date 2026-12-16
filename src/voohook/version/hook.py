"""The hook itself: resolve the branch class, take the base version from the
target branch, apply the class policy, write and stage the version.

Semantics (docs/branch-flow-design.md):
  * merge commits are skipped (hooks.skip_merges);
  * detached HEAD: nothing to do;
  * keep (protected): never bump; if the local version is below the target's,
    catch it up (this is how a hotfix propagated to main reaches staging);
  * increment: bump the class group on top of the target's version; written
    only when higher than the local one (idempotent, no downgrades);
  * ignore: force the target's version.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional, Tuple

from ..core import git as gittools
from .config import AppConfig, DomainConfig, VersionFileConfig, _literal_prefix
from .domains import (
    DomainResult,
    audit_triggers,
    entry_value_at_ref,
    entry_value_from_text,
    entry_value_in_worktree,
    select_by_paths,
    select_domains,
)
from .flow import IGNORE, INCREMENT, KEEP, BranchClass, chain_from, match_class, resolve_target
from .versions import RegexVersion, VersionError, VersionSpec
from .yamlfile import VersionFileError, find_key_line, read_key, write_key

log = logging.getLogger("voohook")


class HookError(RuntimeError):
    """Fatal hook problem: the version cannot be computed or written."""


class BootstrapSkip(RuntimeError):
    """The repository has no origin (or no branches on it) yet — a bootstrap
    commit that must not block: the hook starts versioning after the first push."""


@dataclass
class HookResult:
    branch: Optional[str] = None
    branch_class: Optional[str] = None
    target_branch: Optional[str] = None
    base: Optional[RegexVersion] = None
    version: Optional[RegexVersion] = None
    policy: Optional[str] = None
    mirrors: List[str] = field(default_factory=list)
    reference: Optional[RegexVersion] = None  # the version mirrors are synced to
    domains: List[DomainResult] = field(default_factory=list)
    changed: bool = False
    dry_run: bool = False
    skipped: bool = False
    would_change: bool = False  # in dry-run/check mode: the file would be rewritten


def run_hook(
    cfg: AppConfig,
    repo: Path,
    branch: Optional[str] = None,
    dry_run: bool = False,
) -> HookResult:
    root = gittools.repo_root(repo)

    if cfg.hooks.skip_merges and gittools.is_merge_in_progress(root):
        log.debug("merge in progress and hooks.skip_merges=true: doing nothing")
        return HookResult(dry_run=dry_run, skipped=True)

    if branch is None:
        branch = gittools.current_branch(root)
    if branch is None:
        log.info("voohook: detached HEAD, nothing to do")
        return HookResult(dry_run=dry_run, skipped=True)

    try:
        spec = VersionSpec(cfg.version.parse_regex)
    except VersionError as exc:
        raise HookError(str(exc)) from exc

    cls = match_class(branch, cfg.branch_flow)
    if cls is None:
        names = ", ".join(c.name for c in cfg.branch_flow)
        raise HookError(f"branch name {branch!r} is invalid: it matches no branch_flow class ({names})")
    log.debug("branch %r -> class %r (policy %s)", branch, cls.name, cls.policy)

    vfile = root / cfg.version.file
    local_version: Optional[RegexVersion] = None
    if vfile.exists():
        try:
            local_version = _version_from_text(vfile.read_text(encoding="utf-8"), spec, cfg)
        except (VersionError, VersionFileError):
            local_version = None  # broken local value: policies overwrite it below

    # Bootstrap: without a configured origin there is nothing to resolve against —
    # skip cleanly instead of failing the first local commits of a fresh repository.
    if cls.target is not None and not gittools.has_remote(root, cfg.git.remote):
        log.info(
            "voohook: %s: no %r remote configured yet — bootstrap commit, "
            "nothing to version (the hook starts versioning once an origin exists)",
            branch,
            cfg.git.remote,
        )
        return HookResult(
            branch,
            cls.name,
            None,
            None,
            local_version,
            policy=cls.policy,
            changed=False,
            dry_run=dry_run,
            skipped=True,
        )

    target_branch: Optional[str] = None
    base: Optional[RegexVersion] = None
    if cls.target is not None:
        try:
            target_branch, base = _resolve_base(root, cfg, spec, cls)
        except BootstrapSkip:
            log.info(
                "voohook: %s: %r has no branches yet — bootstrap commit, "
                "nothing to version (versioning starts after the first push)",
                branch,
                cfg.git.remote,
            )
            return HookResult(
                branch,
                cls.name,
                None,
                None,
                local_version,
                policy=cls.policy,
                changed=False,
                dry_run=dry_run,
                skipped=True,
            )

    vfile = root / cfg.version.file

    new_version = _apply_policy(cls, branch, base, local_version)

    # Overversion guard (warn side): on a protected branch the hook never
    # writes, so any version change comes from a human hand — surface it
    # (typos included) instead of accepting it silently.
    if cls.protected and new_version is None:
        parent_text = gittools.read_file_from_ref(root, "HEAD", cfg.version.file)
        if parent_text:
            try:
                parent_version = _version_from_text(parent_text, spec, cfg)
            except (VersionError, VersionFileError):
                parent_version = None
            if (
                parent_version is not None
                and local_version is not None
                and parent_version != local_version
            ):
                log.warning(
                    "voohook: %s: version changed by hand on the protected "
                    "branch: %s -> %s (a human decision — the release workflow will "
                    "follow with a tag)",
                    branch,
                    parent_version,
                    local_version,
                )

    # Mirrors follow the master version: the freshly computed one when a bump
    # fires, otherwise the master's current value (self-healing for drift).
    reference = new_version if new_version is not None else local_version
    mirrored: List[str] = []
    if reference is not None and cfg.version_files:
        mirrored = _sync_entries(root, cfg, cfg.version_files, reference, dry_run)

    # The domains ride the same commit. The slug selects domains on work
    # branches (increment classes) — and D2b adds the passenger channel:
    # staged paths select too, each path-only selection taking the kind of
    # its earliest fired trigger. The convergence classes (keep/ignore)
    # touch every declared domain — the integration branch catches up the
    # whole manifest, and its name carries no service slugs (D2/D5).
    domain_results: List[DomainResult] = []
    domain_files: List[str] = []
    if cfg.domains:
        slug_matched = {
            domain.name for domain in select_domains(branch, cfg.domains)
        }
        path_matched: dict = {}
        has_triggers = any(domain.triggers for domain in cfg.domains)
        staged: List[str] = []
        if has_triggers:
            # hook-written artifacts never classify — but only up to the
            # lines the hook owns (core/12): a mirror file whose staged
            # change is solely version lines is the bump's OUTPUT; any
            # other staged line in it is human work and classifies
            hook_specs = _hook_written_specs(cfg)
            staged = [
                path
                for path in gittools.staged_files(root)
                if not (
                    path in hook_specs
                    and _hook_only_change(root, path, hook_specs[path])
                )
            ]
            # the audit's ground truth: tracked files plus what is being
            # committed — a brand-new service directory is not "moved"
            audit_triggers(root, cfg.domains, [*gittools.tracked_files(root), *staged])
        if has_triggers and cls.policy in (INCREMENT, IGNORE):
            for domain in cfg.domains:
                fired = select_by_paths(domain, staged)
                if fired is not None:
                    path_matched[domain.name] = fired
        hand_set: set = set()
        if cls.policy in (INCREMENT, IGNORE):
            # a rollback domain whose source of truth carries a value staged
            # by HAND is selected by that alone (core/16, issue #108): the
            # key line is hook-written to the classifier, so a hand edit of
            # it used to leave the mirrors stale with the gate green
            hand_set = {
                domain.name
                for domain in cfg.domains
                if domain.rollback and _hand_set_source(root, cfg, domain)
            }
        if cls.policy == INCREMENT:
            selected = [
                domain
                for domain in cfg.domains
                if domain.name in slug_matched
                or domain.name in path_matched
                or domain.name in hand_set
            ]
        elif cls.policy == IGNORE:
            # the class says the PRODUCT stays untouched — but "what a
            # path-bump means is written in the config" (D2b): an explicit
            # trigger effect still writes; inherited has no class kind to
            # take on an ignore branch
            selected = [
                domain
                for domain in cfg.domains
                if path_matched.get(domain.name, (None, "inherited"))[1] != "inherited"
                or domain.name in hand_set
            ]
        else:
            selected = cfg.domains
        for domain in selected:
            domain_result = _run_domain(
                root,
                cfg,
                cls,
                target_branch,
                domain,
                branch,
                dry_run,
                slug=domain.name in slug_matched,
                path_effect=path_matched.get(domain.name),
                hand_set=domain.name in hand_set,
            )
            domain_results.append(domain_result)
            for rel_path in domain_result.files:
                if rel_path not in domain_files:
                    domain_files.append(rel_path)

    if new_version is None and not mirrored and not domain_files:
        return HookResult(
            branch,
            cls.name,
            target_branch,
            base,
            local_version,
            policy=cls.policy,
            mirrors=mirrored,
            reference=reference,
            domains=domain_results,
            changed=False,
            dry_run=dry_run,
        )

    old_label = str(local_version) if local_version is not None else "<none>"
    where = f"[{cls.name} -> {cfg.git.remote}/{target_branch}]" if target_branch else f"[{cls.name}]"
    if new_version is not None:
        log.info(
            "%svoohook: %s %s: %s -> %s in %s",
            "[dry-run] " if dry_run else "",
            branch,
            where,
            old_label,
            new_version,
            cfg.version.file,
        )
    if mirrored:
        log.info(
            "%svoohook: mirrored %s into %s",
            "[dry-run] " if dry_run else "",
            reference,
            ", ".join(mirrored),
        )
    if dry_run:
        return HookResult(
            branch,
            cls.name,
            target_branch,
            base,
            new_version,
            policy=cls.policy,
            mirrors=mirrored,
            reference=reference,
            domains=domain_results,
            changed=False,
            dry_run=True,
            would_change=True,
        )

    if new_version is not None:
        text = vfile.read_text(encoding="utf-8") if vfile.exists() else ""
        had_unstaged = vfile.exists() and gittools.has_unstaged_changes(root, cfg.version.file)
        try:
            new_text = write_key(text, cfg.version.key, str(new_version))
        except VersionFileError as exc:
            raise HookError(f"cannot update {cfg.version.key!r} in {cfg.version.file}: {exc}") from exc
        vfile.parent.mkdir(parents=True, exist_ok=True)
        vfile.write_text(new_text, encoding="utf-8")
        if cfg.hooks.auto_stage:
            gittools.stage(root, cfg.version.file)
            if had_unstaged:
                log.warning(
                    "voohook: %s had unstaged edits before the bump — they ride "
                    "this commit (auto_stage stages the whole file)",
                    cfg.version.file,
                )
            log.debug("staged %s", cfg.version.file)
    if cfg.hooks.auto_stage:
        for rel_path in [*mirrored, *domain_files]:
            gittools.stage(root, rel_path)
            log.debug("staged %s", rel_path)
    return HookResult(
        branch,
        cls.name,
        target_branch,
        base,
        new_version,
        policy=cls.policy,
        mirrors=mirrored,
        reference=reference,
        domains=domain_results,
        changed=True,
    )


def _hook_written_specs(cfg: AppConfig) -> dict:
    """What the hook owns, per file: rel path -> [(kind, locator)].

    A locator is ("key", dotted-path) for the master and key-mirrors, or
    ("regex", compiled) for text mirrors. The LINES a locator's match
    covers are the hook's writing territory in that file — everything
    else in it may be human work (D2b, core/12)."""
    specs: dict = {}

    def add(rel: Optional[str], spec) -> None:
        if rel:
            specs.setdefault(Path(rel).as_posix(), []).append(spec)

    add(cfg.version.file, ("key", cfg.version.key))
    entries = [
        *cfg.version_files,
        *(e for d in cfg.domains for e in d.version_files),
    ]
    for entry in entries:
        if entry.file is not None:
            add(entry.file, ("key", entry.key))
        elif entry.path is not None:
            add(
                entry.path,
                (
                    "regex",
                    re.compile(entry.regex, re.MULTILINE),
                    # the literal a mirror line starts with (ARG X=, version = ")
                    # — a line is the hook's when its TAIL is a version under
                    # this literal, whatever the tag format: a format change
                    # (3.1.7 -> 3.1.7-1) is still the version line (core/15)
                    _literal_prefix(entry.regex),
                ),
            )
    return specs


def _hand_set_source(root: Path, cfg: AppConfig, domain: DomainConfig) -> bool:
    """True when the domain's source of truth (the FIRST version_files
    entry) carries a value in the index that differs from HEAD's — a value
    staged by hand (core/16). Compared as VALUES: re-quoting a line is not
    a hand-set version. Unreadable on either side, absent in the index, or
    a missing HEAD (a first adoption — its own path) → False."""
    first = domain.version_files[0]
    rel = first.file if first.file is not None else first.path
    if rel is None:
        return False
    staged_text = gittools.staged_text(root, rel)
    if staged_text is None:
        return False  # deleted or untracked: nothing a hand staged
    head_text = gittools.read_file_from_ref(root, "HEAD", rel)
    if head_text is None:
        return False  # the file is new in this commit: core/15 declares it
    try:
        staged_value = entry_value_from_text(staged_text, first, cfg.version.parse_regex)
        head_value = entry_value_from_text(head_text, first, cfg.version.parse_regex)
    except (VersionError, VersionFileError):
        return False  # _run_domain reports an unreadable value, loudly
    if staged_value is None or head_value is None:
        return False
    try:
        return staged_value.compare(head_value) != 0
    except VersionError:
        return False  # parsed under different specs: not a hand-set version


def _hook_only_change(root: Path, rel: str, specs: list) -> bool:
    """True when the staged change to ``rel`` consists solely of lines the
    hook owns: the texts at HEAD and in the index, with every spec's match
    lines cut out, are equal. Anything unresolvable (deleted file, an
    unlocatable key, a failed read) counts as human work — the classifier
    stays loud rather than silent."""
    staged_text = gittools.staged_text(root, rel)
    if staged_text is None:
        return False  # deleted in the index: restructuring, not a bump
    head_text = gittools.read_file_from_ref(root, "HEAD", rel) or ""
    return _without_hook_lines(staged_text, specs) == _without_hook_lines(
        head_text, specs
    )


# the tail of a mirror line under its literal: digits and dots, with an
# optional -revision suffix (3.1.7, 3.1.7-1, v1.2.3)
_VERSION_TAIL = re.compile(r"v?\d+(?:\.\d+)*(?:-\d+)?")


def _without_hook_lines(text: str, specs: list) -> str:
    """The text minus every line a spec's match covers (a multi-line match
    — a Cargo.lock stanza — covers all of its lines). A text mirror also
    owns a line that does not match its regex only because the tag FORMAT
    differs: the same literal prefix, a version-shaped tail."""
    cut: set = set()
    lines = text.splitlines(keepends=True)
    for spec in specs:
        kind, locator, *rest = spec
        if kind != "regex":
            line = find_key_line(text, locator)
            if line is not None:
                cut.add(line)
            continue
        for m in locator.finditer(text):
            if m.end() <= m.start():
                continue
            first = text.count("\n", 0, m.start())
            last = text.count("\n", 0, m.end() - 1)
            cut.update(range(first, last + 1))
        prefix = rest[0] if rest else ""
        if not prefix:
            continue  # no literal to recognise a reformatted line by
        offset = len(prefix)
        for index, raw in enumerate(lines):
            body = raw.rstrip("\r\n")
            if body.startswith(prefix) and _VERSION_TAIL.fullmatch(body[offset:]):
                cut.add(index)
    return "".join(line for index, line in enumerate(lines) if index not in cut)


def _run_domain(
    root: Path,
    cfg: AppConfig,
    cls: BranchClass,
    target_branch: Optional[str],
    domain: DomainConfig,
    branch: str,
    dry_run: bool,
    slug: bool = True,
    path_effect: Optional[Tuple[int, str]] = None,
    hand_set: bool = False,
) -> DomainResult:
    """One selected domain: policy, bump, catch-up, mirror sync (D2–D2b).

    The live base comes from the domain's source of truth (the FIRST
    version_files entry) at the resolved target ref; a repository that has
    not declared the key on the target yet falls back to the working tree
    (first adoption); neither existing is an error — the truth cannot be
    guessed. The no-downgrade rule and coalescing apply per domain. The
    bump kind follows the selection source: the name declares importance
    (slug → the class kind or the domain override); an unnamed passenger
    (path-only) takes its earliest fired trigger's effect (D2b). On an
    ignore-class branch only an explicit trigger effect writes (inherited
    has no class kind to take there), and no domain is ever forced
    backwards — a hand bump survives the branch.

    ``hand_set`` (core/16): on a domain that declares ``rollback``, a value
    staged by hand in the source of truth IS the truth — whatever its order
    against the target (an upstream rollback moves it DOWN). The source is
    never moved; only the mirrors are made equal to it.
    """
    master_regex = cfg.version.parse_regex
    first = domain.version_files[0]

    base: Optional[RegexVersion] = None
    base_unparsable: Optional[str] = None
    if target_branch is not None:
        try:
            base = entry_value_at_ref(
                root, f"{cfg.git.remote}/{target_branch}", first, master_regex
            )
        except (VersionError, VersionFileError) as exc:
            # the target carries a value the declared format cannot read —
            # a format migration when the tree already speaks the new
            # format (handled below), rot otherwise (re-raised below)
            base_unparsable = str(exc)
    try:
        local = entry_value_in_worktree(root, first, master_regex)
    except (VersionError, VersionFileError) as exc:
        raise HookError(
            f"domain {domain.name}: cannot read its source of truth "
            f"({first.file if first.key is not None else first.path}): {exc}"
        ) from exc
    if hand_set and local is not None:
        # A DECLARED ROLLBACK (core/16): the human staged this value in the
        # source of truth — it is the truth, above OR below the target. The
        # hook never moves it; it makes the mirrors equal to it. Without the
        # domain's `rollback: true` this branch is never reached and the
        # no-downgrade rule stands.
        below_target = base is not None and local.compare(base) < 0
        log.info(
            "voohook: %s: domain %s: set by hand — %s is the truth%s",
            branch,
            domain.name,
            local,
            " (a rollback: the target has {})".format(base) if below_target else "",
        )
        return DomainResult(
            name=domain.name,
            base=base,
            local=local,
            version=None,
            selected_by=("slug" if path_effect is None else "both")
            if slug
            else "paths",
            product_neutral=domain.product_neutral,
            files=_sync_entries(root, cfg, domain.version_files, local, dry_run),
        )
    if base is None and local is not None and cls.policy != KEEP:
        # FIRST ADOPTION IS A DECLARATION, NOT A BUMP (core/15). The target
        # gives no anchor — it carries no value for the domain yet, or one
        # the declared format cannot read while the tree already speaks it
        # (this branch IS the format migration). The local value is the
        # anchor: the seed is not bumped (it was re-bumped on every run
        # until the merge), and the CI gate can pass the adoption diff.
        log.info(
            "voohook: %s: domain %s: declared here — %s is the anchor (%s)",
            branch,
            domain.name,
            local,
            "the target carries no value for it yet"
            if base_unparsable is None
            else "the target's value does not parse under the declared "
            "format: " + base_unparsable,
        )
        return DomainResult(
            name=domain.name,
            base=local,
            local=local,
            version=None,
            selected_by=("slug" if path_effect is None else "both")
            if slug
            else "paths",
            product_neutral=domain.product_neutral,
            files=_sync_entries(root, cfg, domain.version_files, local, dry_run),
        )
    if base is None and base_unparsable is not None:
        # the target's value does not parse and the tree has no readable
        # value either: nothing anchors this domain — rot must stay loud
        raise HookError(
            f"domain {domain.name}: cannot read the base in "
            f"{cfg.git.remote}/{target_branch}: {base_unparsable}"
        )
    if base is None:
        base = local  # a keep-class branch: convergence starts from the tree
    if base is None:
        if cls.policy != KEEP:
            raise HookError(
                f"domain {domain.name}: no value for its source of truth "
                f"({first.file if first.key is not None else first.path}) in "
                f"{cfg.git.remote}/{target_branch} nor the working tree — "
                "declare it before the domain can bump"
            )
        # convergence with nothing to converge: the declared domain has no
        # value anywhere yet — not an error, the manifest simply cannot drift
        log.info(
            "voohook: domain %s: no value for its source of truth (%s) in "
            "%s/%s nor the working tree — nothing to converge, skipped",
            domain.name,
            first.file if first.key is not None else first.path,
            cfg.git.remote,
            target_branch,
        )
        return DomainResult(name=domain.name, product_neutral=domain.product_neutral)

    effect_index, effect = path_effect or (None, "inherited")
    if cls.policy == IGNORE:
        # no class kind to inherit on an ignore branch: only the config's
        # explicit words write — the trigger's effect, or the domain's
        # own bump override
        kind = domain.bump or (effect if effect != "inherited" else None)
    elif slug:
        kind = domain.bump or cls.bump
    else:
        kind = cls.bump if effect == "inherited" else effect
    if path_effect is not None:
        log.debug(
            "voohook: domain %s selected by trigger %s (bump %s)",
            domain.name,
            effect_index,
            effect,
        )
    selected_by = ("slug" if path_effect is None else "both") if slug else "paths"
    new_value = _apply_domain_policy(cls, domain, base, local, kind)

    result = DomainResult(
        name=domain.name,
        bump=kind,
        base=base,
        local=local,
        version=new_value,
        selected_by=selected_by if cls.policy != KEEP else None,
        product_neutral=domain.product_neutral,
    )
    reference = new_value if new_value is not None else local
    if reference is not None:
        result.files = _sync_entries(root, cfg, domain.version_files, reference, dry_run)

    old_label = str(local) if local is not None else "<none>"
    if new_value is not None:
        log.info(
            "%svoohook: %s: domain %s: %s -> %s%s",
            "[dry-run] " if dry_run else "",
            branch,
            domain.name,
            old_label,
            new_value,
            f" (bump {kind})" if kind else "",
        )
    elif result.files:
        log.info(
            "%svoohook: %s: domain %s keeps %s (%d mirror(s) synced)",
            "[dry-run] " if dry_run else "",
            branch,
            domain.name,
            old_label,
            len(result.files),
        )
    return result


def _apply_domain_policy(
    cls: BranchClass,
    domain: DomainConfig,
    base: RegexVersion,
    local: Optional[RegexVersion],
    kind: Optional[str],
) -> Optional[RegexVersion]:
    """The class policy instantiated for one domain (mirrors the product)."""
    if cls.policy == KEEP:
        if local is None or local.compare(base) < 0:
            return base  # per-domain catch-up, e.g. on the integration branch
        return None
    if cls.policy == INCREMENT or kind is not None:
        # an ignore-class branch still bumps a domain whose trigger names
        # an explicit effect — the config said what the path-bump means
        assert kind is not None  # an increment class carries a bump kind
        try:
            new_value = base.bump(kind, reset_lower=cls.reset_lower_parts)
        except VersionError as exc:
            raise HookError(
                f"domain {domain.name}: cannot bump {kind!r} of {base}: {exc}"
            ) from exc
        if local is not None and new_value.compare(local) <= 0:
            log.info(
                "voohook: domain %s: %s already >= computed %s, nothing to do",
                domain.name,
                local,
                new_value,
            )
            return None
        return new_value
    # IGNORE without an explicit kind: the class said "version untouched"
    # — write nothing, and never backwards: a hand bump (the D3 hand-edit
    # channel) survives the branch
    return None


def _sync_entries(
    root: Path,
    cfg: AppConfig,
    entries: List[VersionFileConfig],
    reference: RegexVersion,
    dry_run: bool,
) -> List[str]:
    """Sync a list of mirror entries (the product's or one domain's) to the
    reference version.

    Two mirror forms share one reference. Text mirrors: entry regexes are
    compiled with re.MULTILINE (anchors bind per line) and their named
    groups — a subset of the reference's spec groups, enforced by the
    validator — are replaced by the reference version's group values; the
    first match is bumped unless replace_all is set, and more than one match
    produces a warning. Key mirrors: a yq-style key in a YAML file, read and
    written the same comment-preserving way the master itself is (an
    optional per-entry parse_regex re-decomposes the mirror's format).
    Missing files are skipped; a text file without a single match, a YAML
    file without the key, or a value the mirror spec cannot parse are
    HookErrors. Returns the paths that were written (or, in dry-run, would
    have been), each once even when several mirrors share a file.
    """
    changed: List[str] = []
    for entry in entries:
        if entry.key is not None:
            written = _mirror_key(root, cfg, entry, reference, dry_run)
        else:
            written = _mirror_text(root, entry, reference, dry_run)
        if written is not None and written not in changed:
            changed.append(written)
    return changed


def _mirror_text(
    root: Path, entry: VersionFileConfig, reference: RegexVersion, dry_run: bool
) -> Optional[str]:
    path = root / entry.path
    if not path.exists():
        log.debug("version file %s does not exist — skipped", entry.path)
        return None
    pattern = re.compile(entry.regex, re.MULTILINE)
    text = path.read_text(encoding="utf-8")
    matches = list(pattern.finditer(text))
    if not matches:
        raise HookError(
            f"{entry.path}: no match for version_files regex {entry.regex!r}"
        )
    if len(matches) > 1 and not entry.replace_all:
        log.warning(
            "%d matches for %s — bumping the first; set replace_all: true to sync all",
            len(matches),
            entry.path,
        )
    new_text = pattern.sub(
        lambda match: _splice_match(match, reference), text, count=0 if entry.replace_all else 1
    )
    if new_text == text:
        return None
    if not dry_run:
        path.write_text(new_text, encoding="utf-8")
    return entry.path


def _mirror_key(
    root: Path, cfg: AppConfig, entry: VersionFileConfig, reference: RegexVersion, dry_run: bool
) -> Optional[str]:
    """The key-mirror form: the yq-style key in a YAML file."""
    path = root / entry.file
    if not path.exists():
        log.debug("version file %s does not exist — skipped", entry.file)
        return None
    text = path.read_text(encoding="utf-8")
    try:
        value = read_key(text, entry.key)
    except VersionFileError as exc:
        raise HookError(f"{entry.file}: {exc}") from exc
    if value is None:
        raise HookError(
            f"{entry.file}: no value at key {entry.key!r} for the version_files mirror"
        )
    spec = VersionSpec(entry.parse_regex or cfg.version.parse_regex)
    try:
        current = spec.parse(value)
    except VersionError as exc:
        raise HookError(f"{entry.file}: key {entry.key!r}: {exc}") from exc
    new_value = _splice_match(current.match, reference)
    if new_value == value:
        return None
    try:
        new_text = write_key(text, entry.key, new_value)
    except VersionFileError as exc:
        raise HookError(f"cannot update {entry.key!r} in {entry.file}: {exc}") from exc
    if not dry_run:
        path.write_text(new_text, encoding="utf-8")
    return entry.file


def _splice_match(match: re.Match, reference: RegexVersion) -> str:
    """Replace the match's named groups with the reference version's values."""
    replaced = match.group(0)
    base = match.start()
    spans = sorted(
        (
            (match.start(name) - base, match.end(name) - base, reference.group(name))
            for name in match.re.groupindex
        ),
        key=lambda item: item[0],
        reverse=True,
    )
    for start, end, value in spans:
        if value is not None:
            replaced = replaced[:start] + value + replaced[end:]
    return replaced


def _resolve_base(
    root: Path, cfg: AppConfig, spec: VersionSpec, cls: BranchClass
) -> Tuple[str, RegexVersion]:
    if cfg.git.fetch:
        heads = gittools.ls_remote_heads(root, cfg.git.remote)
    else:
        heads = gittools.remote_heads_local(root, cfg.git.remote)
    if not heads:
        raise BootstrapSkip(
            f"{cfg.git.remote!r} has no branches yet — bootstrap commit: the hook "
            f"starts versioning after the first push"
        )

    target_class, target_branch, ambiguous = resolve_target(cls, cfg.branch_flow, heads)
    if ambiguous:
        raise HookError(
            f"class {target_class.name!r} matches several remote branches: "
            f"{', '.join(ambiguous)}; resolution prefers a branch named exactly "
            f"like the class (origin/<name>) — rename the class or tighten the regex"
        )
    if target_branch is None:
        chain = " -> ".join(c.name for c in chain_from(cls, cfg.branch_flow))
        raise HookError(f"no remote branch matches {chain}: cannot determine the base for class {cls.name!r}")

    if cfg.git.fetch:
        gittools.fetch(root, cfg.git.remote, target_branch)
    ref = f"{cfg.git.remote}/{target_branch}"
    text = gittools.read_file_from_ref(root, ref, cfg.version.file)
    if text is None:
        raise HookError(f"{cfg.version.file} not found in {ref}: cannot determine the base version")
    try:
        base = _version_from_text(text, spec, cfg)
    except (VersionError, VersionFileError) as exc:
        raise HookError(f"cannot read {cfg.version.key!r} from {cfg.version.file} in {ref}: {exc}") from exc
    if base is None:
        raise HookError(f"path {cfg.version.key!r} not found in {cfg.version.file} in {ref}")
    return target_branch, base


def _apply_policy(
    cls: BranchClass, branch: str, base: Optional[RegexVersion], local: Optional[RegexVersion]
) -> Optional[RegexVersion]:
    """The version to write, or None when nothing should change."""
    if cls.policy == KEEP:
        if base is not None and (local is None or local.compare(base) < 0):
            return base  # quiet catch-up, e.g. a hotfix that reached main
        label = str(local) if local is not None else "no local version"
        log.info("voohook: %s: protected %s keeps %s", branch, cls.name, label)
        return None
    if cls.policy == INCREMENT:
        assert base is not None  # non-protected classes always have a target
        try:
            new_version = base.bump(cls.bump or "", reset_lower=cls.reset_lower_parts)
        except VersionError as exc:
            raise HookError(f"cannot bump {cls.bump!r} of class {cls.name!r} in {base}: {exc}") from exc
        if local is not None and new_version.compare(local) <= 0:
            log.info(
                "voohook: %s: version %s already >= computed %s, nothing to do",
                branch,
                local,
                new_version,
            )
            return None
        return new_version
    # IGNORE: force the target's version
    assert base is not None
    if local == base:
        return None
    return base


def _version_from_text(text: str, spec: VersionSpec, cfg: AppConfig) -> Optional[RegexVersion]:
    value = read_key(text, cfg.version.key)
    if value is None:
        return None
    return spec.parse(value)
