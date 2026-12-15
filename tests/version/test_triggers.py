"""D2b — path triggers: staged-file classification, slug∪path selection,
the passenger semantics, the audits (docs/version-domains.md, cases 14–21)."""

from __future__ import annotations

import logging

import pytest

from voohook.version import AppConfig, run_hook
from voohook.version.config import (
    BranchClass,
    ConfigError,
    DomainConfig,
    TriggerConfig,
    VersionFileConfig,
    load_config,
)

from .test_hook import read_version, staged_files

TP1_KEY = "domains.tp1"
TP2_KEY = "domains.tp2"


def trigger_domain(name: str, match: str, key: str, *triggers) -> DomainConfig:
    return DomainConfig(
        name=name,
        match=match,
        triggers=list(triggers),
        version_files=[VersionFileConfig(file="env.yml", key=key)],
    )


# the standard shape: tests carved out first, the directory catch-all second
CARVE_TESTS = TriggerConfig(paths=[r"^services/tp1/(.*/)?tests/"], bump="ignore")
CATCH_ALL = TriggerConfig(paths=[r"^services/tp1/"], bump="inherited")


def seed_master(git, repo) -> None:
    (repo / "env.yml").write_text(
        "version: v1.2.3\ndomains:\n  tp1: v1.0.0\n  tp2: v2.0.0\n", encoding="utf-8"
    )
    git("add", "env.yml", cwd=repo)
    git("commit", "-m", "seed domain keys", cwd=repo)
    git("push", "-q", "origin", "master", cwd=repo)


def stage(git, repo, *paths: str) -> None:
    for path in paths:
        full = repo / path
        full.parent.mkdir(parents=True, exist_ok=True)
        full.write_text("# work\n", encoding="utf-8")
        git("add", path, cwd=repo)


def test_no_triggers_stays_slug_only(repo, git):
    seed_master(git, repo)
    git("checkout", "-b", "feature/login", cwd=repo)
    stage(git, repo, "services/tp1/app.py")
    result = run_hook(
        AppConfig(domains=[trigger_domain("tp1", "tp1", TP1_KEY)]), repo=repo
    )
    assert result.domains == []  # no slug, no triggers: the file does not select
    assert read_version(repo) == "v1.3.3"


def test_path_selects_without_slug(repo, git):
    seed_master(git, repo)
    git("checkout", "-b", "feature/login", cwd=repo)
    stage(git, repo, "services/tp1/app.py")
    domain = trigger_domain("tp1", "tp1", TP1_KEY, CARVE_TESTS, CATCH_ALL)
    result = run_hook(AppConfig(domains=[domain]), repo=repo)
    (one,) = result.domains
    assert one.selected_by == "paths"
    assert str(one.version) == "v1.1.0"  # inherited: the feature class's minor
    assert "tp1: v1.1.0" in (repo / "env.yml").read_text(encoding="utf-8")


def test_slug_names_one_path_carries_the_passenger(repo, git):
    seed_master(git, repo)
    git("checkout", "-b", "feature/tp1-tooling", cwd=repo)
    stage(git, repo, "services/tp1/app.py", "services/tp2/app.py")
    tp1 = trigger_domain("tp1", "tp1", TP1_KEY, CARVE_TESTS, CATCH_ALL)
    tp2 = trigger_domain(
        "tp2",
        "tp2",
        TP2_KEY,
        TriggerConfig(paths=[r"^services/tp2/(.*/)?tests/"], bump="ignore"),
        TriggerConfig(paths=[r"^services/tp2/"], bump="inherited"),
    )
    result = run_hook(AppConfig(domains=[tp1, tp2]), repo=repo)
    by_name = {domain.name: domain for domain in result.domains}
    assert by_name["tp1"].selected_by == "both"  # named AND touched — both channels
    assert by_name["tp2"].selected_by == "paths"  # the unnamed passenger
    assert str(by_name["tp1"].version) == "v1.1.0"
    assert str(by_name["tp2"].version) == "v2.1.0"
    staged = staged_files(git, repo)
    assert "env.yml" in staged  # the domain write rides the commit


