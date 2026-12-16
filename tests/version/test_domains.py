"""The domain engine: slug selection, per-domain bump/catch-up,
first-mirror-is-source (docs/version-domains.md, the decided contract)."""

from __future__ import annotations

import json
import logging

import pytest

from voohook.version import AppConfig, HookError, run_hook
from voohook.version.config import (
    BranchClass,
    ConfigError,
    DomainConfig,
    TriggerConfig,
    VersionFileConfig,
    load_config,
)

# same dir as conftest/test_hook: pytest puts it on sys.path
from .test_hook import _check, _json_run, read_version, stage_change, staged_files

NO_V_REGEX = r"^(?P<major>\d+)\.(?P<minor>\d+)\.(?P<patch>\d+)$"
SERVICE_REGEX = '^version = "(?P<major>\\d+)\\.(?P<minor>\\d+)\\.(?P<patch>\\d+)"$'

TP1_KEY = "domains.test_project_1"
TP3_KEY = "domains.test_project_3"


def tp1_domain(match: str = "test_project_1", **overrides) -> DomainConfig:
    entry = VersionFileConfig(file="env.yml", key=TP1_KEY)
    return DomainConfig(name="test_project_1", match=match, version_files=[entry], **overrides)


def seed_master_domains(git, repo, test_project_1: str = "v1.0.0", test_project_3: str = "v2.0.0") -> None:
    (repo / "env.yml").write_text(
        f"version: v1.2.3\ndomains:\n  test_project_1: {test_project_1}\n  test_project_3: {test_project_3}\n",
        encoding="utf-8",
    )
    git("add", "env.yml", cwd=repo)
    git("commit", "-m", "seed domain keys", cwd=repo)
    git("push", "-q", "origin", "master", cwd=repo)


def read_key_line(repo, key: str) -> str:
    for line in (repo / "env.yml").read_text(encoding="utf-8").splitlines():
        if line.strip().startswith(key.split(".")[-1] + ":"):
            return line
    raise AssertionError(f"key line for {key} not found")


# --- selection (D2) ---


def test_no_domains_section_behaves_as_today(repo, git):
    git("checkout", "-b", "feature/login", cwd=repo)
    stage_change(git, repo)
    result = run_hook(AppConfig(), repo=repo)
    assert result.domains == []
    assert read_version(repo) == "v1.3.3"


def test_branch_matching_no_slug_bumps_the_product_only(repo, git):
    seed_master_domains(git, repo)
    git("checkout", "-b", "feature/login", cwd=repo)
    stage_change(git, repo)
    result = run_hook(AppConfig(domains=[tp1_domain()]), repo=repo)
    assert result.domains == []
    assert read_version(repo) == "v1.3.3"
    assert "test_project_1: v1.0.0" in (repo / "env.yml").read_text(encoding="utf-8")


def test_the_slug_selects_the_domain_and_both_levels_bump(repo, git):
    seed_master_domains(git, repo)
    git("checkout", "-b", "feature/tooling-2/test_project_1_ingestion_policy", cwd=repo)
    stage_change(git, repo)
    result = run_hook(AppConfig(domains=[tp1_domain()]), repo=repo)
    assert read_version(repo) == "v1.3.3"  # the product: its own rhythm (D1)
    (domain,) = result.domains
    assert domain.name == "test_project_1"
    assert str(domain.version) == "v1.1.0"  # minor, inherited from the class (D4)
    assert "test_project_1: v1.1.0" in (repo / "env.yml").read_text(encoding="utf-8")
    assert "env.yml" in staged_files(git, repo)


def test_two_slugs_bump_both_domains(repo, git):
    seed_master_domains(git, repo)
    test_project_3 = DomainConfig(
        name="test_project_3",
        match="test_project_3",
        version_files=[VersionFileConfig(file="env.yml", key=TP3_KEY)],
    )
    git("checkout", "-b", "feature/test_project_1-and-test_project_3-refactor", cwd=repo)
    stage_change(git, repo)
    result = run_hook(AppConfig(domains=[tp1_domain(), test_project_3]), repo=repo)
    text = (repo / "env.yml").read_text(encoding="utf-8")
    assert "test_project_1: v1.1.0" in text and "test_project_3: v2.1.0" in text
    assert [d.name for d in result.domains] == ["test_project_1", "test_project_3"]


def test_domain_bump_override_beats_the_class(repo, git):
    seed_master_domains(git, repo)
    git("checkout", "-b", "feature/test_project_1-churn", cwd=repo)
    stage_change(git, repo)
    result = run_hook(AppConfig(domains=[tp1_domain(bump="patch")]), repo=repo)
    (domain,) = result.domains
    assert str(domain.version) == "v1.0.1"  # the override: patch, not minor
    assert read_version(repo) == "v1.3.3"  # the product still takes the class bump


# --- the source of truth (D3) ---


