"""The unified voohook.yml as the submodule domain's fallback source.

Precedence: env.yml keeps winning when both exist (a voohook.yml adopted
for the version domain must not silence existing pins); voohook.yml is
read only when there is no env.yml. Foreign sections (version,
branch_flow, …) are deliberately ignored — see parse_config.
"""

from __future__ import annotations

import logging
import shutil

from voohook.submodule import load_config


def test_env_yml_wins_when_both_exist(repo):
    (repo.work / "voohook.yml").write_text(
        "version: v9.9.9\nsubmodules: []\n", encoding="utf-8"
    )
    cfg = load_config(None, repo.work)
    assert cfg is not None
    assert cfg.source.name == "env.yml"
    assert cfg.submodules  # the pins from env.yml, not the empty voohook.yml


def test_pins_read_from_voohook_yml_without_env(repo):
    shutil.move(str(repo.work / "env.yml"), str(repo.work / "voohook.yml"))
    cfg = load_config(None, repo.work)
    assert cfg is not None
    assert cfg.source.name == "voohook.yml"
    assert cfg.submodules


def test_voohook_yml_without_pins_pins_nothing(repo):
    (repo.work / "env.yml").unlink()
    (repo.work / "voohook.yml").write_text(
        "version: v1.2.3\nbranch_flow: []\n", encoding="utf-8"
    )
    # branch_flow: [] is foreign data for this domain — ignored, not rejected
    cfg = load_config(None, repo.work)
    assert cfg is not None
    assert cfg.source.name == "voohook.yml"
    assert cfg.submodules == []


def test_shadowed_unified_pins_warn(repo, caplog):
    # voohook.yml carries pins, but env.yml wins: say so
    (repo.work / "voohook.yml").write_text(
        "submodules: []\n", encoding="utf-8"
    )
    with caplog.at_level(logging.WARNING, logger="voohook"):
        cfg = load_config(None, repo.work)
    assert cfg.source.name == "env.yml"
    assert any("has priority" in record.message for record in caplog.records)


def test_unified_without_pins_does_not_warn(repo, caplog):
    (repo.work / "voohook.yml").write_text(
        "version: v1.2.3\n", encoding="utf-8"
    )
    with caplog.at_level(logging.WARNING, logger="voohook"):
        load_config(None, repo.work)
    assert not any("priority" in record.message for record in caplog.records)


def test_effective_pins_source_reported(repo, caplog):
    with caplog.at_level(logging.DEBUG, logger="voohook"):
        load_config(None, repo.work)
    assert any(
        "submodule domain config: env.yml" in record.message
        for record in caplog.records
    )
