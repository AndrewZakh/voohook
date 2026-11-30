"""voohook.core.config — discovery, section loading, field validators."""

from dataclasses import dataclass, field
from pathlib import Path

import pytest

from voohook.core.config import (
    ConfigError,
    find_config,
    load_section,
    require_bool,
    require_non_empty_str,
    require_regex,
    validate_on_error,
)

ENV_VAR = "VOOHOOK_TEST_CONFIG"


@dataclass
class _Section:
    remote: str = "origin"
    fetch: bool = True
    items: list = field(default_factory=list)


def test_find_config_explicit_missing_raises(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="config file not found"):
        find_config(str(tmp_path / "nope.yml"), ENV_VAR, ["env.yml"], tmp_path)


def test_find_config_priority(tmp_path: Path, monkeypatch) -> None:
    explicit = tmp_path / "explicit.yml"
    env = tmp_path / "from-env.yml"
    default = tmp_path / "env.yml"
    for path in (explicit, env, default):
        path.write_text("x: 1\n", encoding="utf-8")

    monkeypatch.setenv(ENV_VAR, str(env))
    assert find_config(str(explicit), ENV_VAR, ["env.yml"], tmp_path) == explicit
    assert find_config(None, ENV_VAR, ["env.yml"], tmp_path) == env
    monkeypatch.delenv(ENV_VAR)
    assert find_config(None, ENV_VAR, ["env.yml"], tmp_path) == default


def test_find_config_candidates_order_and_none(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.delenv(ENV_VAR, raising=False)
    assert find_config(None, ENV_VAR, ["a.yml", "b.yml"], tmp_path) is None
    (tmp_path / "b.yml").write_text("x: 1\n", encoding="utf-8")
    assert find_config(None, ENV_VAR, ["a.yml", "b.yml"], tmp_path).name == "b.yml"
    (tmp_path / "a.yml").write_text("x: 1\n", encoding="utf-8")
    assert find_config(None, ENV_VAR, ["a.yml", "b.yml"], tmp_path).name == "a.yml"


def test_load_section_fills_known_fields() -> None:
    target = _Section()
    load_section(target, "git", {"git": {"remote": "upstream", "fetch": False}}, "cfg")
    assert target.remote == "upstream"
    assert target.fetch is False
    assert target.items == []


def test_load_section_missing_section_is_a_noop() -> None:
    target = _Section()
    load_section(target, "git", {}, "cfg")
    assert target == _Section()


def test_load_section_rejects_unknown_keys_and_non_mappings() -> None:
    with pytest.raises(ConfigError, match="unknown option 'git.remotee'"):
        load_section(_Section(), "git", {"git": {"remotee": "x"}}, "cfg")
    with pytest.raises(ConfigError, match="git must be a mapping"):
        load_section(_Section(), "git", {"git": ["origin"]}, "cfg")


def test_field_validators() -> None:
    require_non_empty_str("x", "opt", "cfg")
    require_bool(True, "opt", "cfg")
    require_regex("^a+$", "opt", "cfg")
    validate_on_error("warn", "opt", "cfg")

    for bad in ("", 1, None, ["x"]):
        with pytest.raises(ConfigError):
            require_non_empty_str(bad, "opt", "cfg")
    for bad in ("true", 1, None):  # bool is strict: no truthy strings
        with pytest.raises(ConfigError):
            require_bool(bad, "opt", "cfg")
    with pytest.raises(ConfigError):
        require_regex("(", "opt", "cfg")
    with pytest.raises(ConfigError, match="fail.*warn|warn.*fail"):
        validate_on_error("explode", "opt", "cfg")