def test_first_mirror_is_the_source_of_truth(repo, git):
    seed_master_domains(git, repo)
    (repo / "services").mkdir()
    (repo / "services" / "pyproject.toml").write_text('version = "0.9.0"\n', encoding="utf-8")
    git("add", "-A", cwd=repo)
    git("commit", "-m", "stale service mirror", cwd=repo)
    git("push", "-q", "origin", "master", cwd=repo)
    domain = DomainConfig(
        name="test_project_1",
        match="test_project_1",
        version_files=[
            VersionFileConfig(file="env.yml", key=TP1_KEY),
            VersionFileConfig(path="services/pyproject.toml", regex=SERVICE_REGEX),
        ],
    )
    git("checkout", "-b", "feature/test_project_1-fix", cwd=repo)
    stage_change(git, repo)
    result = run_hook(AppConfig(domains=[domain]), repo=repo)
    (one,) = result.domains
    assert str(one.version) == "v1.1.0"  # from env.yml at v1.0.0, not the 0.9.0 mirror
    assert (repo / "services" / "pyproject.toml").read_text(encoding="utf-8") == (
        'version = "1.1.0"\n'  # the v-less text mirror rendered from the domain version
    )
    assert sorted(one.files) == ["env.yml", "services/pyproject.toml"]


def test_hand_edit_forward_is_kept(repo, git):
    seed_master_domains(git, repo)  # the target carries v1.0.0
    git("checkout", "-b", "feature/test_project_1-work", cwd=repo)
    (repo / "env.yml").write_text(  # a human hand moved the local value ahead
        "version: v1.2.3\ndomains:\n  test_project_1: v9.9.9\n  test_project_3: v2.0.0\n",
        encoding="utf-8",
    )
    stage_change(git, repo)
    result = run_hook(AppConfig(domains=[tp1_domain()]), repo=repo)
    (domain,) = result.domains
    assert domain.version is None  # computed v1.1.0 < the hand-set v9.9.9
    assert "test_project_1: v9.9.9" in (repo / "env.yml").read_text(encoding="utf-8")


def test_first_adoption_declares_the_local_value_it_does_not_bump_it(repo, git):
    # master carries no domain keys yet; the working tree declares one.
    # The seed is the ANCHOR (core/15, issue #104): bumping it re-bumped it
    # on every run and the CI gate could never pass the adoption diff.
    git("checkout", "-b", "feature/test_project_1-first", cwd=repo)
    (repo / "env.yml").write_text(
        "version: v1.2.3\ndomains:\n  test_project_1: v1.0.0\n", encoding="utf-8"
    )
    stage_change(git, repo)
    result = run_hook(AppConfig(domains=[tp1_domain()]), repo=repo)
    (domain,) = result.domains
    assert domain.version is None  # a declaration, not a bump
    assert str(domain.base) == "v1.0.0" and str(domain.local) == "v1.0.0"
    assert domain.files == []  # nothing to write: the gate passes the diff
    assert "test_project_1: v1.0.0" in (repo / "env.yml").read_text(encoding="utf-8")


def test_missing_source_of_truth_blocks(repo, git):
    git("checkout", "-b", "feature/test_project_1-void", cwd=repo)
    stage_change(git, repo)
    with pytest.raises(HookError, match="test_project_1.*no value for its source of truth"):
        run_hook(AppConfig(domains=[tp1_domain()]), repo=repo)


# --- the GitFlow corners (D5) ---


def test_hotfix_bumps_the_product_patch_and_the_domain_patch(repo, git):
    seed_master_domains(git, repo)
    git("checkout", "-b", "patch/test_project_1-urgency", cwd=repo)  # the patch class
    stage_change(git, repo)
    result = run_hook(AppConfig(domains=[tp1_domain()]), repo=repo)
    assert read_version(repo) == "v1.2.4"  # the product patch
    (domain,) = result.domains
    assert str(domain.version) == "v1.0.1"  # the domain patch


def test_domain_catches_up_on_the_integration_branch(repo, git):
    seed_master_domains(git, repo, test_project_1="v1.1.0")  # the train left with v1.1.0
    flow = [
        BranchClass(name="master", regex=r"^master$", protected=True, policy="keep"),
        BranchClass(
            name="integration",
            regex=r"^release-s\d+$",
            protected=True,
            policy="keep",
            target="master",
            newest=True,
        ),
    ]
    git("checkout", "-b", "release-s3", cwd=repo)
    (repo / "env.yml").write_text(
        "version: v1.2.3\ndomains:\n  test_project_1: v1.0.0\n  test_project_3: v2.0.0\n",
        encoding="utf-8",
    )  # this branch missed the test_project_1 train — and its name carries no slug
    stage_change(git, repo)
    result = run_hook(
        AppConfig(branch_flow=flow, domains=[tp1_domain()]), repo=repo
    )
    (domain,) = result.domains  # convergence touches every declared domain
    assert domain.version is not None and str(domain.version) == "v1.1.0"  # catch-up
    assert "test_project_1: v1.1.0" in (repo / "env.yml").read_text(encoding="utf-8")
    assert read_version(repo) == "v1.2.3"  # the product keeps on the protected class


def test_newest_resolves_several_integration_branches(repo, git):
    flow = [
        BranchClass(name="master", regex=r"^master$", protected=True, policy="keep"),
        BranchClass(
            name="integration",
            regex=r"^release-s\d+$",
            protected=True,
            policy="keep",
            target="master",
            newest=True,
        ),
        BranchClass(
            name="feature",
            regex=r"^feat(ure)?",
            target="integration",
            policy="increment",
            bump="minor",
        ),
    ]
    for name in ("release-s3", "release-s10", "release-s9"):
        git("checkout", "-b", name, cwd=repo)
        git("push", "-q", "origin", name, cwd=repo)
    git("checkout", "-b", "feature/onto-the-train", cwd=repo)  # targets the newest
    stage_change(git, repo)
    result = run_hook(AppConfig(branch_flow=flow), repo=repo)
    assert result.target_branch == "release-s10"  # natural order: s10 > s9 > s3
    assert read_version(repo) == "v1.3.3"


