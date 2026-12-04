"""The unified voohook.yml: one file carries the whole setup (additive).

Precedence (version domain): the legacy version-hook.* names keep winning;
voohook.yml is the last candidate before the built-in defaults — existing
repositories see no change until they adopt it. A string `version:` value
means the master version lives in the config file itself; a mapping stays
the section form (file/key/parse_regex, master wherever it points).
"""

from __future__ import annotations

import logging

import pytest
import yaml

from voohook.version import load_config, run_hook
from voohook.version.config import ConfigError


def write(path, text):
    path.write_text(text, encoding="utf-8")


def unified_flow():
    return (
        "branch_flow:\n"
        "  - name: main\n"
        "    regex: '^(master|main)$'\n"
        "    protected: true\n"
        "    policy: keep\n"
        "  - name: feature\n"
        "    regex: '^feat(ure)?'\n"
        "    target: main\n"
        "    policy: increment\n"
        "    bump: minor\n"
    )


def test_string_version_makes_voohook_yml_the_master(repo, git):
    (repo / "env.yml").unlink()
    write(repo / "voohook.yml", f"version: v1.2.3\n{unified_flow()}")
    git("add", "-A", cwd=repo)
    git("commit", "-m", "switch to the unified config", cwd=repo)
    git("push", "-q", "origin", "master", cwd=repo)

    git("checkout", "-b", "feature/x", cwd=repo)
    (repo / "src.txt").write_text("change\n", encoding="utf-8")
    git("add", "src.txt", cwd=repo)

    cfg = load_config(None, repo)
    assert cfg.source.name == "voohook.yml"
    assert cfg.version.file == "voohook.yml"

    result = run_hook(cfg, repo=repo)
    assert result.changed
    # minor bump off v1.2.3 with reset_lower_parts=false: the patch carries
    # over (the README quick-start shows exactly this: v1.2.3 -> v1.3.3)
    assert yaml.safe_load((repo / "voohook.yml").read_text())["version"] == "v1.3.3"


def test_legacy_version_hook_wins_over_voohook_yml(repo):
    write(repo / "version-hook.yml", "git:\n  fetch: false\n")
    write(repo / "voohook.yml", "version: v9.9.9\n")
    cfg = load_config(None, repo)
    assert cfg.source.name == "version-hook.yml"
    assert cfg.version.file == "env.yml"  # section-less legacy: the default master


def test_section_version_in_voohook_yml_keeps_the_pointed_master(repo):
    write(repo / "voohook.yml", "version:\n  file: env.yml\n  key: version\n")
    cfg = load_config(None, repo)
    assert cfg.version.file == "env.yml"


def test_submodule_sections_are_foreign_but_allowed(repo):
    write(
        repo / "voohook.yml",
        "version: v1.2.3\nsubmodules: []\nsubmodule_hook:\n  remote: upstream\n",
    )
    cfg = load_config(None, repo)  # must not raise "unknown section"
    assert cfg.source.name == "voohook.yml"


def test_empty_string_version_rejected(repo):
    write(repo / "voohook.yml", "version: ''\n")
    with pytest.raises(ConfigError):
        load_config(None, repo)


def test_shadowed_unified_config_warns(repo, caplog):
    # voohook.yml carries version keys, but the legacy name wins: say so
    write(repo / "version-hook.yml", "git:\n  fetch: false\n")
    write(repo / "voohook.yml", "version: v9.9.9\n")
    with caplog.at_level(logging.WARNING, logger="voohook"):
        cfg = load_config(None, repo)
    assert cfg.source.name == "version-hook.yml"
    assert any("has priority" in record.message for record in caplog.records)


def test_unified_without_version_keys_does_not_warn(repo, caplog):
    # a voohook.yml adopted for pins next to a legacy version config is a
    # legitimate split, not a shadow
    write(repo / "version-hook.yml", "git:\n  fetch: false\n")
    write(repo / "voohook.yml", "submodules: []\n")
    with caplog.at_level(logging.WARNING, logger="voohook"):
        load_config(None, repo)
    assert not any("priority" in record.message for record in caplog.records)


def test_effective_source_reported_in_verbose(repo, caplog):
    with caplog.at_level(logging.DEBUG, logger="voohook"):
        load_config(None, repo)
    assert any(
        "version domain config: built-in defaults" in record.message
        for record in caplog.records
    )
