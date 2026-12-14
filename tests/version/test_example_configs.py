"""examples/owlfood — the public proof stays loadable (owlfood feeds itself:
the example configs ride the same validator as every user config, and the
pipeline-check examples stay parseable YAML)."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from voohook.version.config import load_config

OWLFOOD = Path(__file__).resolve().parent.parent.parent / "examples" / "owlfood"

CONFIGS = [
    "voohook.yml",
    "configs/voohook.trunk-minimal.yml",
    "configs/voohook.gitflow-integration.yml",
]


@pytest.mark.parametrize("name", CONFIGS)
def test_example_config_loads(name):
    cfg = load_config(str(OWLFOOD / name), repo_root=OWLFOOD)
    assert cfg.domains, "every variant declares at least one domain"


@pytest.mark.parametrize(
    "name", ["ci/github-actions.yml", "ci/gitlab-ci.yml"]
)
def test_pipeline_check_example_parses(name):
    parsed = yaml.safe_load((OWLFOOD / name).read_text(encoding="utf-8"))
    assert parsed, f"{name} must parse as YAML"


def test_active_config_exercises_the_full_contract():
    cfg = load_config(str(OWLFOOD / "voohook.yml"), repo_root=OWLFOOD)
    names = {domain.name: domain for domain in cfg.domains}
    assert set(names) == {"test_project_1", "test_project_2", "test_project_3"}
    assert names["test_project_1"].triggers, "tp1 carries the passenger channel"
    assert not names["test_project_3"].triggers, "tp3 stays slug-only (D2)"
    assert (
        names["test_project_2"].version_files[0].file
        == "services/test_project_2/release.yml"
    ), "tp2 owns its truth"
    assert names["test_project_2"].product_neutral, "tp2 is the neutral emulator (D9)"
    assert not names["test_project_1"].product_neutral
    integration = next(c for c in cfg.branch_flow if c.name == "integration")
    assert integration.newest and integration.protected
