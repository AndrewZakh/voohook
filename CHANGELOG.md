# Changelog

All notable changes are documented here. Format: Keep a Changelog; the version
scheme is the flow model — one increment per merged feature, majors by explicit
decision.

voohook is the merger of
[auto-version-hook](https://github.com/AndrewZakh/auto-version-hook) (final
release v1.7.0) and
[auto-submodule](https://github.com/AndrewZakh/auto-submodule) (final release
v0.3.0). Both parents stay archived and clonable; their histories carry the
full pre-merger changelogs. This file starts fresh at `0.1.0`.

## [0.3.0] — 2026-12-02

### Changed
- The owl, second iteration: leaner geometry (119 lines), merged orange
  eye-rings, white brow tufts, two-tone beak. The version bump in this commit
  was made by the hook under its author's own hands — the dogfood feeds the
  whole team now.

## [0.2.0] — 2026-12-02

### Added
- The canonical simplified owl logo (`assets/logo.svg`) and the README wiring.
  The release itself is the first live dogfood bump (`v0.1.0 -> v0.2.0`,
  written and staged by voohook on its own feature branch).

## [0.1.0] — 2026-12-02

The debut: two projects, one owl.

### Added
- **Shared core** (`voohook.core`): git plumbing (ls-remote resolution, index
  gitlinks, rev-lists, tolerant ref reads), YAML config loading and validation,
  the exit-code contract (0 ok / 1 blocked / 2 config), merge detection.
- **Version domain** (from auto-version-hook): declarative `branch_flow`
  graphs (trunk-based by default, GitFlow one class away), `version_files`
  mirrors of the master version (`{path, regex, replace_all}`), live base and
  version coalescing, overversion warnings on hand-edits, bootstrap skip for
  origin-less repositories, `--graph`, `--dry-run`, `--json`, `--check`.
- **Submodule domain** (from auto-submodule): the three-SHA verdict table
  (config pin vs index gitlink vs remote branch), checkout drift warnings,
  the pre-push dangling-commit check, `--push`, `--check`.
- **Umbrella entries**: `voohook pre-commit` (version writes first, then the
  read-only submodule verdicts) and `voohook pre-push`, first nonzero exit
  wins; a repository without submodule config passes quietly.
- **CLI**: `voohook version` / `voohook submodule` subcommands and the
  combined CI validator `voohook --check`.
- **Install**: `scripts/install.sh` (both hooks, from any cwd, with backups),
  `.pre-commit-hooks.yaml` for the pre-commit framework (`voohook`,
  `voohook-push`), `scripts/install-dev-hooks.sh` (dev hooks pinned to the
  checkout's virtualenv).
- **Release pipeline**: the `release-tag` workflow tags every version that
  lands on main, creates the GitHub Release and rolls the `latest` tag for
  pre-commit consumers; a gap guard refuses skipped increments.
- **Dogfood**: this repository versions, tags and releases itself with
  voohook; published to PyPI.
