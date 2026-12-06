"""version_files: mirrors of the master version (README, Configuration)."""

from __future__ import annotations

import logging

import pytest

from voohook.version import AppConfig, HookError, run_hook
from voohook.version.config import ConfigError, VersionFileConfig, load_config

# same dir as conftest/test_hook: pytest puts it on sys.path
from .test_hook import _check, read_version, stage_change, staged_files  # noqa: I001

PYPROJECT_REGEX = r'^version = "(?P<major>\d+)\.(?P<minor>\d+)\.(?P<patch>\d+)"$'


def cfg_with(*entries: VersionFileConfig) -> AppConfig:
    return AppConfig(version_files=list(entries))


def make_pyproject(repo, version: str = "0.1.0") -> None:
    (repo / "pyproject.toml").write_text(f'version = "{version}"\n', encoding="utf-8")


def read_pyproject(repo) -> str:
    return (repo / "pyproject.toml").read_text(encoding="utf-8")


def test_mirror_follows_the_bump(repo, git):
    make_pyproject(repo)
    git("checkout", "-b", "feature/login", cwd=repo)
    stage_change(git, repo)
    result = run_hook(
        cfg_with(VersionFileConfig(path="pyproject.toml", regex=PYPROJECT_REGEX)), repo=repo
    )
    assert result.changed is True
    assert read_version(repo) == "v1.3.3"
    assert 'version = "1.3.3"' in read_pyproject(repo)
    staged = staged_files(git, repo)
    assert "env.yml" in staged and "pyproject.toml" in staged


def test_hook_result_carries_mirrors(repo, git):
    make_pyproject(repo)
    git("checkout", "-b", "feature/login", cwd=repo)
    stage_change(git, repo)
    result = run_hook(
        cfg_with(VersionFileConfig(path="pyproject.toml", regex=PYPROJECT_REGEX)), repo=repo
    )
    assert result.mirrors == ["pyproject.toml"]


def test_mirror_missing_file_is_skipped(repo):
    cfg = cfg_with(VersionFileConfig(path="Cargo.toml", regex=PYPROJECT_REGEX))
    result = run_hook(cfg, repo=repo)
    assert result.changed is False  # nothing to sync: the mirror does not exist


def test_mirror_no_match_blocks_the_commit(repo, git):
    (repo / "pyproject.toml").write_text("version: 0.1.0\n", encoding="utf-8")  # wrong syntax
    git("checkout", "-b", "feature/login", cwd=repo)
    stage_change(git, repo)
    cfg = cfg_with(VersionFileConfig(path="pyproject.toml", regex=PYPROJECT_REGEX))
    with pytest.raises(HookError, match="no match"):
        run_hook(cfg, repo=repo)


def test_mirror_first_match_bumped_with_warning(repo, git, caplog):
    (repo / "double.txt").write_text(
        'version = "0.1.0"\nkeep = "x"\nversion = "0.1.0"\n', encoding="utf-8"
    )
    git("checkout", "-b", "feature/login", cwd=repo)
    stage_change(git, repo)
    cfg = cfg_with(VersionFileConfig(path="double.txt", regex=PYPROJECT_REGEX))
    with caplog.at_level(logging.WARNING, logger="voohook"):
        result = run_hook(cfg, repo=repo)
    assert result.changed is True
    text = (repo / "double.txt").read_text(encoding="utf-8")
    assert 'version = "1.3.3"' in text
    assert text.count('version = "0.1.0"') == 1  # the second match stays
    assert any("2 matches" in record.getMessage() for record in caplog.records)


def test_mirror_replace_all_syncs_every_match(repo, git, caplog):
    (repo / "double.txt").write_text(
        'version = "0.1.0"\nkeep = "x"\nversion = "0.1.0"\n', encoding="utf-8"
    )
    git("checkout", "-b", "feature/login", cwd=repo)
    stage_change(git, repo)
    cfg = cfg_with(
        VersionFileConfig(path="double.txt", regex=PYPROJECT_REGEX, replace_all=True)
    )
    with caplog.at_level(logging.WARNING, logger="voohook"):
        result = run_hook(cfg, repo=repo)
    assert result.changed is True
    assert (repo / "double.txt").read_text(encoding="utf-8").count('version = "1.3.3"') == 2
    assert not any("matches for" in record.getMessage() for record in caplog.records)


def test_mirror_is_dragged_down_to_the_master_version(repo, git):
    make_pyproject(repo, version="9.9.9")  # somehow ahead of the flow
    git("checkout", "-b", "feature/login", cwd=repo)
    stage_change(git, repo)
    result = run_hook(
        cfg_with(VersionFileConfig(path="pyproject.toml", regex=PYPROJECT_REGEX)), repo=repo
    )
    assert result.changed is True
    assert 'version = "1.3.3"' in read_pyproject(repo)  # mirrors are absolute