def test_without_newest_several_integration_branches_stay_ambiguous(repo, git):
    flow = [
        BranchClass(name="master", regex=r"^master$", protected=True, policy="keep"),
        BranchClass(
            name="integration",
            regex=r"^release-s\d+$",
            protected=True,
            policy="keep",
            target="master",
        ),
        BranchClass(
            name="feature",
            regex=r"^feat(ure)?",
            target="integration",
            policy="increment",
            bump="minor",
        ),
    ]
    for name in ("release-s3", "release-s4"):
        git("checkout", "-b", name, cwd=repo)
        git("push", "-q", "origin", name, cwd=repo)
    git("checkout", "-b", "feature/onto-the-train", cwd=repo)
    stage_change(git, repo)
    with pytest.raises(HookError, match="matches several remote branches"):
        run_hook(AppConfig(branch_flow=flow), repo=repo)


# --- CI mode ---


def test_check_reports_a_stale_domain(repo, git):
    seed_master_domains(git, repo)
    (repo / ".version-hook.yml").write_text(
        "version:\n"
        "  file: env.yml\n"
        "  key: version\n"
        "domains:\n"
        "  - name: test_project_1\n"
        "    match: test_project_1\n"
        "    version_files:\n"
        f"      - file: env.yml\n        key: {TP1_KEY}\n",
        encoding="utf-8",
    )
    proc = _check(repo, "--branch", "feature/test_project_1-stale")
    assert proc.returncode == 1
    assert "domain test_project_1 must be v1.1.0" in proc.stderr


# --- --json domains[] (D8: data, not policy) ---


def write_domain_config(repo) -> None:
    (repo / ".version-hook.yml").write_text(
        "version:\n"
        "  file: env.yml\n"
        "  key: version\n"
        "domains:\n"
        "  - name: test_project_1\n"
        "    match: test_project_1\n"
        "    version_files:\n"
        f"      - file: env.yml\n        key: {TP1_KEY}\n",
        encoding="utf-8",
    )


def test_json_reports_domains(repo, git):
    seed_master_domains(git, repo)
    write_domain_config(repo)  # the CLI subprocess reads the file, not memory
    proc = _json_run(repo, "--dry-run", "--branch", "feature/tooling-2/test_project_1_policy")
    assert proc.returncode == 0
    payload = json.loads(proc.stdout)
    assert payload["action"] == "would-update"
    assert payload["version"] == "v1.3.3"
    (domain,) = payload["domains"]
    assert domain["name"] == "test_project_1"
    assert domain["current"] == "v1.0.0"
    assert domain["next"] == "v1.1.0"
    assert domain["base_version"] == "v1.0.0"
    assert domain["bump"] == "minor"
    assert domain["files"] == ["env.yml"]
    assert domain["would_change"] is True
    assert "product_neutral" not in domain  # D9: presence-as-signal


def test_json_marks_product_neutral_domains(repo, git):
    seed_master_domains(git, repo)
    (repo / ".version-hook.yml").write_text(
        "version:\n"
        "  file: env.yml\n"
        "  key: version\n"
        "domains:\n"
        "  - name: test_project_3\n"
        "    match: test_project_3\n"
        "    product_neutral: true\n"
        "    version_files:\n"
        f"      - file: env.yml\n        key: {TP3_KEY}\n",
        encoding="utf-8",
    )
    proc = _json_run(repo, "--dry-run", "--branch", "feature/test_project_3-bench")
    assert proc.returncode == 0
    payload = json.loads(proc.stdout)
    (domain,) = payload["domains"]
    assert domain["name"] == "test_project_3"
    assert domain["product_neutral"] is True  # D9: the emulator flag travels


def test_product_neutral_must_be_boolean(tmp_path):
    (tmp_path / ".version-hook.yml").write_text(
        "version:\n"
        "  file: env.yml\n"
        "  key: version\n"
        "domains:\n"
        "  - name: test_project_1\n"
        "    match: test_project_1\n"
        "    product_neutral: 'yes'\n"
        "    version_files:\n"
        f"      - file: env.yml\n        key: {TP1_KEY}\n",
        encoding="utf-8",
    )
    with pytest.raises(ConfigError, match="product_neutral must be a boolean"):
        load_config(None, repo_root=tmp_path)


def test_json_domains_empty_when_no_slug(repo, git):
    seed_master_domains(git, repo)
    write_domain_config(repo)
    proc = _json_run(repo, "--dry-run", "--branch", "feature/login")
    assert proc.returncode == 0
    payload = json.loads(proc.stdout)
    assert payload["domains"] == []


def test_json_check_symmetric_domain_only_still_exits_1(repo, git):
    seed_master_domains(git, repo)
    write_domain_config(repo)
    # the product is already where it would land; only the domain is stale
    git("checkout", "-b", "feature/test_project_1-stale", cwd=repo)
    (repo / "env.yml").write_text(
        "version: v1.3.3\ndomains:\n  test_project_1: v1.0.0\n  test_project_3: v2.0.0\n",
        encoding="utf-8",
    )
    proc = _json_run(repo, "--check", "--branch", "feature/test_project_1-stale")
    assert proc.returncode == 1  # any level would-bump exits 1 (D8)
    payload = json.loads(proc.stdout)
    assert payload["action"] == "would-update"
    assert payload["version"] is None  # the product has nothing to write…
    (domain,) = payload["domains"]
    assert domain["next"] == "v1.1.0" and domain["would_change"] is True  # …the domain does