def test_tests_only_diff_selects_no_domain(repo, git):
    seed_master(git, repo)
    git("checkout", "-b", "feature/login", cwd=repo)
    stage(git, repo, "services/tp1/tests/test_app.py")
    domain = trigger_domain("tp1", "tp1", TP1_KEY, CARVE_TESTS, CATCH_ALL)
    result = run_hook(AppConfig(domains=[domain]), repo=repo)
    assert result.domains == []
    assert read_version(repo) == "v1.3.3"  # the product per its class


def test_code_and_tests_staged_the_code_fires(repo, git):
    seed_master(git, repo)
    git("checkout", "-b", "feature/login", cwd=repo)
    stage(git, repo, "services/tp1/app.py", "services/tp1/tests/test_app.py")
    domain = trigger_domain("tp1", "tp1", TP1_KEY, CARVE_TESTS, CATCH_ALL)
    result = run_hook(AppConfig(domains=[domain]), repo=repo)
    (one,) = result.domains
    assert str(one.version) == "v1.1.0"


def test_explicit_patch_trigger_makes_passengers_patch(repo, git):
    seed_master(git, repo)
    git("checkout", "-b", "feature/login", cwd=repo)
    stage(git, repo, "services/tp1/app.py")
    domain = trigger_domain(
        "tp1",
        "tp1",
        TP1_KEY,
        TriggerConfig(paths=[r"^services/tp1/"], bump="patch"),
    )
    result = run_hook(AppConfig(domains=[domain]), repo=repo)
    (one,) = result.domains
    assert one.selected_by == "paths"
    assert str(one.version) == "v1.0.1"  # the config says what a path-bump means
    assert read_version(repo) == "v1.3.3"  # the product still takes the class bump


def test_convergence_ignores_triggers(repo, git):
    seed_master(git, repo)
    flow = [
        BranchClass(name="master", regex=r"^master$", protected=True, policy="keep"),
        BranchClass(
            name="integration",
            regex=r"^release-s\d+$",
            protected=True,
            policy="keep",
            target="master",
        ),
    ]
    git("checkout", "-b", "release-s3", cwd=repo)
    (repo / "env.yml").write_text(
        "version: v1.2.3\ndomains:\n  tp1: v0.9.0\n  tp2: v2.0.0\n",
        encoding="utf-8",
    )  # tp1 missed the train; its name carries no slug
    stage(git, repo, "unrelated.txt")
    domain = trigger_domain("tp1", "tp1", TP1_KEY, CARVE_TESTS, CATCH_ALL)
    result = run_hook(AppConfig(branch_flow=flow, domains=[domain]), repo=repo)
    (one,) = result.domains
    assert one.selected_by is None  # convergence is not selection-driven
    assert str(one.version) == "v1.0.0"  # the catch-up, whole manifest
    assert "tp1: v1.0.0" in (repo / "env.yml").read_text(encoding="utf-8")


def test_shadow_warning_at_load(tmp_path, caplog):
    (tmp_path / ".version-hook.yml").write_text(
        "version:\n"
        "  file: env.yml\n"
        "  key: version\n"
        "domains:\n"
        "  - name: tp1\n"
        "    match: tp1\n"
        "    triggers:\n"
        f"      - paths: ['{r'^services/tp1/'.rstrip('/')}']\n"
        f"      - paths: ['{r'^services/tp1/(.*/)?tests/'}']\n"
        "        bump: ignore\n"
        "    version_files:\n"
        f"      - file: env.yml\n        key: {TP1_KEY}\n",
        encoding="utf-8",
    )
    with caplog.at_level(logging.WARNING, logger="voohook"):
        load_config(None, repo_root=tmp_path)
    assert any("may swallow" in record.getMessage() for record in caplog.records)


