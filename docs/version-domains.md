# Version domains — multi-component versioning in a monorepo (top-level design)

**Status:** design draft, top-level. The entry criterion is met — a concrete
product that hurts: **Macroscada** (tocsv, poller, retention, csvsink,
emis-emulator in one repository, GitFlow with a moving integration branch
`release-s{n}`, currently `release-s3`). A detailed spec and an implementation
sprint get carved from this document; no code exists yet, by design.

## The problem

A monorepo of independently deployable services needs **two levels of
versions**:

- a **service version** — the label a container is built with (csvsink 1.7);
- a **product version** — a manifest of what the product is:
  Macroscada 1.0 = CsvSink 1.7 + Emulator 1.9 + ToCSV 1.1 + …

Bumping everything together defeats the purpose: five merged features in one
service would drag the whole matrix of unit, integration and performance
tests, and a deploy would ship five services where one changed. The wanted
mechanics:

- a commit that touches only `services/csvsink/**` bumps only the csvsink
  domain; untouched domains keep their versions;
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

## Model sketch

```yaml
# voohook.yml — the unified form, extended with domains
version: v1.0.0            # the PRODUCT master version (the manifest level)

domains:                   # the service level; absent = today's behavior
  - name: csvsink
    paths: ["services/csvsink/**"]     # touched staged paths select the domain
    product_affecting: true            # gates the product version
  - name: emis-emulator
    paths: ["services/emis-emulator/**"]
    product_affecting: false           # carries its own version, never gates
  # ... tocsv, poller, retention
```

- **Domain selection reads the git index** — the staged paths decide which
  domain(s) a commit speaks for. Index truth, not commit-message archaeology:
  the same philosophy `branch_flow` already applies to the bump kind.
- **The bump algorithm stays singular**: `branch_flow` class × live base,
  instantiated per selected domain. Coalescing and catch-up semantics carry
  over per domain.
- **`release-s{n}`** is a moving integration target. Resolution by the `{n}`
  pattern — "the newest `release-s*` that exists" — is a solved problem in
  [jearless](https://github.com/AndrewZakh/jearless) (`integration_ref`,
  tooling/66); the recipe gets borrowed, not reinvented.
- **Product version** = the manifest level: `Macroscada 1.0 = CsvSink 1.7 +
  Emulator 1.9 + ToCSV 1.1 + …`. Whether it is bumped by declaration on the
  release branch or derived from domain bumps is an open question below.
- **`--json` grows a `domains[]` section**; `--check` validates every domain
  against its live base; a repository without `domains:` behaves exactly as
  today — zero-change back-compat, the same way `voohook.yml` itself is
  additive.

## Open questions (the detailed spec must answer)

1. **Manifest authorship** — is the product version bumped by a human
   decision on the release branch (the "major is a human decision" principle
   extended), or derived (max/aggregated) from domain versions?
2. **Cross-domain propagation** — when a service depends on another (poller
   reads csvsink's output?), does a dependency bump force a dependent bump?
3. **Tag scheme** — `csvsink/v1.7.0` component tags + product `v1.0.0`, and
   how the release pipeline rolls them.
4. **Mirrors per domain** — `version_files` today serves one master; domains
   need per-domain mirrors (a service's `pyproject.toml`/image tag source).
5. **CI granularity** — what `voohook --check` reports per domain, and how a
   target repo scopes test jobs by changed domains (the Macroscada payoff).
6. **GitFlow corner** — hotfix `patch/*` bypassing `release-s{n}`: which
   domains does a hotfix bump, and what does the catch-up do on the
   integration branch?

## Non-goals

- Replacing package managers or their versioning; voohook reads and writes
  declared YAML masters and text mirrors, nothing else.
- A release orchestrator (environments, approvals, rollouts) — the pipeline
  stays "tag + release notes + pins honest".
- Dependency resolution between services; that is the package manager's and
  the pipeline's job.
- Any interpretation of commit messages. Ever.

## Relation to sprint 1 (operation reliability)

The stabilization sprint is not a detour from this epic — three of its cards
lay the epic's rails:

- **core/4** (cannot-verify semantics) writes invariants every future domain
  inherits;
- **cli/3** (config transparency) builds the effective-source report in a
  domain-keyed shape, so domains extend a map instead of rewriting a
  mechanism;
- **submodule/2** (edge contract) locks the "git index is the truth"
  discipline that domain selection itself runs on.

Sprint 1 ships first; the detailed spec of this document follows, then the
implementation sprint gets carved from it.
