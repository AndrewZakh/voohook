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

## [0.24.3] — 2026-12-17

### Fixed
- **A flaky test is now hermetic** (issue #111):
  `test_install_prints_the_resolved_executable` built the installer's PATH
  from the interpreter's own directory and the caller's inherited PATH —
  so its result depended on the launching shell, not on the behaviour
  under test: green in a maintainer's virtualenv, red under a bare `sh`
  or in a minimal container (3 of 3 full-suite runs on a fresh clone).
  The test now creates a fake `voohook` shim in a temporary directory,
  gives the installer a PATH built from it alone, and asserts the printed
  path — exactly what its name promises. No product code changed.

## [0.24.2] — 2026-12-16

### Added
- **`rollback: true` per domain — a declared rollback** (issue #108). By
  default a domain never moves backwards: a hand-set value below the
  target is refused, because for a team's own semver a lower number is a
  typo. A domain wrapping a **third-party** version
  (`<upstream>-<revision>` — a base image pinned to an upstream release)
  declares otherwise: there a lower value is a real upstream rollback. On
  such a domain a value staged by hand in the source of truth IS the
  truth in either direction — the hook never moves the source, it only
  makes the mirrors equal to it, and a hand-set source selects its domain
  by itself. Before the flag the hook rewrote a hand rollback UPWARDS to
  the target plus one revision — a wrong tag written by the hook itself —
  and the CI gate could never pass that branch. Declared, not implied:
  without the flag nothing changes. The product version has no such flag.

### Fixed
- **A hand-set source of truth no longer leaves its mirrors stale.** The
  key line is hook-written to the classifier, so editing the key alone
  selected no domain: source and mirror disagreed on the target with the
  gate green. On a `rollback` domain the hand-set source selects the
  domain and the mirrors follow.
- **`--check` names the value the mirrors must get.** When only mirrors
  would be synced, the failure message reported the target's value
  (`must be 3.1.7-2`) instead of the hand value they sync to
  (`3.1.8-1`).

## [0.24.1] — 2026-12-15

### Fixed
- **First adoption is a declaration, not a bump** (issue #104): when the
  target gives a domain no anchor, the local value IS the anchor — the
  seed is left alone on the adoption commit instead of being re-bumped on
  every run until the merge, and the CI gate can pass the adoption merge
  request (it stages it as `HEAD := target` and used to ask for one more
  bump whatever the seed).
- **A format migration declares itself.** "No anchor" covers a target
  value the declared format cannot read while the working tree already
  speaks the new one: the branch is the migration. A value that parses
  nowhere still blocks loudly, and so does a text mirror the regex cannot
  match — the hook never rewrites what it cannot read (the recipe: move
  the key and the mirror in the same commit).
- **A mirror line is the hook's under either form.** A line under the
  mirror's literal prefix with a version-shaped tail counts as the
  version line whatever the tag format, so a format-only change
  (`3.1.7` → `3.1.7-1`) is no longer classified as work.

## [0.24.0] — 2026-12-15

### Fixed
- **Compound numeric groups order component-wise** (issue #100 — the
  0.20.0 promise, kept honest): a named group capturing a dotted value —
  the upstream-tracking shape `(?P<upstream>\d+\.\d+\.\d+)-(?P<revision>\d+)`
  the mirror cookbook points base images to — was silently dropped from
  `compare()`, so a hand-set upstream bump (`3.1.8-1`) compared as OLDER
  than base + one revision (`3.1.7-3`) and the hook overwrote it
  backwards. Dotted values now decompose into their components and order
  component-wise; single-integer groups and build marks behave exactly as
  before, and a dotted group still cannot be bumped (the upstream moves
  by hand — the documented catch-up channel).

## [0.23.0] — 2026-12-15

### Added
- **Anchored-match hygiene** (issue #81): a bare `match` (no regex
  metacharacters) warns at load — it matches by substring anywhere in the
  branch name, and generated names (task slugs) hit it by accident
  (`…-backlog-shipper-implem` matched `shipper`). The warning teaches the
  segment-anchored form `(^|/)name([_-]|$)`, or the path-only domain
  (omit `match`). owlfood and the spec's configuration shape now teach
  the anchored form. Decided over the alternative — gating the slug by
  the changeset — which would gut D2's intent channel; the full argument
  lives in docs/version-domains.md (D2, *Anchor hygiene*).

## [0.22.0] — 2026-12-15

### Added
- **The mirror cookbook** ([docs/mirror-recipes.md](docs/mirror-recipes.md),
  issue #82): version-file recipes per ecosystem — Python, Rust
  (Cargo.toml + the two-line Cargo.lock stanza that keeps
  `cargo build --locked` green), Node (package.json and both version
  spots of package-lock.json, first-match protecting dependencies),
  Maven (artifactId-anchored, `-SNAPSHOT` preserved), Gradle, the
  SDK-style csproj, CMake, a Dockerfile `ARG`, Go. Every recipe is
  locked by a test against a realistic fixture — the cookbook cannot
  rot.

## [0.21.0] — 2026-12-15

### Fixed
- **Span-aware mirror invisibility** (issue #83 — the over-correction of
  #75): a mirror file excluded from trigger classification is now
  invisible only up to the LINES the hook owns — a text mirror's match
  lines (a multi-line Cargo.lock stanza covers all of them), a key
  mirror's YAML key line. A staged change consisting solely of those
  lines is still the bump's output (the bump-only feedback loop stays
  cut), but any other staged line in the file — a dependency added in a
  mirrored `pyproject.toml`, a `RUN` in a mirrored Dockerfile — is human
  work and classifies again: the missed passenger D2b exists to prevent.
  A hand edit of only the version value stays invisible (the catch-up
  channel); anything unresolvable classifies — the classifier errs loud.

## [0.20.0] — 2026-12-15

### Fixed
- **Ignore-class branches no longer mute or revert domains** (issue #84):
  the class keeps the *product* untouched, but a trigger that names an
  explicit effect (`bump: <group>`, `bump: patch`, …) still bumps its
  domain there — "what a path-bump means is written in the config"
  (D2b). `inherited` stays silent on such branches (no class kind to
  take), and `_apply_domain_policy` never writes a domain backwards
  anymore: a hand bump via the D3 hand-edit channel survives any branch.
  Previously every declared domain was run under the ignore policy and
  forced to the target's version — a hand bump was reverted by the hook
  while the code change rode the commit.

## [0.19.0] — 2026-12-15

### Added
- **Path-only domains** (issue #85): `match` is optional on a domain that
  declares `triggers` — selection by staged paths alone, name-blind. The
  shape sibling-image directories want, where slugs collide by substring
  (`base-python` vs `base-python-nuitka`); the branch-name channel is a
  liability there, and the path is the truth. A domain declaring neither
  `match` nor `triggers` is now a named config error (exit 2) instead of
  a `TypeError` traceback.

## [0.18.0] — 2026-12-11

### Added
- **`product_neutral` per domain (D9)** — the spec's preamble promise made
  law: a test bench or emulator domain may declare
  `product_neutral: true`. It bumps, mirrors, converges and is gated
  exactly like any other domain — no behavior change inside voohook — but
  `--json` `domains[]` carries the flag (presence-as-signal: the field
  appears only on neutral domains), so pipelines scope deploys without
  parsing paths. Data, not policy (D8).

## [0.17.0] — 2026-12-10

### Fixed
- **Path triggers no longer classify hook-written artifacts** (D2b, an
  adoption friction-log): the master file and every `version_files` entry
  — the product's and every domain's — are excluded from trigger
  classification before the first rule runs. A version mirror is the
  bump's output, not evidence of service work: without the exclusion, a
  commit staging only the hook's own writes (the manifest and the mirrors
  it wrote) re-triggered the domain bump — observed live as a zero-code
  version increment. The slug channel is unaffected.

## [0.16.0] — 2026-12-08

### Added
- **Path triggers (D2b) — the passenger channel**: ordered per-domain rules
  over the staged paths; every file is classified by the first matching
  rule (an `ignore` rule claims its files before the catch-all), selection
  stays slug ∪ paths, and a path-only passenger takes its earliest fired
  trigger's bump kind — `inherited`, an explicit group, or `patch`. The
  shadow warning at load (carve-outs come first), the zero-match
  "has the service moved?" audit (staged files count as ground truth — a
  new service directory is not "moved"), and `selected_by` in the `--json`
  `domains[]`.
- **owlfood** — the example monorepo (three services in three domain
  patterns: slug+triggers, per-service truth, slug-only), per-service and
  shared Dockerfiles, three config variants, and pipeline checks for
  GitHub and GitLab (the gate and the rebuild scope). The example configs
  ride the real validator in the test suite — the example cannot rot.
- The README's **"Version domains"** section — the user documentation
  written last, covering every case the sprint learned; the `--json`
  payload example gained `selected_by`.

## [0.15.0] — 2026-12-06

### Added
- **Windows in CI** (sprint 2's carry-over): the `windows-latest` leg ran
  on every push — and its first run found two real cross-platform bugs,
  both fixed: `_git` now catches the `OSError` family (Windows raises
  `NotADirectoryError`, not `FileNotFoundError`, for an invalid cwd), and
  the offline tests delete their scratch git remotes via a robust rmtree
  (git marks loose object files read-only on Windows).

## [0.14.0] — 2026-12-06

### Added
- `--json` grows a `domains[]` section (name, current, next, base_version,
  bump, files, would_change) — data, not policy; the payload contract is
  documented in the README. `--check` is symmetric: any level that would
  bump exits 1.

## [0.13.0] — 2026-12-06

### Added
- **The domain engine** (the decided contract, D1–D5): branch-slug
  selection on work branches, whole-manifest convergence on keep/ignore
  classes, per-domain bump and catch-up with no-downgrade,
  first-mirror-is-source, per-domain `version_files`, `bump: inherited`
  with explicit overrides. `BranchClass.newest: true` resolves several
  matching integration branches to the newest (natural order) — the moving
  `release-s{n}` train.

## [0.12.0] — 2026-12-06

### Added
- **Key-mirrors**: `version_files` entries of `{file, key, parse_regex}`
  beside the regex form — a yq-style key in a YAML file, written the same
  comment-preserving way the master itself is; an optional per-entry
  `parse_regex` re-decomposes the mirror's format.

## [0.11.0] — 2026-12-04

### Added
- Hook runtime diagnostics: generated hooks carry a `command -v` guard —
  a missing `voohook` on PATH now produces a readable diagnosis and exit 2
  instead of a bare "command not found" (the IDE reality).

## [0.10.0] — 2026-12-04

### Added
- Config transparency: a legacy config shadowing the unified `voohook.yml`
  for a domain now warns (when it carries that domain's keys), and the
  effective source per domain is reported at debug level.

## [0.9.0] — 2026-12-04

### Added
- The "cannot verify ≠ success" audit, locked with tests: an unreachable
  remote blocks the version bump (exit 1, the failed git command named);
  the offline pre-push fails open but loudly; sequential features coalesce
  on landing. README section included.

## [0.8.0] — 2026-12-04

### Added
- The submodule edge contract: a `.gitmodules`-orphan (index gitlink not
  pinned) warns even with an empty pins section; unstaged `env.yml` edits
  ride the bump with a warning. README: "The edge contract" table.

## [0.7.0] — 2026-12-04

### Added
- `install.sh` idempotency: the `# installed by voohook` marker, backup
  protection (a foreign hook with an existing `.bak` refuses without
  `--force`), and `--uninstall` that restores what was there before.

## [0.6.0] — 2026-12-03

### Added
- The unified **`voohook.yml`** as a strictly additive third config
  source: a plain-string `version:` makes that file the master; legacy
  names still win, `env.yml` still wins for pins — adopting the unified
  file never changes behavior.

## [0.5.0] — 2026-12-03

### Added
- `scripts/demo.sh` — the disposable two-developer sandbox (version +
  submodule, six scenarios), ported to the umbrella.

## [0.4.0] — 2026-12-02

### Added
- CI examples for consumers (`ci/` — GitHub Actions and GitLab, version
  and submodule validators) and the self-validation workflow: voohook
  checks itself on every PR.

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
