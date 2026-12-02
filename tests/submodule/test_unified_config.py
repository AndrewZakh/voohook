"""The unified voohook.yml as the submodule domain's fallback source.

Precedence: env.yml keeps winning when both exist (a voohook.yml adopted
for the version domain must not silence existing pins); voohook.yml is
read only when there is no env.yml. Foreign sections (version,
branch_flow, …) are deliberately ignored — see parse_config.
"""

from __future__ import annotations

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