def test_mirror_self_heals_on_protected_branch_without_bump(repo, git):
    make_pyproject(repo, version="0.1.0")  # stale, but env.yml stays v1.2.3 on master
    stage_change(git, repo)  # a direct commit on the protected branch: no bump
    result = run_hook(
        cfg_with(VersionFileConfig(path="pyproject.toml", regex=PYPROJECT_REGEX)), repo=repo
    )
    assert result.changed is True  # only the mirror moved
    assert read_version(repo) == "v1.2.3"
    assert 'version = "1.2.3"' in read_pyproject(repo)


def test_check_detects_stale_mirror(repo, git):
    make_pyproject(repo, version="0.1.0")
    (repo / ".version-hook.yml").write_text(
        "version:\n"
        "  file: env.yml\n"
        "  key: version\n"
        "version_files:\n"
        "  - path: pyproject.toml\n"
        f"    regex: '{PYPROJECT_REGEX}'\n",
        encoding="utf-8",
    )
    proc = _check(repo, "--branch", "master")  # env.yml is correct, the mirror is not
    assert proc.returncode == 1
    assert "version_files mirror(s) must be v1.2.3" in proc.stderr


def test_defaults_have_no_version_files(tmp_path):
    assert load_config(None, repo_root=tmp_path).version_files == []


def test_config_rejects_unknown_mirror_group(tmp_path):
    path = tmp_path / ".version-hook.yml"
    path.write_text(
        "version:\n"
        "  file: env.yml\n"
        "  key: version\n"
        "version_files:\n"
        "  - path: pyproject.toml\n"
        '    regex: \'^version = "(?P<build>\\d+)"$\'\n',
        encoding="utf-8",
    )
    with pytest.raises(ConfigError, match="not named groups"):
        load_config(None, repo_root=tmp_path)


def test_config_rejects_unknown_mirror_option(tmp_path):
    path = tmp_path / ".version-hook.yml"
    path.write_text(
        "version:\n"
        "  file: env.yml\n"
        "  key: version\n"
        "version_files:\n"
        "  - path: pyproject.toml\n"
        f"    regex: '{PYPROJECT_REGEX}'\n"
        "    greedy: true\n",
        encoding="utf-8",
    )
    with pytest.raises(ConfigError, match="unknown option\\(s\\): greedy"):
        load_config(None, repo_root=tmp_path)


# --- key mirrors: {file, key, parse_regex} beside the regex form ---

NO_V_REGEX = r"^(?P<major>\d+)\.(?P<minor>\d+)\.(?P<patch>\d+)$"

RELEASE_YAML = "# managed by voohook\napp:\n  build:\n    version: {version}\n"


def make_release_yaml(repo, version: str = "v1.2.3") -> None:
    (repo / "release.yml").write_text(RELEASE_YAML.format(version=version), encoding="utf-8")


def read_release_yaml(repo) -> str:
    return (repo / "release.yml").read_text(encoding="utf-8")


def test_key_mirror_follows_the_bump(repo, git):
    make_release_yaml(repo)
    git("checkout", "-b", "feature/login", cwd=repo)
    stage_change(git, repo)
    result = run_hook(
        cfg_with(VersionFileConfig(file="release.yml", key="app.build.version")), repo=repo
    )
    assert result.changed is True
    assert result.mirrors == ["release.yml"]
    assert read_version(repo) == "v1.3.3"
    text = read_release_yaml(repo)
    assert "version: v1.3.3" in text
    assert "# managed by voohook" in text  # comments survive the mirror write
    staged = staged_files(git, repo)
    assert "env.yml" in staged and "release.yml" in staged


def test_key_mirror_parse_regex_override(repo, git):
    make_release_yaml(repo, version="1.2.3")  # a v-less mirror format
    git("checkout", "-b", "feature/login", cwd=repo)
    stage_change(git, repo)
    result = run_hook(
        cfg_with(
            VersionFileConfig(file="release.yml", key="app.build.version", parse_regex=NO_V_REGEX)
        ),
        repo=repo,
    )
    assert result.changed is True
    assert "version: 1.3.3" in read_release_yaml(repo)  # stays v-less


def test_key_mirror_missing_file_is_skipped(repo):
    cfg = cfg_with(VersionFileConfig(file="manifest.yml", key="version"))
    result = run_hook(cfg, repo=repo)
    assert result.changed is False  # nothing to sync: the mirror does not exist


def test_key_mirror_missing_key_blocks_the_commit(repo, git):
    (repo / "release.yml").write_text("app:\n  build: {}\n", encoding="utf-8")
    git("checkout", "-b", "feature/login", cwd=repo)
    stage_change(git, repo)
    cfg = cfg_with(VersionFileConfig(file="release.yml", key="app.build.version"))
    with pytest.raises(HookError, match="no value at key"):
        run_hook(cfg, repo=repo)


def test_key_mirror_unparseable_value_blocks_the_commit(repo, git):
    make_release_yaml(repo, version="hello")
    git("checkout", "-b", "feature/login", cwd=repo)
    stage_change(git, repo)
    cfg = cfg_with(VersionFileConfig(file="release.yml", key="app.build.version"))
    with pytest.raises(HookError, match="does not match parse_regex"):
        run_hook(cfg, repo=repo)