def test_zero_match_audit_warns(repo, git, caplog):
    seed_master(git, repo)
    git("checkout", "-b", "feature/login", cwd=repo)
    stage(git, repo, "docs/note.md")
    domain = trigger_domain(
        "tp1", "tp1", TP1_KEY, TriggerConfig(paths=[r"^services/ghost/"], bump="patch")
    )
    with caplog.at_level(logging.WARNING, logger="voohook"):
        run_hook(AppConfig(domains=[domain]), repo=repo)
    assert any(
        "has the service moved" in record.getMessage() for record in caplog.records
    )


def test_staged_new_directory_is_not_moved(repo, git, caplog):
    seed_master(git, repo)
    git("checkout", "-b", "feature/login", cwd=repo)
    stage(git, repo, "services/tp1/app.py")  # the whole directory is new
    domain = trigger_domain("tp1", "tp1", TP1_KEY, CARVE_TESTS, CATCH_ALL)
    with caplog.at_level(logging.WARNING, logger="voohook"):
        run_hook(AppConfig(domains=[domain]), repo=repo)
    assert not any(
        "has the service moved" in record.getMessage() for record in caplog.records
    )


# --- validation (exit 2, the option named) ---


def test_all_ignore_triggers_rejected(tmp_path):
    (tmp_path / ".version-hook.yml").write_text(
        "version:\n"
        "  file: env.yml\n"
        "  key: version\n"
        "domains:\n"
        "  - name: tp1\n"
        "    match: tp1\n"
        "    triggers:\n"
        f"      - paths: ['{r'^services/tp1/'}']\n"
        "        bump: ignore\n"
        "    version_files:\n"
        f"      - file: env.yml\n        key: {TP1_KEY}\n",
        encoding="utf-8",
    )
    with pytest.raises(ConfigError, match="must be able to fire"):
        load_config(None, repo_root=tmp_path)


def test_trigger_foreign_bump_group_rejected(tmp_path):
    (tmp_path / ".version-hook.yml").write_text(
        "version:\n"
        "  file: env.yml\n"
        "  key: version\n"
        "domains:\n"
        "  - name: tp1\n"
        "    match: tp1\n"
        "    triggers:\n"
        f"      - paths: ['{r'^services/tp1/'}']\n"
        "        bump: build\n"
        "    version_files:\n"
        f"      - file: env.yml\n        key: {TP1_KEY}\n",
        encoding="utf-8",
    )
    with pytest.raises(ConfigError, match="no group named 'build'"):
        load_config(None, repo_root=tmp_path)


def test_empty_trigger_paths_rejected(tmp_path):
    (tmp_path / ".version-hook.yml").write_text(
        "version:\n"
        "  file: env.yml\n"
        "  key: version\n"
        "domains:\n"
        "  - name: tp1\n"
        "    match: tp1\n"
        "    triggers:\n"
        "      - bump: patch\n"
        "    version_files:\n"
        f"      - file: env.yml\n        key: {TP1_KEY}\n",
        encoding="utf-8",
    )
    with pytest.raises(ConfigError, match="at least one path regex"):
        load_config(None, repo_root=tmp_path)


# core/8 — hook-written artifacts are invisible to the classifier: the
# bump's output must not re-trigger its own domain (matrix cases 22–24)
TP1_MIRROR = VersionFileConfig(
    path="services/tp1/pyproject.toml",
    regex=r'^version = "v(?P<major>\d+)\.(?P<minor>\d+)\.(?P<patch>\d+)"$',
)


def mirror_domain(*triggers) -> DomainConfig:
    domain = trigger_domain("tp1", "tp1", TP1_KEY, *triggers)
    domain.version_files.append(TP1_MIRROR)
    return domain


def stage_mirror(git, repo) -> None:
    (repo / "services/tp1").mkdir(parents=True, exist_ok=True)
    (repo / "services/tp1/pyproject.toml").write_text(
        'version = "v1.0.0"\n', encoding="utf-8"
    )
    git("add", "services/tp1/pyproject.toml", cwd=repo)


