# Version domains — multi-component versioning in a monorepo

**Status:** decided (2026-12-06; D2b amended 2026-12-08). The six open
questions of the draft are closed — the contract below is what sprint 2
implements, with D2b carved for sprint 3. The entry criterion held: a
concrete product that hurts — **test_product** (test_project_4, test_project_3,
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

*Anchor hygiene (2026-12-15, issue #81).* The intent channel assumes names
written by humans; generated names (task slugs) carry dictionary words that
collide by substring — `…-backlog-shipper-implem` matched `shipper`. A bare
`match` (no regex metacharacters) therefore warns at load: anchor it to
branch segments — `(^|/)shipper([_-]|$)` matches `feature/shipper-security`
but not `…-backlog-shipper-implem` — or go path-only (omit `match`; D2b).
This was decided over the alternative — gating the slug by the changeset
(`slug ∩ paths`) — which would gut the intent channel: for a domain with
triggers the slug would add nothing over paths, and a strategy branch for
a service (matrix case 4) could never bump it.

**D2b — path triggers: the passenger amendment (2026-12-08).** A work branch
often carries **passengers** — work started on test_project_3 had to retouch
test_project_1 slightly. Slug selection is structurally blind to them, and
since the domain version is the pipeline's cache key (D8: build skip when the
version did not move), a missed passenger means stale code shipping under an
old version label. A domain may therefore declare an ordered list of
**triggers** — path rules with an effect, the exact idiom `branch_flow`
uses for names:

1. **Classification**: every staged file is classified by the FIRST trigger
   whose regex matches its repo-relative path (anchored `re.search`;
   regexes, not globs). Order is priority — carve-outs (tests, assets)
   come before the directory catch-all, and a shadowed rule draws the
   same warning `branch_flow` already emits for class ordering.
   **Hook-written lines are invisible to the classifier**: the master file
   and every `version_files` entry — the product's and every domain's —
   are excluded from classification only up to the LINES the hook owns:
   a text mirror's match lines (a multi-line match — a Cargo.lock stanza
   — covers all of its lines), a key mirror's YAML key line. A file
   whose staged change consists solely of those lines is the bump's
   *output*, not evidence of service work (the #75 feedback loop stays
   cut); any other staged line in such a file — a dependency added in a
   mirrored `pyproject.toml`, a `RUN` in a mirrored Dockerfile — is
   human work and classifies. A hand edit of only the version value is
   the catch-up channel, not work: it stays invisible. Anything
   unresolvable counts as human work — the classifier errs loud. The
   slug channel is unaffected: intentional work that happens to touch
   only a mirror rides a named branch.
2. **Selection** stays the D2 union: slug ∪ paths. A domain is
   path-selected iff at least one staged file lands in a non-`ignore`
   trigger. Shared root-level files match no domain's triggers — the
   product covers them, which is exactly the intent. A domain may omit
   `match` altogether (**path-only**): it never selects by name — the
   shape sibling-image directories want, where slugs collide by
   substring; omitting both `match` and `triggers` is a config error
   (a domain that can never be selected).
3. **The bump kind**: slug-selected — the class kind (or the domain's
   `bump:` override); the name declares importance. Path-only selected —
   the kind of the EARLIEST non-ignore trigger that matched
   (`bump: inherited` resolves against the branch class, `bump: patch`
   makes every passenger a patch, `bump: ignore` carves files out).
   No magic: what a path-bump means is written in the config. On an
   **ignore-class** branch (the class that keeps the *product* untouched)
   an explicit trigger effect still writes — the config said what the
   path-bump means — while `inherited` has no class kind to take there
   and stays silent; and no domain is ever written backwards: a hand
   bump (the D3 hand-edit channel) survives any branch.
4. **Convergence untouched** (D5): triggers only sharpen selection on
   work branches; the integration train still catches up the whole
   manifest. Convergence is the *keep* classes; an ignore-class branch
   bumps a domain only through an explicit trigger effect and forces
   nothing.
