# Version domains — multi-component versioning in a monorepo

**Status:** decided (2026-12-06). The six open questions of the draft are
closed — the contract below is what sprint 2 implements. The entry criterion
held: a concrete product that hurts — **test_product** (test_project_4, test_project_3,
test_project_5, test_project_1, test_project_2 in one repository, GitFlow with a moving
integration branch `release-s{n}`, currently `release-s3`).

## The problem

A monorepo of independently deployable services needs **two levels of
versions**:

- a **service version** — the label a container is built with (test_project_1 1.7);
- a **product version** — a manifest of what the product is:
  test_product 1.0 = TestProject1 1.7 + TestProject2 1.9 + TestProject4 1.1 + …

Bumping everything together defeats the purpose: five merged features in one
service would drag the whole matrix of unit, integration and performance
tests, and a deploy would ship five services where one changed. The wanted
mechanics:

- a commit for one service bumps only that service's domain; untouched
  domains keep their versions;
- tests and deploys scope themselves to the changed domains;
- the product version aggregates the manifest — and some domains are
  **product-neutral** (whether the emulator changed does not affect the
  product's ingest contract).

The monorepo itself is an economic decision, not an aesthetic one: one
repository means one administrator burden, one secrets surface, one pipeline
with cross-service checks. The "one service = one repo" fashion pushes that
cost out of the picture — and everything pushed out of the picture comes back
as an invoice.

## The landscape (why this is a gap, not a wheel)

| Tool | Ecosystem | Per-component | Source of truth | Product manifest | Branch flow | Hooks+CI |
|---|---|---|---|---|---|---|
| Nx release | JS | yes (`independent`) | dependency graph + plans | no | partial | CI |
| Lerna | JS | yes (fixed/independent) | commit archaeology | no | no | CI |
| Changesets | JS | yes | intent files | no | no | CI |
| Rush | JS | yes (`rush change`) | change files | no | no | CI |
| release-please | multi | yes (`packages` config) | commit archaeology | no | no | CI |
| GitVersion | .NET | **no** (one per repo; open issue #1268) | computed from history | no | yes (its roots) | CI |
| Nerdbank.GitVersioning | .NET | yes (per-directory `version.json`) | git history + file | no | GitHub Flow at best | build |
| Bazel stamping | multi | partially (manual `version.bzl`) | repo-wide build status | no | no | build |
| package-manager native | own | yes | the package manager | no | no | — |
| **voohook (this design)** | multi, YAML | **yes (domains)** | **declared `branch_flow`** | **yes** | **yes (incl. `release-s{n}`)** | **hook + `--check`** |

The world solved per-package versioning for JS package managers and commit
archaeologists. Nobody publishes versions as a **declared branch-driven
process** with a product-level manifest, language-agnostic, enforced by a
pre-commit hook and an independent CI check. That intersection is this
design's slot.

## The decided contract

Eight decisions, each with its reason. The numbering survives into the
implementation cards and the test matrix.

**D1 — the product version keeps its rhythm.** The product master is bumped
by exactly today's semantics: `branch_flow` class × live base, coalescing
and no-downgrade included. Domains do not redefine versioning; they multiply
a proven one. A repository without `domains:` behaves byte-identically to
today — the additive rule `voohook.yml` itself follows.

**D2 — a domain is selected by the branch-name slug.** Each domain declares
`match` — a regex over the branch name. A branch matching several domains
bumps all of them; a branch matching none bumps the product only. The branch
name is the declared intent — the same truth `branch_flow` already reads —
not the diff contents. The draft's paths-based selection was replaced in the
talks: the index says what changed, the name says what the work is for.
test_product's own case: `feature/tooling-2/test_project_1_ingestion_policy` bumps
the product minor (the `feature` class) and the test_project_1 domain (the slug) —
whatever files the commit touches.

**D3 — `version_files` per domain; the first element is the source of
truth.** The live base is read from the FIRST entry; every entry is written.
The first element is also the hand-edit channel: a human may set a domain
version forward by editing it directly, and the no-downgrade rule guards the
floor. The typical shape: the first entry is the domain's key in the shared
master file (`env.yml` → `domains.test_project_1`), the rest are text mirrors — a
service's `pyproject.toml`, an image-label source file. Key-mirrors are a
global mechanism (core/5): `key` beside `regex`, available to the product
version too.

*The conflict trade-off.* A shared `domains:` block means parallel features
for the same service touch adjacent lines — git conflicts on merge that a
human resolves (the hook re-checks the result). When that friction bites,
the alternative shape is per-service truth: the FIRST entry a file of the
service's own (`services/test_project_1/release.yml`), with `env.yml` carrying
only the product version. The config already allows both; this is a
documented choice, not a mechanism.

**D4 — bumps inherit; overrides are explicit.** `bump: inherited` is the
default: the domain inherits the bump kind of the matched `branch_flow`
class. A domain may override (`bump: patch` on a churny service that rides
feature branches) — the override is per domain, declared, visible in the
config.

**D5 — the GitFlow corners.**

- *Hotfix:* a hotfix branch bumps the product patch and the patch of every
  domain its slug names. Two services hotfixed in one branch — both bump;
  the team decides the branch, the config decides nothing new.
- *Feature-in-patch:* a feature for one service inside a patch window rides
  a feature branch merged into the patch branch. The class decides the bump
  kind, the slug decides the domains — no new mechanism.
- *`release-s{n}`:* protected, `policy: keep` — like main. A domain that
  missed the train catches up on the integration branch: per-domain
  catch-up, the same convergence the product version already has. Several
  coexisting integration branches resolve to the newest — the class flag
  `newest: true` (natural order, release-s9 < release-s10), the recipe
  jearless solved as `integration_ref` (tooling/66), borrowed, not
  reinvented.

**D6 — dependencies are a non-goal.** No propagation: when test_project_3 consumes
test_project_1's contract, test_project_3's author decides whether test_project_3 re-declares a
bump. The manifest is data; resolution belongs to package managers and
pipelines. This "no" is a product boundary, not a missing feature.

**D7 — git tags stay product-only.** No `test_project_1/v1.7.0` component tags.
Domain versions live in the master file (the manifest) and travel as
container image labels; `test_product 1.0 = TestProject1 1.7 + TestProject2 1.9 +
TestProject4 1.1` is read from the file, not from the tag namespace.

**D8 — `--json` is data, not policy.** `voohook version --json` grows a
`domains[]` section (name, current, next, files, the would-bump verdict);
`--check` is symmetric — any level (product or domain) that would bump
exits 1. What a domain bump means downstream — build skip when the version
did not move, test gating when it did, deploy scoping to the single changed
service in helm or compose — consumes the json and the manifest diff.
voohook reports; the pipeline decides.

## The configuration shape

Schematic — the exact key set is finalized by core/5 (key-mirrors) and
core/6 (the engine):

```yaml
# voohook.yml — the test_product shape
version: v1.0.0                    # the product master
branch_flow:                       # trunk, feature, hotfix, integration …
  - name: integration
    regex: '^release-s\d+$'        # the moving train: release-s3, release-s4…
    newest: true                   # several existing resolve to the newest
    protected: true
    policy: keep
  # …
domains:
  - name: test_project_1
    match: 'test_project_1'               # the branch-name slug
    bump: inherited                # the default; an override is explicit
    version_files:                 # FIRST = the source of truth
      - file: env.yml
        key: domains.test_project_1
      - path: services/test_project_1/pyproject.toml
        regex: '^version = "(?P<major>\d+)\.(?P<minor>\d+)\.(?P<patch>\d+)"$'
  - name: test_project_2
    match: 'test_project_2'
    version_files:
      - file: env.yml
        key: domains.test_project_2
```

## The test matrix

| # | Case | Expected |
|---|---|---|
| 1 | no `domains:` section | byte-identical behavior to today (back-compat) |
| 2 | branch matches no slug | product-only bump |
| 3 | branch matches two slugs | both domains bump; the product per its class |
| 4 | `feature/tooling-2/test_project_1_ingestion_policy` | product minor + the test_project_1 domain |
| 5 | first `version_files` entry ahead of a mirror | the live base comes from the first; all entries are written |
| 6 | hand-edit of the first entry, forward | honored — the hand-edit channel |
| 7 | hand-edit backward | refused — the no-downgrade rule, per domain |
| 8 | a domain behind the integration branch | catch-up on `release-s{n}`, not a skip |
| 9 | a hotfix naming one slug | product patch + that domain's patch |
| 10 | `--check`, any level would bump | exit 1, the level named |
| 11 | `--json` | `domains[]`: current, next, files, verdict per domain |
| 12 | unknown key in a domain entry | exit 2, the key named (config error) |
| 13 | a slug matches, `version_files` is empty | exit 2 — a domain must declare its source of truth |

## Non-goals

- Replacing package managers or their versioning; voohook reads and writes
  declared YAML masters and text mirrors, nothing else.
- A release orchestrator (environments, approvals, rollouts) — the pipeline
  stays "tag + release notes + pins honest".
- Dependency resolution between services (D6): propagation by declaration,
  never by inference.
- A component tag namespace (D7): one tag per release, the product's.
- Any interpretation of commit messages. Ever.

## Implementation map (sprint 2)

- **core/5 — key-mirrors:** `version_files` entries with `key` (and an
  optional `parse_regex`) beside regex mirrors — a global mechanism the
  domains consume.
- **core/6 — the domain engine:** slug selection, per-domain bump and
  catch-up, first-mirror-is-source semantics.
- **cli/4 — the surface:** the `--json` `domains[]` section and the
  symmetric `--check`.
- **planning/1** carried this spec, the registry carve and the sprint plan —
  the first task of the sprint is planning the sprint.

## Relation to sprint 1 (operation reliability)

The stabilization sprint laid this epic's rails: **core/4** (cannot-verify
semantics) wrote the invariants every domain inherits; **cli/3** (config
transparency) built the effective-source report in a domain-keyed shape;
**submodule/2** (edge contract) locked the "git index is the truth"
discipline that domain selection runs on.
