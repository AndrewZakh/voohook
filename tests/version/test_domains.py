"""The domain engine: slug selection, per-domain bump/catch-up,
first-mirror-is-source (docs/version-domains.md, the decided contract)."""

from __future__ import annotations

import json

import pytest

from voohook.version import AppConfig, HookError, run_hook
from voohook.version.config import (
    BranchClass,
    ConfigError,
    DomainConfig,
    VersionFileConfig,
    load_config,
)

# same dir as conftest/test_hook: pytest puts it on sys.path
from .test_hook import _check, _json_run, read_version, stage_change, staged_files

NO_V_REGEX = r"^(?P<major>\d+)\.(?P<minor>\d+)\.(?P<patch>\d+)$"
SERVICE_REGEX = '^version = "(?P<major>\\d+)\\.(?P<minor>\\d+)\\.(?P<patch>\\d+)"$'

CSV_KEY = "domains.csvsink"
POLLER_KEY = "domains.poller"


def csv_domain(match: str = "csvsink", **overrides) -> DomainConfig:
    entry = VersionFileConfig(file="env.yml", key=CSV_KEY)
    return DomainConfig(name="csvsink", match=match, version_files=[entry], **overrides)


def seed_master_domains(git, repo, csvsink: str = "v1.0.0", poller: str = "v2.0.0") -> None:
    (repo / "env.yml").write_text(
        f"version: v1.2.3\ndomains:\n  csvsink: {csvsink}\n  poller: {poller}\n",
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
    result = run_hook(AppConfig(domains=[csv_domain()]), repo=repo)
    assert result.domains == []
    assert read_version(repo) == "v1.3.3"
    assert "csvsink: v1.0.0" in (repo / "env.yml").read_text(encoding="utf-8")


def test_the_slug_selects_the_domain_and_both_levels_bump(repo, git):
    seed_master_domains(git, repo)
    git("checkout", "-b", "feature/tooling-2/csvsink_ingestion_policy", cwd=repo)
    stage_change(git, repo)
    result = run_hook(AppConfig(domains=[csv_domain()]), repo=repo)
    assert read_version(repo) == "v1.3.3"  # the product: its own rhythm (D1)
    (domain,) = result.domains
    assert domain.name == "csvsink"
    assert str(domain.version) == "v1.1.0"  # minor, inherited from the class (D4)
    assert "csvsink: v1.1.0" in (repo / "env.yml").read_text(encoding="utf-8")
    assert "env.yml" in staged_files(git, repo)


def test_two_slugs_bump_both_domains(repo, git):
    seed_master_domains(git, repo)
    poller = DomainConfig(
        name="poller",
        match="poller",
        version_files=[VersionFileConfig(file="env.yml", key=POLLER_KEY)],
    )
    git("checkout", "-b", "feature/csvsink-and-poller-refactor", cwd=repo)
    stage_change(git, repo)
    result = run_hook(AppConfig(domains=[csv_domain(), poller]), repo=repo)
    text = (repo / "env.yml").read_text(encoding="utf-8")
    assert "csvsink: v1.1.0" in text and "poller: v2.1.0" in text
    assert [d.name for d in result.domains] == ["csvsink", "poller"]


def test_domain_bump_override_beats_the_class(repo, git):
    seed_master_domains(git, repo)
    git("checkout", "-b", "feature/csvsink-churn", cwd=repo)
    stage_change(git, repo)
    result = run_hook(AppConfig(domains=[csv_domain(bump="patch")]), repo=repo)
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
        name="csvsink",
        match="csvsink",
        version_files=[
            VersionFileConfig(file="env.yml", key=CSV_KEY),
            VersionFileConfig(path="services/pyproject.toml", regex=SERVICE_REGEX),
        ],
    )
    git("checkout", "-b", "feature/csvsink-fix", cwd=repo)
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
    git("checkout", "-b", "feature/csvsink-work", cwd=repo)
    (repo / "env.yml").write_text(  # a human hand moved the local value ahead
        "version: v1.2.3\ndomains:\n  csvsink: v9.9.9\n  poller: v2.0.0\n",
        encoding="utf-8",
    )
    stage_change(git, repo)
    result = run_hook(AppConfig(domains=[csv_domain()]), repo=repo)
    (domain,) = result.domains
    assert domain.version is None  # computed v1.1.0 < the hand-set v9.9.9
    assert "csvsink: v9.9.9" in (repo / "env.yml").read_text(encoding="utf-8")


def test_adoption_uses_the_local_source_when_the_target_lacks_it(repo, git):
    # master carries no domain keys yet; the working tree declares one
    git("checkout", "-b", "feature/csvsink-first", cwd=repo)
    (repo / "env.yml").write_text(
        "version: v1.2.3\ndomains:\n  csvsink: v1.0.0\n", encoding="utf-8"
    )
    stage_change(git, repo)
    result = run_hook(AppConfig(domains=[csv_domain()]), repo=repo)
    (domain,) = result.domains
    assert str(domain.version) == "v1.1.0"