def test_bump_only_commit_does_not_retrigger(repo, git):
    seed_master(git, repo)
    git("checkout", "-b", "feature/login", cwd=repo)
    stage_mirror(git, repo)  # the only staged file is the domain's mirror
    result = run_hook(
        AppConfig(domains=[mirror_domain(CARVE_TESTS, CATCH_ALL)]), repo=repo
    )
    assert result.domains == []  # mirrors alone are not service work
    assert read_version(repo) == "v1.3.3"  # the product still bumps
    assert "tp1: v1.0.0" in (repo / "env.yml").read_text(encoding="utf-8")


def test_code_fires_despite_a_staged_mirror(repo, git):
    seed_master(git, repo)
    git("checkout", "-b", "feature/login", cwd=repo)
    stage_mirror(git, repo)
    stage(git, repo, "services/tp1/app.py")
    result = run_hook(
        AppConfig(domains=[mirror_domain(CARVE_TESTS, CATCH_ALL)]), repo=repo
    )
    (one,) = result.domains
    assert one.selected_by == "paths"  # app.py fired, the mirror did not
    assert str(one.version) == "v1.1.0"
    assert (
        'version = "v1.1.0"'
        in (repo / "services/tp1/pyproject.toml").read_text(encoding="utf-8")
    )


def test_slug_selects_even_when_only_mirrors_are_staged(repo, git):
    seed_master(git, repo)
    git("checkout", "-b", "feature/tp1_policy", cwd=repo)
    stage_mirror(git, repo)
    result = run_hook(
        AppConfig(domains=[mirror_domain(CARVE_TESTS, CATCH_ALL)]), repo=repo
    )
    (one,) = result.domains
    assert one.selected_by == "slug"  # the name is the intent channel
    assert str(one.version) == "v1.1.0"


# core/10 — path-only domains: match omitted, triggers declared; the name
# is blind, the staged paths are the whole truth (matrix cases 25–26)
def test_path_only_domain_fires_by_paths(repo, git):
    seed_master(git, repo)
    git("checkout", "-b", "feature/login", cwd=repo)
    stage(git, repo, "services/tp1/app.py")
    domain = trigger_domain("tp1", None, TP1_KEY, CARVE_TESTS, CATCH_ALL)
    result = run_hook(AppConfig(domains=[domain]), repo=repo)
    (one,) = result.domains
    assert one.selected_by == "paths"
    assert str(one.version) == "v1.1.0"


def test_path_only_domain_is_blind_to_the_branch_name(repo, git):
    seed_master(git, repo)
    git("checkout", "-b", "feature/tp1-and-tp1-nuitka-refactor", cwd=repo)
    stage(git, repo, "services/other/app.py")  # the sibling-collision shape
    domain = trigger_domain("tp1", None, TP1_KEY, CARVE_TESTS, CATCH_ALL)
    result = run_hook(AppConfig(domains=[domain]), repo=repo)
    assert result.domains == []  # the name said tp1; the paths said nothing


def test_neither_match_nor_triggers_rejected(tmp_path):
    (tmp_path / ".version-hook.yml").write_text(
        "version:\n"
        "  file: env.yml\n"
        "  key: version\n"
        "domains:\n"
        "  - name: tp1\n"
        "    version_files:\n"
        f"      - file: env.yml\n        key: {TP1_KEY}\n",
        encoding="utf-8",
    )
    with pytest.raises(ConfigError, match="neither match nor triggers"):
        load_config(None, repo_root=tmp_path)


# core/11 — ignore-class branches: an explicit trigger effect still bumps
# (the product stays untouched), and a hand bump never reverts
# (matrix cases 27–29)
def ignore_flow():
    return [
        BranchClass(name="master", regex=r"^master$", protected=True, policy="keep"),
        BranchClass(
            name="tech",
            regex=r"^(fix|tech)[-_/.]",
            target="master",
            policy="ignore",
        ),
    ]