# --- validation (exit 2, the option named) ---


def write_domains_config(tmp_path, domains_yaml: str) -> None:
    (tmp_path / ".version-hook.yml").write_text(
        "version:\n"
        "  file: env.yml\n"
        "  key: version\n"
        "domains:\n"
        f"{domains_yaml}",
        encoding="utf-8",
    )


def test_config_requires_a_source_of_truth(tmp_path):
    write_domains_config(tmp_path, "  - name: test_project_1\n    match: test_project_1\n")
    with pytest.raises(ConfigError, match="source of truth"):
        load_config(None, repo_root=tmp_path)


def test_config_rejects_domain_master_collision(tmp_path):
    write_domains_config(
        tmp_path,
        "  - name: test_project_1\n"
        "    match: test_project_1\n"
        "    version_files:\n"
        "      - file: env.yml\n        key: version\n",
    )
    with pytest.raises(ConfigError, match="product master"):
        load_config(None, repo_root=tmp_path)


def test_config_rejects_duplicate_domain_names(tmp_path):
    write_domains_config(
        tmp_path,
        "  - name: test_project_1\n    match: test_project_1\n"
        "    version_files:\n      - file: env.yml\n        key: domains.test_project_1\n"
        "  - name: test_project_1\n    match: other\n"
        "    version_files:\n      - file: env.yml\n        key: domains.other\n",
    )
    with pytest.raises(ConfigError, match="duplicate domain names"):
        load_config(None, repo_root=tmp_path)


def test_config_rejects_foreign_bump_group(tmp_path):
    write_domains_config(
        tmp_path,
        "  - name: test_project_1\n    match: test_project_1\n    bump: build\n"
        "    version_files:\n      - file: env.yml\n        key: domains.test_project_1\n",
    )
    with pytest.raises(ConfigError, match="no group named 'build'"):
        load_config(None, repo_root=tmp_path)


def test_config_rejects_class_bump_the_domain_cannot_render(tmp_path):
    # the default flow's feature class bumps 'minor'; this domain's format
    # has only 'major' — the inherited bump cannot render
    (tmp_path / ".version-hook.yml").write_text(
        "version:\n"
        "  file: env.yml\n"
        "  key: version\n"
        "domains:\n"
        "  - name: legacy\n"
        "    match: legacy\n"
        "    version_files:\n"
        "      - file: env.yml\n"
        "        key: domains.legacy\n"
        '        parse_regex: \'^(?P<major>\\d+)$\'\n',
        encoding="utf-8",
    )
    with pytest.raises(ConfigError, match="bumps 'patch'"):
        load_config(None, repo_root=tmp_path)


def test_config_accepts_explicit_inherited_bump(tmp_path):
    write_domains_config(
        tmp_path,
        "  - name: test_project_1\n    match: test_project_1\n    bump: inherited\n"
        "    version_files:\n      - file: env.yml\n        key: domains.test_project_1\n",
    )
    cfg = load_config(None, repo_root=tmp_path)
    assert cfg.domains[0].bump is None  # the explicit default == no override


# core/13 — anchored-match hygiene: a bare match warns (the #81 substring
# trap), an anchored one stays quiet (matrix case 32)
def _match_config(tmp_path, match: str) -> None:
    (tmp_path / ".version-hook.yml").write_text(
        "version:\n"
        "  file: env.yml\n"
        "  key: version\n"
        "domains:\n"
        "  - name: test_project_1\n"
        f"    match: '{match}'\n"
        "    version_files:\n"
        f"      - file: env.yml\n        key: {TP1_KEY}\n",
        encoding="utf-8",
    )


def test_bare_match_warns_to_anchor(tmp_path, caplog):
    _match_config(tmp_path, "test_project_1")
    with caplog.at_level(logging.WARNING, logger="voohook"):
        cfg = load_config(None, repo_root=tmp_path)
    assert cfg.domains[0].match == "test_project_1"  # it still loads
    assert any(
        "anchor it" in record.message for record in caplog.records
    ), "a bare match must warn at load"


def test_anchored_match_stays_quiet(tmp_path, caplog):
    _match_config(tmp_path, r"(^|/)test_project_1([_-]|$)")
    with caplog.at_level(logging.WARNING, logger="voohook"):
        load_config(None, repo_root=tmp_path)
    assert not any(
        "anchor it" in record.message for record in caplog.records
    ), "an anchored match is the canonical form — no warning"


# core/14 — the upstream-tracking domain end to end: a hand-set upstream
# bump survives the floor; a real change still bumps the revision
# (issue #100, matrix case 33)
def upstream_domain() -> DomainConfig:
    return DomainConfig(
        name="test_project_1",
        match=None,
        bump="revision",
        triggers=[
            TriggerConfig(paths=[r"^services/tp1/"], bump="revision"),
        ],
        version_files=[
            VersionFileConfig(
                file="env.yml",
                key=TP1_KEY,
                parse_regex=r"^(?P<upstream>\d+\.\d+\.\d+)-(?P<revision>\d+)$",
            ),
            VersionFileConfig(
                path="services/tp1/Dockerfile",
                regex=r"^ARG CONTENT_VERSION=(?P<upstream>\d+\.\d+\.\d+)-(?P<revision>\d+)$",
            ),
        ],
    )