5. **Back-compat**: a domain without `triggers:` behaves exactly as D2.
6. **Rot is loud**: regexes compile at load (exit 2); an include trigger
   matching no tracked file warns "has the service moved?" on every run
   (a renamed directory cannot rot silently); a domain of only-ignore
   triggers is a config error. `--dry-run` and `--json` report per domain
   `selected_by: slug | paths | both` with the fired trigger's index.

**D3 — `version_files` per domain; the first element is the source of
truth.** The live base is read from the FIRST entry; every entry is written.
The first element is also the hand-edit channel: a human may set a domain
version forward by editing it directly, and the no-downgrade rule guards the
floor — a hand-set value BELOW the target is refused. That refusal is a
typo guard, and it has one declared exception (below). The typical shape:
the first entry is the domain's key in the shared
master file (`env.yml` → `domains.test_project_1`), the rest are text mirrors — a
service's `pyproject.toml`, an image-label source file. Key-mirrors are a
global mechanism (core/5): `key` beside `regex`, available to the product
version too.

*A declared rollback (2026-12-16, issue #108).* Not every domain version is
the team's own. A domain can wrap a **third-party** version —
`<upstream>-<revision>`, a base image pinned to an upstream release — and
there a value BELOW the target's is a legitimate edit: the upstream itself
rolled back. Such a domain declares it:

```yaml
domains:
  - name: test_project_1
    rollback: true            # the version may move BACKWARDS by hand
    version_files:
      - file: env.yml
        key: domains.test_project_1
```

On a `rollback` domain a value staged **by hand** in the source of truth IS
the truth, whatever its order against the target: the hook never moves the
source, it only makes the mirrors equal to it. The hand-set source selects
the domain by itself — no trigger is needed — so a key edited alone no
longer leaves its mirrors stale. Without the flag nothing changes: a
hand-set lower value is still refused, because for a team's own semver a
lower value is a typo, not a rollback. Declared, not implied — the config
says which kind of version this is. The product version has no such flag:
a product never rolls back.

*First adoption is a declaration, not a bump (2026-12-15, issue #104).*
When the target gives no anchor for a domain, the local value IS the anchor:
the hook leaves it alone on the adoption commit and syncs the mirrors to it.
"No anchor" is two states — the target carries no value for the domain yet,
or a value the declared format cannot read while the working tree already
speaks the new one (the branch IS the format migration). The seed is never
bumped: it used to be re-bumped on every run until the merge, and the CI
gate — which stages the merge request as `HEAD := target` — could not pass
the adoption diff at all. A value that parses nowhere (target and tree both
unreadable) still blocks loudly; so does a text mirror the regex cannot
match — the hook never rewrites what it cannot read. Hence the recipe for a
format migration: move the key AND the mirror to the new format in the same
commit. A mirror line is the hook's when EITHER of its forms matches: a line
under the mirror's literal prefix with a version-shaped tail is the version
line whatever the tag format, so a format-only change (`3.1.7` → `3.1.7-1`)
is not classified as work.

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

**D9 — product-neutral domains (2026-12-11).** The preamble's promise made
law: some services never affect the product's contract — the emulator, the
test bench. A domain may declare `product_neutral: true`; it bumps, mirrors,
converges and is gated exactly like any other domain (no D1 surgery — the
product's rhythm stays the branch classes), but `--json` carries the flag so
the pipeline can scope deploys without parsing paths. Presence-as-signal:
the field appears (true) only on domains declared neutral. What the flag
means downstream — skip the product image, skip the deploy, nothing at all —
is the pipeline's decision: data, not policy (D8). A neutral-only change on
a work branch still bumps the product per its class; the flow discipline
(chore/tech classes) is the existing tool for "this must not release".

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
    match: '(^|/)test_project_1([_-]|$)'  # the slug, segment-anchored
    bump: inherited                # the default; an override is explicit
    triggers:                      # D2b: ordered, first match wins per file
      - paths: ['^services/test_project_1/(.*/)?tests/']
        bump: ignore               # tests never enter the image
      - paths: ['^services/test_project_1/']  # the directory = the service
        bump: inherited            # a passenger of a feature branch → minor
    version_files:                 # FIRST = the source of truth
      - file: env.yml
        key: domains.test_project_1
      - path: services/test_project_1/pyproject.toml
        regex: '^version = "(?P<major>\d+)\.(?P<minor>\d+)\.(?P<patch>\d+)"$'
  - name: test_project_2
    match: '(^|/)test_project_2([_-]|$)'
    product_neutral: true            # D9: the emulator — never affects the
                                     # product's contract; --json carries it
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
| 7 | hand-edit backward | refused — the no-downgrade rule, per domain (see 39 for the declared exception) |
| 8 | a domain behind the integration branch | catch-up on `release-s{n}`, not a skip |
| 9 | a hotfix naming one slug | product patch + that domain's patch |
| 10 | `--check`, any level would bump | exit 1, the level named |
| 11 | `--json` | `domains[]`: current, next, files, verdict per domain |
| 12 | unknown key in a domain entry | exit 2, the key named (config error) |
| 13 | a slug matches, `version_files` is empty | exit 2 — a domain must declare its source of truth |
| 14 | no `triggers:` on any domain | byte-identical behavior to D2 (back-compat) |
| 15 | no slug, the diff touches one domain's code | path-selected, the trigger's kind |
| 16 | slug names A, the diff touches A and B | A by slug; B as a passenger (trigger kind) |
| 17 | tests-only diff inside a domain | no domain bump; the product per its class |
| 18 | code + tests staged together | tests classified `ignore`, the code fires |
| 19 | a broad trigger before its carve-out | shadow warning at load |
| 20 | an include trigger matches zero tracked files | runtime "has it moved?" warning |
| 21 | a domain of only-ignore triggers | exit 2 |
| 22 | a bump-only commit (master and mirrors staged, no code) | no path selection — the feedback loop is cut |
| 23 | a mirror staged beside code | the code fires; the mirror does not |
| 24 | a slug branch stages only mirrors | selected by slug alone |
| 25 | a path-only domain (no `match`), the diff touches its code | path-selected, the trigger's kind — the name is blind |
| 26 | a domain declares neither `match` nor `triggers` | exit 2 — it can never be selected |
| 27 | an ignore-class branch, the trigger names an explicit kind | the domain bumps with it; the product untouched |
| 28 | an ignore-class branch, the trigger says `inherited` | no domain bump — nothing to inherit |
| 29 | a hand bump ahead on an ignore-class branch | survives — a domain is never written backwards |
| 30 | a real change inside a mirror file (a dependency, a Dockerfile `RUN`) | the file classifies — the passenger is not missed |
| 31 | a hand edit of only the version value in a mirror | invisible — the catch-up channel is not work |
| 32 | a bare-word `match` (no regex metacharacters) | load warning: anchor it or go path-only |
| 33 | a hand-set upstream bump (a dotted group) ahead of base + revision | survives — dotted groups order component-wise |
| 34 | first adoption: the target carries no value, the seed is staged | declared, not bumped — the same index is stable on every run |
| 35 | the adoption merge request, staged `HEAD := target`, after the hook | the gate passes |
| 36 | only the tag FORMAT of a mirror line changes (`3.1.7` → `3.1.7-1`) | not work — the domain does not fire |
| 37 | a format migration: the target's value does not parse, the tree's does | declared — the branch is the migration |
| 38 | the key migrated, the mirror left in the old format, plus a real change | exit 1 — the hook does not rewrite what it cannot read |
| 39 | `rollback: true`, a hand-set value BELOW the target (an upstream rollback) | kept — the hand value is the truth; only the mirrors are written |
| 40 | `rollback: true`, the source of truth edited by hand, nothing else touched | the domain is selected by that alone; the mirrors follow the hand value |
| 41 | no `rollback`, the same hand-set lower value | refused — the computed bump wins, as in case 7 |
| 42 | `--check` when only mirrors would be synced | names the value the mirrors must get (the hand value), not the target's |

## Non-goals

- Replacing package managers or their versioning; voohook reads and writes
  declared YAML masters and text mirrors, nothing else.
- A release orchestrator (environments, approvals, rollouts) — the pipeline
  stays "tag + release notes + pins honest".
- Dependency resolution between services (D6): propagation by declaration,
  never by inference.
- A component tag namespace (D7): one tag per release, the product's.
- Any interpretation of commit messages. Ever.

## Implementation map

Sprint 2 (version domains):

- **core/5 — key-mirrors:** `version_files` entries with `key` (and an
  optional `parse_regex`) beside regex mirrors — a global mechanism the
  domains consume.
- **core/6 — the domain engine:** slug selection, per-domain bump and
  catch-up, first-mirror-is-source semantics.
- **cli/4 — the surface:** the `--json` `domains[]` section and the
  symmetric `--check`.
- **planning/1** carried this spec, the registry carve and the sprint plan —
  the first task of the sprint is planning the sprint.

Sprint 3 (domain versioning, part 2):

- **core/7 — the triggers engine:** D2b — staged-file classification,
  slug∪path selection, the shadow and zero-match audits, `selected_by`.
- **docs/6 — owlfood:** the example monorepo (`test_project_1/2/3`)
  exercising the whole contract — the public, demonstrable proof.
- **planning/2** carried the D2b amendment, the closed-name scrub, the
  carve and the sprint plan.

- **planning/2** carried the D2b amendment, the closed-name scrub, the
  carve and the sprint plan.

Follow-up wave (adoption friction-log, 2026-12-10 — no sprint, one card
per fix):

- **core/8 — mirrors invisible to triggers:** the D2b feedback-loop fix —
  the classifier never sees the hook's own output; matrix cases 22–24.
- **core/10 — path-only domains:** `match` optional when triggers are
  declared — name-blind selection for sibling-image directories; matrix
  cases 25–26.
- **core/11 — ignore-class branches:** explicit trigger effects write
  while the product stays untouched; no domain is ever forced backwards
  (a hand bump survives); matrix cases 27–29.
- **core/12 — span-aware invisibility:** hook-written means the LINES the
  hook owns, not the whole file — a real change inside a mirror file
  classifies again (the #83 over-correction of #75); matrix cases 30–31.
- **core/13 — anchored-match hygiene:** a bare `match` warns at load
  (the #81 substring trap); owlfood and the config shape teach the
  anchored form; matrix case 32.
- **core/14 — compound numeric groups:** a dotted group value orders
  component-wise; matrix case 33.
- **core/15 — first adoption is a declaration:** the seed is the anchor,
  a format migration declares itself, a mirror line is the hook's when
  either form matches; matrix cases 34–38.
- **core/16 — a declared rollback:** `rollback: true` on a domain wrapping
  a third-party version — a hand-set value is the truth above or below the
  target, and a hand-set source selects its domain; matrix cases 39–42.

Runnable end to end in [examples/owlfood](../examples/owlfood/README.md);
the matrix cases 14–32 are enforced by `tests/version/test_triggers.py`,
the domain engine cases (1–13, 34–42) by `tests/version/test_domains.py`,
case 33 by `tests/version/test_versions.py` (the ordering) and
`tests/version/test_domains.py` (end to end), the example configs by
`tests/version/test_example_configs.py`.

## Relation to sprint 1 (operation reliability)

The stabilization sprint laid this epic's rails: **core/4** (cannot-verify
semantics) wrote the invariants every domain inherits; **cli/3** (config
transparency) built the effective-source report in a domain-keyed shape;
**submodule/2** (edge contract) locked the "git index is the truth"
discipline that domain selection runs on.