def test_missing_source_of_truth_blocks(repo, git):
    git("checkout", "-b", "feature/csvsink-void", cwd=repo)
    stage_change(git, repo)
    with pytest.raises(HookError, match="csvsink.*no value for its source of truth"):
        run_hook(AppConfig(domains=[csv_domain()]), repo=repo)


# --- the GitFlow corners (D5) ---


def test_hotfix_bumps_the_product_patch_and_the_domain_patch(repo, git):
    seed_master_domains(git, repo)
    git("checkout", "-b", "patch/csvsink-urgency", cwd=repo)  # the patch class
    stage_change(git, repo)
    result = run_hook(AppConfig(domains=[csv_domain()]), repo=repo)
    assert read_version(repo) == "v1.2.4"  # the product patch
    (domain,) = result.domains
    assert str(domain.version) == "v1.0.1"  # the domain patch


def test_domain_catches_up_on_the_integration_branch(repo, git):
    seed_master_domains(git, repo, csvsink="v1.1.0")  # the train left with v1.1.0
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
        "version: v1.2.3\ndomains:\n  csvsink: v1.0.0\n  poller: v2.0.0\n",
        encoding="utf-8",
    )  # this branch missed the csvsink train — and its name carries no slug
    stage_change(git, repo)
    result = run_hook(
        AppConfig(branch_flow=flow, domains=[csv_domain()]), repo=repo
    )
    (domain,) = result.domains  # convergence touches every declared domain
    assert domain.version is not None and str(domain.version) == "v1.1.0"  # catch-up
    assert "csvsink: v1.1.0" in (repo / "env.yml").read_text(encoding="utf-8")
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
        "  - name: csvsink\n"
        "    match: csvsink\n"
        "    version_files:\n"
        f"      - file: env.yml\n        key: {CSV_KEY}\n",
        encoding="utf-8",
    )
    proc = _check(repo, "--branch", "feature/csvsink-stale")
    assert proc.returncode == 1
    assert "domain csvsink must be v1.1.0" in proc.stderr


# --- --json domains[] (D8: data, not policy) ---


def write_domain_config(repo) -> None:
    (repo / ".version-hook.yml").write_text(
        "version:\n"
        "  file: env.yml\n"
        "  key: version\n"
        "domains:\n"
        "  - name: csvsink\n"
        "    match: csvsink\n"
        "    version_files:\n"
        f"      - file: env.yml\n        key: {CSV_KEY}\n",
        encoding="utf-8",
    )


def test_json_reports_domains(repo, git):
    seed_master_domains(git, repo)
    write_domain_config(repo)  # the CLI subprocess reads the file, not memory
    proc = _json_run(repo, "--dry-run", "--branch", "feature/tooling-2/csvsink_policy")
    assert proc.returncode == 0
    payload = json.loads(proc.stdout)
    assert payload["action"] == "would-update"
    assert payload["version"] == "v1.3.3"
    (domain,) = payload["domains"]
    assert domain["name"] == "csvsink"
    assert domain["current"] == "v1.0.0"
    assert domain["next"] == "v1.1.0"
    assert domain["base_version"] == "v1.0.0"
    assert domain["bump"] == "minor"
    assert domain["files"] == ["env.yml"]
    assert domain["would_change"] is True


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
    git("checkout", "-b", "feature/csvsink-stale", cwd=repo)
    (repo / "env.yml").write_text(
        "version: v1.3.3\ndomains:\n  csvsink: v1.0.0\n  poller: v2.0.0\n",
        encoding="utf-8",
    )
    proc = _json_run(repo, "--check", "--branch", "feature/csvsink-stale")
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
    write_domains_config(tmp_path, "  - name: csvsink\n    match: csvsink\n")
    with pytest.raises(ConfigError, match="source of truth"):
        load_config(None, repo_root=tmp_path)


def test_config_rejects_domain_master_collision(tmp_path):
    write_domains_config(
        tmp_path,
        "  - name: csvsink\n"
        "    match: csvsink\n"
        "    version_files:\n"
        "      - file: env.yml\n        key: version\n",
    )
    with pytest.raises(ConfigError, match="product master"):
        load_config(None, repo_root=tmp_path)


def test_config_rejects_duplicate_domain_names(tmp_path):
    write_domains_config(
        tmp_path,
        "  - name: csvsink\n    match: csvsink\n"
        "    version_files:\n      - file: env.yml\n        key: domains.csvsink\n"
        "  - name: csvsink\n    match: other\n"
        "    version_files:\n      - file: env.yml\n        key: domains.other\n",
    )
    with pytest.raises(ConfigError, match="duplicate domain names"):
        load_config(None, repo_root=tmp_path)


def test_config_rejects_foreign_bump_group(tmp_path):
    write_domains_config(
        tmp_path,
        "  - name: csvsink\n    match: csvsink\n    bump: build\n"
        "    version_files:\n      - file: env.yml\n        key: domains.csvsink\n",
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
        "  - name: csvsink\n    match: csvsink\n    bump: inherited\n"
        "    version_files:\n      - file: env.yml\n        key: domains.csvsink\n",
    )
    cfg = load_config(None, repo_root=tmp_path)
    assert cfg.domains[0].bump is None  # the explicit default == no override