def seed_upstream_shape(git, repo) -> None:
    (repo / "env.yml").write_text(
        "version: v1.2.3\ndomains:\n  test_project_1: 3.1.7-2\n", encoding="utf-8"
    )
    (repo / "services/tp1").mkdir(parents=True, exist_ok=True)
    (repo / "services/tp1/Dockerfile").write_text(
        "FROM alpine:3.24\nARG CONTENT_VERSION=3.1.7-2\nRUN apk add acme\n",
        encoding="utf-8",
    )
    git("add", "-A", cwd=repo)
    git("commit", "-m", "seed the upstream-tracking shape", cwd=repo)
    git("push", "-q", "origin", "master", cwd=repo)


def test_hand_set_upstream_survives_the_floor(repo, git):
    seed_upstream_shape(git, repo)
    git("checkout", "-b", "feature/acme-3.1.8", cwd=repo)
    # the developer moves upstream by hand (revision -1) and changes the image
    (repo / "env.yml").write_text(
        "version: v1.2.3\ndomains:\n  test_project_1: 3.1.8-1\n", encoding="utf-8"
    )
    dockerfile = repo / "services/tp1/Dockerfile"
    dockerfile.write_text(
        "FROM alpine:3.24\nARG CONTENT_VERSION=3.1.8-1\nRUN apk add socat\n",
        encoding="utf-8",
    )
    git("add", "-A", cwd=repo)
    result = run_hook(AppConfig(domains=[upstream_domain()]), repo=repo)
    (one,) = result.domains
    assert one.selected_by == "paths"  # the RUN line classified as work
    assert one.version is None  # 3.1.8-1 >= computed 3.1.7-3 — nothing to do
    assert "test_project_1: 3.1.8-1" in (repo / "env.yml").read_text(encoding="utf-8")
    assert "CONTENT_VERSION=3.1.8-1" in dockerfile.read_text(encoding="utf-8")


def test_real_change_still_bumps_the_revision(repo, git):
    seed_upstream_shape(git, repo)
    git("checkout", "-b", "feature/acme-socat", cwd=repo)
    dockerfile = repo / "services/tp1/Dockerfile"
    dockerfile.write_text(
        "FROM alpine:3.24\nARG CONTENT_VERSION=3.1.7-2\nRUN apk add socat\n",
        encoding="utf-8",
    )
    git("add", "services/tp1/Dockerfile", cwd=repo)
    result = run_hook(AppConfig(domains=[upstream_domain()]), repo=repo)
    (one,) = result.domains
    assert str(one.version) == "3.1.7-3"  # the revision bump on the same upstream
    assert "test_project_1: 3.1.7-3" in (repo / "env.yml").read_text(encoding="utf-8")
    assert "CONTENT_VERSION=3.1.7-3" in dockerfile.read_text(encoding="utf-8")


# core/15 — first adoption is a DECLARATION, not a bump (issue #104, matrix
# cases 34–36). The upstream-revision shape: major.minor.patch-revision, a
# Dockerfile ARG mirror, a path-only domain.
UPSTREAM_REVISION = r"^(?P<major>\d+)\.(?P<minor>\d+)\.(?P<patch>\d+)-(?P<revision>\d+)$"
ARG_REGEX = r"^ARG CONTENT_VERSION=" + UPSTREAM_REVISION[1:]
ADOPTION_CONFIG = f"""version:
  file: env.yml
  key: version
domains:
  - name: test_project_1
    bump: revision
    triggers:
      - paths: ['^services/test_project_1/']
        bump: revision
    version_files:
      - file: env.yml
        key: {TP1_KEY}
        parse_regex: '{UPSTREAM_REVISION}'
      - path: services/test_project_1/Dockerfile
        regex: '{ARG_REGEX}'
"""


def image_domain() -> DomainConfig:
    return DomainConfig(
        name="test_project_1",
        match=None,
        bump="revision",
        triggers=[TriggerConfig(paths=[r"^services/test_project_1/"], bump="revision")],
        version_files=[
            VersionFileConfig(file="env.yml", key=TP1_KEY, parse_regex=UPSTREAM_REVISION),
            VersionFileConfig(path="services/test_project_1/Dockerfile", regex=ARG_REGEX),
        ],
    )


def dockerfile(repo, literal: str, tail: str = "RUN apk add demo\n") -> None:
    (repo / "services/test_project_1").mkdir(parents=True, exist_ok=True)
    (repo / "services/test_project_1/Dockerfile").write_text(
        f"FROM alpine:3.24\nARG CONTENT_VERSION={literal}\n{tail}", encoding="utf-8"
    )


def seed_image_on_trunk(git, repo, literal: str, key: str | None = None) -> None:
    """Commit an image (and optionally the domain key) on the trunk."""
    dockerfile(repo, literal)
    if key is not None:
        (repo / "env.yml").write_text(
            f"version: v1.2.3\ndomains:\n  test_project_1: {key}\n", encoding="utf-8"
        )
    git("add", "-A", cwd=repo)
    git("commit", "-m", "seed the image", cwd=repo)
    git("push", "-q", "origin", "master", cwd=repo)


