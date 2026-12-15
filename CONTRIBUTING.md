# Contributing to voohook

Thanks for stopping by the forest. voohook is a pair of git hooks
(version bumps + submodule pin enforcement) over one `env.yml` —
small, sharp, and opinionated. Contributions are welcome; this file
is the whole process.

## Ground rules

- **Hooks you can trust.** `voohook version` writes (bump + `git add`),
  `voohook submodule` never rewrites anything — it reads and delivers
  a verdict. Keep that boundary intact.
- **Config is a contract.** Existing `env.yml` / `version-hook.yml`
  semantics must keep working; new options are additive, with defaults
  that change nothing.
- **No commit-message archaeology.** Semantics come from declared
  branch policy, never from parsing commit text.

## Dev setup

Requires Python 3.11+.

```sh
python3 -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]"
pytest        # e2e on throwaway git repos (real submodules included)
ruff check src tests
```

## How work is organized

Tasks live in [.jearless/tasks.yml](.jearless/tasks.yml) and are tracked by
[jearless](https://github.com/AndrewZakh/jearless) — a git-native tracker:
status is never stored, it is derived from branches and merge commits.

```sh
jear sprint                    # what is available / in progress / done
jear take <area> <id>          # pushes branch feature/<area>/<id>-… — that IS "in progress"
```

Not using jearless locally? Just follow the convention by hand:
one task = one branch, named after the registry entry.

## Branch naming

Branch classes are the project's own `branch_flow` ([version-hook.yml](version-hook.yml)):

| Branch | Class | Effect on version |
|---|---|---|
| `feature/<area>/<id>-slug` | feature | minor bump off main |
| `fix/<area>/<id>-slug` | fix | patch bump off main |
| `patch/…` | patch | patch bump off main |
| `chore/<area>/<id>-slug` | tech | version untouched |

The FIRST segment must be a jear type — `feature`, `fix` or `chore`: the
board's done-derivation reads it from the merge subject, and a branch
prefixed any other way (`docs/…`, `ci/…`) is a flow class but not a task
type — its merge is invisible to the board and the card needs a close
merge (paid for once: docs/9).

## Pull requests

- One task per PR; reference the registry id in the PR description
  (the template asks for it).
- CI must be green: lint, tests, and the self version-check.
- The version bump is the hook's job, not yours — don't hand-edit
  `env.yml` / `pyproject.toml` versions; commit from a properly named
  branch and let `voohook version` do its thing.
- Update docs with the code: README for user-facing behavior,
  CHANGELOG for what changed.

## Releases

The pipeline is automatic up to the merge: a feature merge bumps `env.yml`,
[release-tag.yml](.github/workflows/release-tag.yml) tags the version, rolls
`latest` and opens the GitHub Release. The human part, before publishing to
PyPI:

1. Dispatch the **[CI (windows)](.github/workflows/windows.yml)** workflow
   and let it pass — the Windows leg runs on demand (it costs ~5 minutes
   against ~30 seconds per ubuntu leg), not on every push.
2. `uv build && uv publish` from a clean main; verify via
   `pypi.org/pypi/voohook/json`.

## Reporting bugs

Open an issue using the bug report form — it asks for the hook output,
your branch name and config, which is 90% of diagnosis for a hook tool.
Security issues: see [SECURITY.md](SECURITY.md) — please not in public issues.
