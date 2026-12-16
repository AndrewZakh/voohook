# voohook

![OWL-THAT-WATCHES](./assets/logo.svg)

[![release](https://img.shields.io/badge/dynamic/yaml?url=https%3A%2F%2Fraw.githubusercontent.com%2FAndrewZakh%2Fvoohook%2Fmain%2Fenv.yml&query=%24.version&label=release&color=fca311)](https://github.com/AndrewZakh/voohook/tags)
[![CI](https://github.com/AndrewZakh/voohook/actions/workflows/ci.yml/badge.svg)](https://github.com/AndrewZakh/voohook/actions/workflows/ci.yml)

**Git hooks that keep your version and your submodule pins honest.**

> Assembled, released, and self-hosted: the pipeline that versions, tags and
> publishes voohook is voohook itself. The remaining polish is tracked in
> [.jearless/tasks.yml](.jearless/tasks.yml).

voohook is a pair of Python git hooks (pre-commit + pre-push) with a shared
CI validator, built around one idea: `env.yml` at the repository root is the
single source of truth for *what this repo is* — its version and the exact
commits its submodules are pinned to. The hooks make sure the truth in the
file and the truth in git never drift apart.

The **v** is for *version* — and the rest of it is the sound the owl makes.
voohook lives in the same forest as [jearless](https://github.com/AndrewZakh/jearless):
tree trunks of projects, branches, and small nocturnal tooling.

It is the merger of two projects:
[auto-version-hook](https://github.com/AndrewZakh/auto-version-hook) (branch-driven
semver bumps, declarative `branch_flow`) and
[auto-submodule](https://github.com/AndrewZakh/auto-submodule) (submodule pin
enforcement, dangling-commit pre-push). One stack (Python + PyYAML, nothing else),
one config file, one install script, one set of exit codes.

## Two hooks, one file

| | `voohook version` | `voohook submodule` |
|---|---|---|
| Stage | pre-commit | pre-commit + pre-push |
| Reads | branch name, `origin/<target>`, `env.yml` | `env.yml` pins, git index, `origin/<lookup_branch>` |
| Writes | **yes** — bumps the version, `git add`s it | **never** — read-only verdicts |
| Blocks when | branch name matches no `branch_flow` class | pinned SHA ≠ submodule commit in the index |
| CI mode | `voohook version --check` | `voohook submodule --check` |
| Extra | | `voohook submodule --push` — no dangling submodule commits reach the remote |

Run both validators in one CI job: `voohook --check` — exit 0 only when both pass.

The install target is the umbrella: `.git/hooks/pre-commit` runs
`exec voohook pre-commit "$@"`, `.git/hooks/pre-push` runs
`exec voohook pre-push "$@"` — and the scripts never need rewriting: domains
run in a fixed order (version writes first, submodule verdicts see the final
index), the first nonzero exit wins, and a domain that is not ported yet
reports and skips.

## Quick start

Requires Python 3.11+.

```sh
pip install voohook        # from PyPI
./scripts/install.sh   # installs .git/hooks/pre-commit and .git/hooks/pre-push
                        # idempotent: --uninstall restores what was there before
```

On Windows, skip `install.sh` (it is the POSIX installer): `pip install
voohook` plus the [pre-commit framework](https://pre-commit.com) covers the
same ground platform-neutrally.

Or install straight from the repository:

```sh
pip install git+https://github.com/AndrewZakh/voohook.git
```

Then:

```sh
$ git checkout -b feature/login
$ echo done >> app.py && git add app.py
$ git commit -m "login form"
voohook: feature/login [feature -> origin/main]: v1.2.3 -> v1.3.3 in env.yml
voohook: libs/api-clients — unchanged, staying on 12351adf (as in master)
```

With the [pre-commit framework](https://pre-commit.com):

```yaml
repos:
  - repo: https://github.com/AndrewZakh/voohook
    rev: latest
    hooks:
      - id: voohook
      - id: voohook-push
```

`latest` is a real git tag, rolled to every release — convenient, but
mutable: for reproducible installs pin the version (`rev: v0.10.0`) or a
commit SHA.

## Philosophy

Four principles, inherited unchanged from the parent projects:

1. **The version is a declared process, not commit-message archaeology.**
   The bump kind comes from branch policy declared up front (`branch_flow`);
   everyone sees the next version before the commit exists (`--dry-run`).
2. **Semver-compliant by construction.** Regex-driven increments, the base
   never regresses, pre-release decorations survive (`v1.2.3-rc1` → `v1.2.4-rc1`).
3. **Pins and pointers travel together.** Switching a submodule is always two
   changes in one commit: the submodule itself and the `env.yml` pin.
4. **Defense in depth: hook + CI.** Local hooks are cheap prevention and can
   be bypassed (`--no-verify`, server-side Merge button); `--check` is the
   independent server-side watchdog that always is strict.

## Configuration

Everything lives in `env.yml` (submodule pins) and `version-hook.yml`
(branch flow) — same files, same fields as the parent projects; existing
configs work unchanged. Or put the whole setup in one unified
`voohook.yml` — a plain-string `version:` makes that file the master:

```yaml
# env.yml
version: v1.3.3
submodules:
  - folder: libs/api-clients
    commit_sha: "12351adf"
    lookup_branch: master
```

```yaml
# version-hook.yml — trunk-based default works with zero config
branch_flow:
  - name: main
    regex: '^(master|main)$'
    protected: true
    policy: keep
  - name: feature
    regex: '^feat(ure)?'
    target: main
    policy: increment
    bump: minor
```

```yaml
# voohook.yml — the unified form: one file, both domains
version: v1.3.3        # a string: the master version lives right here
branch_flow:           #   (a mapping keeps the section form — file/key/regex)
  - name: main
    regex: '^(master|main)$'
    protected: true
    policy: keep
  - name: feature
    regex: '^feat(ure)?'
    target: main
    policy: increment
    bump: minor
submodules:
  - folder: libs/api-clients
    commit_sha: "12351adf"
    lookup_branch: master
```

`voohook.yml` is strictly additive: the legacy `version-hook.*` names win
over it for the version domain, and `env.yml` wins over it for pins —
adopting the unified file never changes an existing repository's behavior.

A complete runnable monorepo example lives in
[examples/owlfood](examples/owlfood/README.md): three services, three
domain patterns (slug+triggers, per-service truth, slug-only), config
variants, and a walkthrough — the owl feeds the owl.

Version-file recipes per ecosystem — Cargo.toml and the Cargo.lock
stanza, `package.json` and both spots of `package-lock.json`, an
artifactId-anchored `pom.xml` (with `-SNAPSHOT` preserved),
`gradle.properties`, the SDK-style `.csproj`, CMake, a Dockerfile `ARG` —
live in [docs/mirror-recipes.md](docs/mirror-recipes.md); every recipe
is locked by a test.

Eyeball your branch lifecycle: `voohook version --graph` (Mermaid flowchart).

## Version domains — one repo, many versions

A monorepo of independently deployable services needs two levels of
versions: the **product** (the manifest — `version:` in the master file)
and each **service** (a domain). voohook bumps both from the same commit,
and the version is the pipeline's cache key — so nothing that changed may
silently keep an old label.

- **Selection by the branch-name slug** (`match`): the name declares
  intent — `feature/tooling-2/test_project_1_policy` bumps the product and
  the `test_project_1` domain, whatever files the commit touches. Anchor
  the regex to branch segments (`(^|/)test_project_1([_-]|$)`) — a bare
  word matches by substring anywhere and warns at load: generated branch
  names hit it by accident.
- **Selection by path triggers** — ordered rules over the staged paths,
  for everything the name cannot say:

  ```yaml
  triggers:
    - paths: ['^services/test_project_1/(.*/)?tests/']
      bump: ignore          # carve-outs first: tests never enter the image
    - paths: ['^services/test_project_1/']
      bump: inherited       # the directory catch-all
  ```

  Each staged file goes to the first matching rule; a *passenger* (work on
  another service your branch touched) is selected by paths and takes the
  trigger's bump kind — no magic, the config says what a path-bump means.
  The hook's own writes never classify: the master file and every
  `version_files` mirror are invisible to triggers, so a bump commit
  cannot re-trigger its domain.
- **The source of truth**: each domain's `version_files` reuse the mirror
  forms (`file`+`key` comment-preserving, `path`+`regex` spliced); the
  FIRST entry is the live base, the hand-edit channel and the
  no-downgrade floor — every entry is written. A shared `domains:` block
  in `env.yml` is the typical shape; a per-service file is the
  conflict-free alternative.
- **Convergence**: protected branches (main, the `release-s{n}` train with
  `newest: true`) catch every domain up — a service that missed the train
  converges on the integration branch.
- **Tags stay product-only**: domains travel as container image labels,
  stamped by the pipeline from `--json`.
- **Product-neutral domains** (`product_neutral: true`, D9): a test bench
  or an emulator bumps, mirrors and converges like any service, but never
  affects the product's contract — `--json` carries the flag so the
  pipeline can scope deploys without parsing paths. No behavior change
  inside voohook: what the flag means downstream is the pipeline's
  decision.
- **Declared rollback** (`rollback: true`): by default a domain never
  moves backwards — a hand-set value below the target is refused, because
  for your own semver a lower number is a typo. A domain that wraps a
  **third-party** version (`<upstream>-<revision>`, a base image pinned to
  an upstream release) declares otherwise: there a lower value is a real
  upstream rollback. On such a domain a value you stage by hand in the
  source of truth IS the truth, above or below the target — the hook never
  moves it, it only brings the mirrors in line with it (and a key edited
  by hand selects its domain on its own, so mirrors cannot go stale).
  Declared, not implied: the config says which kind of version this is.
- **`--json` is data, not policy**: `domains[]` carries `selected_by`,
  `current`, `next`, `files`, `would_change` — your pipeline decides what
  a bump means: build skip, test gating, deploy scoping.

The full contract (decisions D1–D8 with their reasons):
[docs/version-domains.md](docs/version-domains.md). The runnable example:
[examples/owlfood](examples/owlfood/README.md) — three services, three
patterns, pipeline checks for GitHub and GitLab.

## CI validator

Ready-made jobs to copy into the target repository:

- [ci/github-actions-version-check.example.yml](ci/github-actions-version-check.example.yml)
- [ci/github-actions-submodule-check.example.yml](ci/github-actions-submodule-check.example.yml)
- [ci/gitlab-ci-version-check.example.yml](ci/gitlab-ci-version-check.example.yml)
- [ci/gitlab-ci-submodule-check.example.yml](ci/gitlab-ci-submodule-check.example.yml)

Exit codes everywhere: `0` — fine (warnings allowed); `1` — blocked
(the hook would rewrite / the pin diverged / unknown branch); `2` — config problems.

### `--json` — data, not policy

`voohook version --json` prints the full verdict on stdout (human logs stay
on stderr) and pairs with any mode. Whatever a pipeline decides from a
version change — build skipping, test gating, deploy scoping — it decides
from this payload, never from voohook's policy:

```json
{
  "action": "would-update",
  "branch": "feature/tooling-2/test_project_1_policy",
  "branch_class": "feature",
  "target_branch": "master",
  "base_version": "v1.0.0",
  "version": "v1.1.0",
  "mirrors": ["pyproject.toml"],
  "domains": [
    {
      "name": "test_project_1",
      "current": "v1.0.0",
      "next": "v1.1.0",
      "base_version": "v1.0.0",
      "bump": "minor",
      "selected_by": "both",
      "files": ["env.yml", "services/test_project_1/pyproject.toml"],
      "would_change": true
    }
  ],
  "changed": false,
  "would_change": true,
  "dry_run": true
}
```

`action` is one of `update`, `would-update`, `none`, `skipped`, `error`.
`--check` is symmetric: exit 1 whenever **any level** — the product or a
domain — would bump. `product_neutral: true` appears only on domains
declared as such (D9). The domain contract itself:
[docs/version-domains.md](docs/version-domains.md).

## The edge contract

Messy reality, met halfway — the policies in one place:

| Scenario | Outcome |
|---|---|
| `env.yml` edited but not staged (submodule domain) | the **index copy wins** — it is what the commit carries; a warning carries the `git add` reminder |
| `env.yml` has unstaged edits when a bump writes it | the bump **carries them** — `auto_stage` stages the whole file; a warning says so (`env.yml` is atomic by design) |
| submodule checkout differs from the index | verdict by the **index** + a warning (`git add` the folder when the switch is intentional) |
| submodule in the index, not pinned in the config | warning — adoption debt, never a block |
| pinned folder is not a submodule in the index | block (exit 2 — config error) |
| pinned submodule not initialized | verdicts still run — they read the **index**, not the checkout |
| lookup branch missing on the remote / fetch failed | soft check skipped, a warning names the branch; the hard pin-vs-index check still runs |
| nothing pinned is touched | quiet |

### Cannot verify ≠ success

The one rule underneath: an inability to confirm state is never silent —
and where the bump itself depends on unconfirmable data, it blocks.

| Scenario | Outcome |
|---|---|
| remote unreachable while fetching the live base (version domain) | **block** — the bump kind depends on data we cannot confirm (exit 1, the failed git command is named) |
| submodule remote unreachable during pre-push | warning — the dangling check is skipped, the folder and sha are named (fail open, loudly) |
| pinned submodule not initialized during pre-push | warning — the dangling check is skipped, the init command is suggested |
| two parallel features land sequentially | **coalescing** — both claimed the same version, both land under one minor; no double bump |

### Fetch, offline, and freshness

The version hook fetches the target branches before computing the bump —
freshness is part of correctness. The measured cost on a WAN link to GitHub:
**~2.0 s** for `ls-remote --heads`, **~1.7 s** for an up-to-date `fetch`
(milliseconds on a LAN or local remote). When the remote is unreachable the
hook **blocks** rather than bumps against stale data (see above).

Escape hatches, each with its trade-off:

- `voohook version --no-fetch` — one run against the local remote-tracking
  refs;
- `git.fetch: false` in the config — always; a stale tracking ref can
  **under-bump** (the no-downgrade rule then keeps the lower number until a
  regular online commit catches up) — `git fetch` refreshes the truth;
- a repository with no origin yet skips cleanly (first local commits are not
  punished with a network error).

## Migrating from the parent projects

- `auto-version-hook` users: config files and `branch_flow` semantics are
  unchanged — swap the installed command (`auto-version-hook …` → `voohook version …`)
  and the pre-commit repo URL. The old repositories are frozen with a
  moved-to-voohook banner (v1.7.0 / v0.3.0) and stay clonable, so existing
  `rev:` pins and git-installs keep working until you switch.
- `auto-submodule` users: `submodule-hook …` → `voohook submodule …`,
  `--push` and `--check` unchanged.

## Development

```sh
python3 -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]"
pytest                  # throwaway git repos, real submodules, end to end
./scripts/install-dev-hooks.sh
./scripts/demo.sh       # live sandbox with two "developers"
```

The repository eats its own dog food: the version in [env.yml](env.yml) is
bumped by `voohook version` itself. Tasks are tracked in
[.jearless/tasks.yml](.jearless/tasks.yml); how work is organized —
branches, cards, releases — see [CONTRIBUTING.md](CONTRIBUTING.md).

The active epic — [version domains](docs/version-domains.md),
multi-component versioning for monorepos — is decided (D1–D8) and carved
into sprint 2.

## License

Licensed under the [MIT license](LICENSE).