def test_key_mirror_is_absolute(repo, git):
    make_release_yaml(repo, version="v9.9.9")  # somehow ahead of the flow
    git("checkout", "-b", "feature/login", cwd=repo)
    stage_change(git, repo)
    result = run_hook(
        cfg_with(VersionFileConfig(file="release.yml", key="app.build.version")), repo=repo
    )
    assert result.changed is True
    assert "version: v1.3.3" in read_release_yaml(repo)  # dragged back to the reference


def test_key_mirror_in_sync_writes_nothing(repo):
    make_release_yaml(repo)  # v1.2.3 == the master on the protected branch
    # a direct commit on master: no bump fires, the mirror equals the master
    result = run_hook(
        cfg_with(VersionFileConfig(file="release.yml", key="app.build.version")), repo=repo
    )
    assert result.changed is False
    assert result.mirrors == []
    assert "version: v1.2.3" in read_release_yaml(repo)


def test_two_key_mirrors_share_one_file(repo, git):
    (repo / "shared.yml").write_text(
        "alpha:\n  version: v1.2.3\nbeta:\n  version: v1.2.3\n", encoding="utf-8"
    )
    git("checkout", "-b", "feature/login", cwd=repo)
    stage_change(git, repo)
    result = run_hook(
        cfg_with(
            VersionFileConfig(file="shared.yml", key="alpha.version"),
            VersionFileConfig(file="shared.yml", key="beta.version"),
        ),
        repo=repo,
    )
    assert result.changed is True
    assert result.mirrors == ["shared.yml"]  # listed once, both keys written
    text = (repo / "shared.yml").read_text(encoding="utf-8")
    assert text.count("version: v1.3.3") == 2


def test_key_mirror_in_check_reports_stale(repo, git):
    make_release_yaml(repo, version="v0.1.0")
    (repo / ".version-hook.yml").write_text(
        "version:\n"
        "  file: env.yml\n"
        "  key: version\n"
        "version_files:\n"
        "  - file: release.yml\n"
        "    key: app.build.version\n",
        encoding="utf-8",
    )
    proc = _check(repo, "--branch", "master")  # env.yml is correct, the mirror is not
    assert proc.returncode == 1
    assert "version_files mirror(s) must be v1.2.3" in proc.stderr


def test_config_rejects_mixed_mirror_forms(tmp_path):
    path = tmp_path / ".version-hook.yml"
    path.write_text(
        "version:\n"
        "  file: env.yml\n"
        "  key: version\n"
        "version_files:\n"
        "  - file: release.yml\n"
        "    key: app.build.version\n"
        f"    regex: '{PYPROJECT_REGEX}'\n",
        encoding="utf-8",
    )
    with pytest.raises(ConfigError, match="mutually exclusive"):
        load_config(None, repo_root=tmp_path)


def test_config_rejects_key_mirror_with_replace_all(tmp_path):
    path = tmp_path / ".version-hook.yml"
    path.write_text(
        "version:\n"
        "  file: env.yml\n"
        "  key: version\n"
        "version_files:\n"
        "  - file: release.yml\n"
        "    key: app.build.version\n"
        "    replace_all: true\n",
        encoding="utf-8",
    )
    with pytest.raises(ConfigError, match="replace_all is a text-mirror option"):
        load_config(None, repo_root=tmp_path)


def test_config_rejects_parse_regex_on_text_mirror(tmp_path):
    path = tmp_path / ".version-hook.yml"
    path.write_text(
        "version:\n"
        "  file: env.yml\n"
        "  key: version\n"
        "version_files:\n"
        "  - path: pyproject.toml\n"
        f"    regex: '{PYPROJECT_REGEX}'\n"
        f"    parse_regex: '{NO_V_REGEX}'\n",
        encoding="utf-8",
    )
    with pytest.raises(ConfigError, match="only key mirrors"):
        load_config(None, repo_root=tmp_path)


def test_config_rejects_key_mirror_foreign_group(tmp_path):
    path = tmp_path / ".version-hook.yml"
    path.write_text(
        "version:\n"
        "  file: env.yml\n"
        "  key: version\n"
        "version_files:\n"
        "  - file: release.yml\n"
        "    key: app.build.version\n"
        '    parse_regex: \'^v?(?P<build>\\d+)$\'\n',
        encoding="utf-8",
    )
    with pytest.raises(ConfigError, match="not named groups"):
        load_config(None, repo_root=tmp_path)


def test_config_rejects_bad_key_mirror_path(tmp_path):
    path = tmp_path / ".version-hook.yml"
    path.write_text(
        "version:\n"
        "  file: env.yml\n"
        "  key: version\n"
        "version_files:\n"
        "  - file: release.yml\n"
        "    key: items[x]\n",
        encoding="utf-8",
    )
    with pytest.raises(ConfigError, match=r"version_files\[0\]\.key"):
        load_config(None, repo_root=tmp_path)