def test_adoption_seed_is_the_anchor_and_stays_it(repo, git):
    seed_image_on_trunk(git, repo, "3.1.7-1")  # the trunk carries NO domain key
    git("checkout", "-b", "feature/adopt", cwd=repo)
    (repo / "env.yml").write_text(
        "version: v1.2.3\ndomains:\n  test_project_1: 3.1.7-1\n", encoding="utf-8"
    )
    dockerfile(repo, "3.1.7-1", "RUN apk add curl\n")  # a real change
    git("add", "-A", cwd=repo)
    cfg = AppConfig(domains=[image_domain()])
    first = run_hook(cfg, repo=repo)
    (domain,) = first.domains
    assert domain.selected_by == "paths"  # the RUN line is work
    assert domain.version is None and str(domain.base) == "3.1.7-1"
    assert "test_project_1: 3.1.7-1" in (repo / "env.yml").read_text(encoding="utf-8")
    # the same index, the hook again: nothing moves (it used to be -2, then -3)
    second = run_hook(cfg, repo=repo)
    assert second.domains[0].version is None
    assert "test_project_1: 3.1.7-1" in (repo / "env.yml").read_text(encoding="utf-8")


def test_adoption_merge_request_passes_the_gate(repo, git):
    seed_image_on_trunk(git, repo, "3.1.7-1", key=None)  # the trunk carries no key
    # the config lands AFTER the seed: the seed's `git add -A` would take it
    (repo / ".version-hook.yml").write_text(ADOPTION_CONFIG, encoding="utf-8")
    git("add", ".version-hook.yml", cwd=repo)
    git("commit", "-m", "adopt domains", cwd=repo)
    git("push", "-q", "origin", "master", cwd=repo)
    git("checkout", "-b", "feature/adopt", cwd=repo)
    (repo / "env.yml").write_text(
        "version: v1.2.3\ndomains:\n  test_project_1: 3.1.7-9\n", encoding="utf-8"
    )
    dockerfile(repo, "3.1.7-1", "RUN apk add curl\n")
    git("add", "-A", cwd=repo)
    # the pre-commit hook on the adoption commit — reading the SAME config
    # file the gate will read (run_hook takes an object; it does not load)
    run_hook(load_config(None, repo_root=repo), repo=repo)
    git("commit", "-qm", "adoption", cwd=repo)
    git("push", "-q", "origin", "feature/adopt", cwd=repo)
    # the CI job's staging: HEAD := the target, the index := the branch
    git("fetch", "-q", "origin", cwd=repo)
    git("reset", "-q", "--soft", "origin/master", cwd=repo)
    proc = _check(repo, "--no-fetch", "--branch", "feature/adopt")
    assert proc.returncode == 0, proc.stderr


def test_format_change_of_the_mirror_line_is_not_work(repo, git):
    seed_image_on_trunk(git, repo, "3.1.7", key="3.1.7-1")  # the domain IS adopted
    git("checkout", "-b", "feature/reformat", cwd=repo)
    # only the tag FORMAT of the mirror line changes; its value equals the anchor
    dockerfile(repo, "3.1.7-1")
    git("add", "services/test_project_1/Dockerfile", cwd=repo)
    result = run_hook(AppConfig(domains=[image_domain()]), repo=repo)
    assert result.domains == []  # the version line under another format


def test_format_migration_declares_itself(repo, git):
    # the trunk speaks the OLD format; this branch moves it to the new one —
    # the key AND the mirror, edited by hand in the same commit
    (repo / "env.yml").write_text(
        "version: v1.2.3\ndomains:\n  test_project_1: 3.1.7\n", encoding="utf-8"
    )
    seed_image_on_trunk(git, repo, "3.1.7")
    git("checkout", "-b", "feature/migrate", cwd=repo)
    (repo / "env.yml").write_text(
        "version: v1.2.3\ndomains:\n  test_project_1: 3.1.7-1\n", encoding="utf-8"
    )
    dockerfile(repo, "3.1.7-1", "RUN apk add curl\n")
    git("add", "-A", cwd=repo)
    (domain,) = run_hook(AppConfig(domains=[image_domain()]), repo=repo).domains
    assert domain.version is None and str(domain.base) == "3.1.7-1"


def test_migration_key_only_does_not_select_the_domain(repo, git):
    # the first step a human takes: move the key, stage it alone. Nothing of
    # the domain changed, so the domain is not selected and the unreadable
    # mirror is never touched — the commit goes through (decided with the
    # owner: the hook does not rewrite a mirror it cannot read).
    (repo / "env.yml").write_text(
        "version: v1.2.3\ndomains:\n  test_project_1: 3.1.7\n", encoding="utf-8"
    )
    seed_image_on_trunk(git, repo, "3.1.7")
    git("checkout", "-b", "feature/migrate", cwd=repo)
    (repo / "env.yml").write_text(
        "version: v1.2.3\ndomains:\n  test_project_1: 3.1.7-1\n", encoding="utf-8"
    )
    git("add", "env.yml", cwd=repo)
    result = run_hook(AppConfig(domains=[image_domain()]), repo=repo)
    assert result.domains == []  # env.yml is hook-written: not work