def test_explicit_trigger_fires_on_ignore_class(repo, git):
    seed_master(git, repo)
    git("checkout", "-b", "fix/security-hardening", cwd=repo)  # no slug: paths only
    stage(git, repo, "services/tp1/app.py")
    domain = trigger_domain(
        "tp1", "tp1", TP1_KEY, TriggerConfig(paths=[r"^services/tp1/"], bump="patch")
    )
    result = run_hook(AppConfig(branch_flow=ignore_flow(), domains=[domain]), repo=repo)
    (one,) = result.domains
    assert str(one.version) == "v1.0.1"  # the explicit effect: patch
    assert one.selected_by == "paths"
    assert read_version(repo) == "v1.2.3"  # the product stays untouched


def test_inherited_trigger_on_ignore_class_stays_silent(repo, git):
    seed_master(git, repo)
    git("checkout", "-b", "fix/tp1-cleanup", cwd=repo)
    stage(git, repo, "services/tp1/app.py")
    domain = trigger_domain("tp1", "tp1", TP1_KEY, CATCH_ALL)
    result = run_hook(AppConfig(branch_flow=ignore_flow(), domains=[domain]), repo=repo)
    assert result.domains == []  # inherited has no class kind to take here
    assert read_version(repo) == "v1.2.3"


def test_hand_bump_survives_on_ignore_class(repo, git):
    seed_master(git, repo)
    git("checkout", "-b", "fix/security-hardening", cwd=repo)
    # a hand bump ahead (the D3 hand-edit channel), the master staged alone
    (repo / "env.yml").write_text(
        "version: v1.2.3\ndomains:\n  tp1: v9.9.9\n  tp2: v2.0.0\n", encoding="utf-8"
    )
    git("add", "env.yml", cwd=repo)
    domain = trigger_domain(
        "tp1", "tp1", TP1_KEY, TriggerConfig(paths=[r"^services/tp1/"], bump="patch")
    )
    result = run_hook(AppConfig(branch_flow=ignore_flow(), domains=[domain]), repo=repo)
    assert result.domains == []  # the master is hook-written: invisible
    assert "tp1: v9.9.9" in (repo / "env.yml").read_text(encoding="utf-8")
    assert read_version(repo) == "v1.2.3"


# core/12 — span-aware invisibility: a mirror file is hook-written only up
# to the lines the hook owns; a real change in it classifies (issue #83,
# matrix cases 30–31)
def seed_mirror_on_trunk(git, repo) -> None:
    (repo / "services/tp1").mkdir(parents=True, exist_ok=True)
    (repo / "services/tp1/pyproject.toml").write_text(
        'version = "v1.0.0"\n', encoding="utf-8"
    )
    git("add", "services/tp1/pyproject.toml", cwd=repo)
    git("commit", "-m", "seed the mirror on the trunk", cwd=repo)
    git("push", "-q", "origin", "master", cwd=repo)


def test_real_change_in_a_mirror_fires(repo, git):
    seed_master(git, repo)
    seed_mirror_on_trunk(git, repo)
    git("checkout", "-b", "feature/login", cwd=repo)
    mirror = repo / "services/tp1/pyproject.toml"
    mirror.write_text(
        'version = "v1.0.0"\n[project]\ndependencies = ["requests"]\n',
        encoding="utf-8",
    )
    git("add", "services/tp1/pyproject.toml", cwd=repo)
    result = run_hook(
        AppConfig(domains=[mirror_domain(CARVE_TESTS, CATCH_ALL)]), repo=repo
    )
    (one,) = result.domains
    assert one.selected_by == "paths"  # the dependency line is human work
    assert str(one.version) == "v1.1.0"


def test_version_only_edit_in_a_mirror_stays_invisible(repo, git):
    seed_master(git, repo)
    seed_mirror_on_trunk(git, repo)
    git("checkout", "-b", "feature/login", cwd=repo)
    mirror = repo / "services/tp1/pyproject.toml"
    mirror.write_text('version = "v1.4.2"\n', encoding="utf-8")  # hand catch-up
    git("add", "services/tp1/pyproject.toml", cwd=repo)
    result = run_hook(
        AppConfig(domains=[mirror_domain(CARVE_TESTS, CATCH_ALL)]), repo=repo
    )
    assert result.domains == []  # the version line alone is the hook's own
