## Open

- **jearless reads `voohook version --json`** — let `jear changelog`/`report`
  take versions from the machine interface instead of parsing logs.
- **Stale-green CI guidance** — a short doc for target repositories: `--check`
  fetches the target at runtime, so protect the *settings* (required checks on
  the version job), not the badge.

## Shipped (struck 2026-12-15)

- [x] **Windows in the CI matrix** — shipped as v0.15.0
  (`windows-latest` leg, two real cross-platform bugs found and
  fixed), on-demand since: `workflow_dispatch` before a release.
- [x] **Version domains / release manifests** — shipped as
  v0.12.0–v0.23.0: the D1–D9 contract, path triggers (D2b),
  path-only domains, the mirror cookbook; docs/version-domains.md is
  the law.

## Closed (decision records, merged from the parents)

- [x] **pyproject version vs env.yml** (auto-version-hook, 2026-11-07) —
  closed with `version_files`: optional mirrors of the master version, each
  `{path, regex, replace_all}`; named groups spliced into the first match,
  warning on more, `replace_all: true` syncs all; missing files skip, a
  no-match in an existing file fails; mirrors are absolute and covered by
  `--check`/`auto_stage`.
- [x] **branch_flow: target-class ambiguity** (auto-version-hook, 2026-10-24)
  — closed with "resolve by class name" (no new field): (1) a branch named
  exactly like the class, (2) the class regex with exactly one match,
  (3) walk up the `target` chain. The escape hatch is naming the class after
  the branch; an explicit `branch:` field was rejected as redundant.
- [x] **The merger itself** (2026-12-02) — auto-version-hook + auto-submodule
  became voohook before either ever touched PyPI: zero registry cost, one
  stack, one config surface, one owl.