def test_migration_with_the_mirror_left_old_and_a_real_change_blocks(repo, git):
    # the same branch now carries a REAL change of the image: the domain is
    # selected, its declaration syncs the mirrors — and the mirror still
    # speaks the old format, which the regex cannot read. That stays a LOUD
    # block (rot must be loud); the recipe: move the key and the mirror in
    # the same commit (test_format_migration_declares_itself).
    (repo / "env.yml").write_text(
        "version: v1.2.3\ndomains:\n  test_project_1: 3.1.7\n", encoding="utf-8"
    )
    seed_image_on_trunk(git, repo, "3.1.7")
    git("checkout", "-b", "feature/migrate", cwd=repo)
    (repo / "env.yml").write_text(
        "version: v1.2.3\ndomains:\n  test_project_1: 3.1.7-1\n", encoding="utf-8"
    )
    dockerfile(repo, "3.1.7", "RUN apk add curl\n")  # the mirror line is UNTOUCHED
    git("add", "-A", cwd=repo)
    with pytest.raises(HookError, match="no match for version_files regex"):
        run_hook(AppConfig(domains=[image_domain()]), repo=repo)


def test_unreadable_on_the_target_and_absent_in_the_tree_still_blocks(repo, git):
    # the trunk's value does not parse under the declared format and the
    # tree carries NO value at all: nothing anchors the domain — rot stays loud
    seed_image_on_trunk(git, repo, "3.1.7-1", key="not-a-version")
    git("checkout", "-b", "feature/rot", cwd=repo)
    (repo / "env.yml").write_text("version: v1.2.3\n", encoding="utf-8")  # key removed
    dockerfile(repo, "3.1.7-1", "RUN apk add curl\n")
    git("add", "-A", cwd=repo)
    with pytest.raises(HookError, match="cannot read the base"):
        run_hook(AppConfig(domains=[image_domain()]), repo=repo)


def test_unreadable_in_the_tree_still_blocks(repo, git):
    # the value that does not parse is in the working tree itself — the
    # existing source-of-truth read reports it, before any adoption logic
    seed_image_on_trunk(git, repo, "3.1.7-1", key="not-a-version")
    git("checkout", "-b", "feature/rot", cwd=repo)
    dockerfile(repo, "3.1.7-1", "RUN apk add curl\n")
    git("add", "services/test_project_1/Dockerfile", cwd=repo)
    with pytest.raises(HookError, match="cannot read its source of truth"):
        run_hook(AppConfig(domains=[image_domain()]), repo=repo)


# core/16 — a DECLARED rollback (issue #108, matrix cases 39–42). A domain
# wrapping a third-party version (<upstream>-<revision>) declares
# `rollback: true`; then a value staged by hand in its source of truth IS
# the truth — above OR below the target. Without the flag nothing changes.
# the on-disk config of a rollback domain: the adoption shape plus the flag
# and the branch_flow of the issue (fix/ branches keep the PRODUCT untouched)
ROLLBACK_CONFIG = ADOPTION_CONFIG.replace(
    "domains:\n",
    "branch_flow:\n"
    "  - name: main\n"
    "    regex: '^(master|main)$'\n"
    "    protected: true\n"
    "    policy: keep\n"
    "  - name: tech\n"
    "    regex: '^fix/.+'\n"
    "    target: main\n"
    "    policy: ignore\n"
    "domains:\n",
    1,
).replace("    bump: revision\n", "    rollback: true\n    bump: revision\n", 1)


def rollback_domain(match: str | None = None, **overrides) -> DomainConfig:
    """A domain wrapping a third-party version that DECLARES rollback
    (pass rollback=False for the same domain WITHOUT the flag)."""
    return DomainConfig(
        **{
            "name": "test_project_1",
            "match": match,
            "bump": "revision",
            "triggers": [
                TriggerConfig(paths=[r"^services/test_project_1/"], bump="revision")
            ],
            "version_files": [
                VersionFileConfig(
                    file="env.yml", key=TP1_KEY, parse_regex=UPSTREAM_REVISION
                ),
                VersionFileConfig(
                    path="services/test_project_1/Dockerfile", regex=ARG_REGEX
                ),
            ],
            "rollback": True,
            **overrides,
        }
    )


def fix_ignore_flow() -> list:
    # the issue's shape: fix/ branches keep the PRODUCT untouched
    return [
        BranchClass(name="master", regex=r"^master$", protected=True, policy="keep"),
        BranchClass(name="tech", regex=r"^fix/.+", target="master", policy="ignore"),
    ]


def image_state(repo) -> tuple:
    dockerfile_text = (repo / "services/test_project_1/Dockerfile").read_text(encoding="utf-8")
    key = next(
        line for line in (repo / "env.yml").read_text(encoding="utf-8").splitlines()
        if "test_project_1" in line
    )
    content = next(
        line for line in dockerfile_text.splitlines() if line.startswith("ARG CONTENT_VERSION=")
    )
    return key.split(":", 1)[1].strip().strip('"'), content.split("=", 1)[1]


def test_declared_rollback_keeps_a_hand_set_lower_value(repo, git):
    seed_image_on_trunk(git, repo, "3.1.7-2", key="3.1.7-2")  # the target: 3.1.7-2
    git("checkout", "-b", "fix/rollback", cwd=repo)
    # an upstream rollback by hand: the key AND the mirror move DOWN together
    (repo / "env.yml").write_text(
        "version: v1.2.3\ndomains:\n  test_project_1: 3.1.6-1\n", encoding="utf-8"
    )
    dockerfile(repo, "3.1.6-1", "RUN apk add curl\n")
    git("add", "-A", cwd=repo)
    domain = rollback_domain()
    result = run_hook(
        AppConfig(branch_flow=fix_ignore_flow(), domains=[domain]), repo=repo
    )
    (one,) = result.domains
    assert one.version is None  # the hand value is the truth: nothing to bump
    assert image_state(repo) == ("3.1.6-1", "3.1.6-1")  # source and mirror agree
    assert str(one.base) == "3.1.7-2"  # the target still carries the higher value


def test_declared_rollback_is_stable_over_the_same_index_and_the_gate(repo, git):
    seed_image_on_trunk(git, repo, "3.1.7-2", key="3.1.7-2")
    (repo / ".version-hook.yml").write_text(ROLLBACK_CONFIG, encoding="utf-8")
    git("add", ".version-hook.yml", cwd=repo)
    git("commit", "-m", "declare rollback", cwd=repo)
    git("push", "-q", "origin", "master", cwd=repo)
    git("checkout", "-b", "fix/rollback", cwd=repo)
    (repo / "env.yml").write_text(
        "version: v1.2.3\ndomains:\n  test_project_1: 3.1.6-1\n", encoding="utf-8"
    )
    dockerfile(repo, "3.1.6-1", "RUN apk add curl\n")
    git("add", "-A", cwd=repo)
    cfg = load_config(None, repo_root=repo)
    for _ in range(2):  # the hook, then the hook again over the same index
        (one,) = run_hook(cfg, repo=repo).domains
        assert one.version is None
        assert image_state(repo) == ("3.1.6-1", "3.1.6-1")
    git("commit", "-qm", "rollback", cwd=repo)
    git("push", "-q", "origin", "fix/rollback", cwd=repo)
    git("fetch", "-q", "origin", cwd=repo)
    git("reset", "-q", "--soft", "origin/master", cwd=repo)  # the CI job's staging
    proc = _check(repo, "--no-fetch", "--branch", "fix/rollback")
    assert proc.returncode == 0, proc.stderr


def test_rollback_flag_selects_the_domain_and_syncs_the_mirrors(repo, git):
    # issue case 2: the key alone is edited by hand, nothing else touched —
    # the mirrors used to stay stale with the gate GREEN
    seed_image_on_trunk(git, repo, "3.1.7-2", key="3.1.7-2")
    git("checkout", "-b", "fix/hand-only", cwd=repo)
    (repo / "env.yml").write_text(
        "version: v1.2.3\ndomains:\n  test_project_1: 3.1.7-5\n", encoding="utf-8"
    )
    git("add", "env.yml", cwd=repo)
    domain = rollback_domain()
    result = run_hook(
        AppConfig(branch_flow=fix_ignore_flow(), domains=[domain]), repo=repo
    )
    (one,) = result.domains  # selected by the hand-set source alone
    assert one.version is None
    assert image_state(repo) == ("3.1.7-5", "3.1.7-5")  # the mirror followed


def test_without_the_flag_a_hand_set_lower_value_is_still_refused(repo, git):
    # matrix case 7 stands: the flag is the ONLY way a domain moves backwards
    seed_image_on_trunk(git, repo, "3.1.7-2", key="3.1.7-2")
    git("checkout", "-b", "fix/rollback", cwd=repo)
    (repo / "env.yml").write_text(
        "version: v1.2.3\ndomains:\n  test_project_1: 3.1.6-1\n", encoding="utf-8"
    )
    dockerfile(repo, "3.1.6-1", "RUN apk add curl\n")
    git("add", "-A", cwd=repo)
    domain = rollback_domain(rollback=False)
    (one,) = run_hook(
        AppConfig(branch_flow=fix_ignore_flow(), domains=[domain]), repo=repo
    ).domains
    assert str(one.version) == "3.1.7-3"  # the computed bump wins, as before
    assert image_state(repo) == ("3.1.7-3", "3.1.7-3")


def test_check_names_the_mirror_value_in_the_mirrors_only_case(repo, git):
    # issue case 3: the gate used to name the TARGET's value (3.1.7-2)
    seed_image_on_trunk(git, repo, "3.1.7-2", key="3.1.7-2")
    (repo / ".version-hook.yml").write_text(ROLLBACK_CONFIG, encoding="utf-8")
    git("add", ".version-hook.yml", cwd=repo)
    git("commit", "-m", "declare rollback", cwd=repo)
    git("push", "-q", "origin", "master", cwd=repo)
    git("checkout", "-b", "fix/upstream-mirror", cwd=repo)
    (repo / "env.yml").write_text(
        "version: v1.2.3\ndomains:\n  test_project_1: 3.1.8-1\n", encoding="utf-8"
    )
    dockerfile(repo, "3.1.7-2", "RUN apk add curl\n")  # the mirror line left stale
    git("add", "-A", cwd=repo)
    proc = _check(repo, "--no-fetch", "--branch", "fix/upstream-mirror")
    assert proc.returncode == 1
    assert "domain test_project_1 must be 3.1.8-1" in proc.stderr
    assert "3.1.7-2" not in proc.stderr


def test_rollback_must_be_boolean(tmp_path):
    (tmp_path / ".version-hook.yml").write_text(
        "version:\n"
        "  file: env.yml\n"
        "  key: version\n"
        "domains:\n"
        "  - name: test_project_1\n"
        "    match: test_project_1\n"
        "    rollback: 'yes'\n"
        "    version_files:\n"
        f"      - file: env.yml\n        key: {TP1_KEY}\n",
        encoding="utf-8",
    )
    with pytest.raises(ConfigError, match="rollback must be a boolean"):
        load_config(None, repo_root=tmp_path)
