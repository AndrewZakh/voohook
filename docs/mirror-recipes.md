# The mirror cookbook — version files across ecosystems

`version_files` mirrors the master version into any text file: a `path`
plus a `regex` whose **named groups** (a subset of the master's
`parse_regex` groups) are spliced in place, the first match unless
`replace_all`; YAML keys use the `file`+`key` form. Three rules hold
everywhere:

1. **The hook owns only the version lines** (span-aware, core/12): the
   rest of the file is yours — dependencies, build config, `RUN` lines
   survive every bump untouched, and a real edit to them classifies as
   work when the file is also a trigger path. A version line is the
   hook's under either of its forms — the regex match, or the same
   literal prefix with a version-shaped tail — so changing only the tag's
   format is not work.
2. **Everything outside the groups is decoration and survives** — a
   `-SNAPSHOT` suffix, quotes, commas, the `v` of the master's own
   format never leak into the mirror.
3. **Every recipe below is locked by a test**
   ([tests/version/test_mirror_recipes.py](../tests/version/test_mirror_recipes.py))
   against a realistic fixture with the real hook — the cookbook cannot
   rot.

In the entries below `NUM` is short for
`(?P<major>\d+)\.(?P<minor>\d+)\.(?P<patch>\d+)` — adjust the groups to
your scheme (`parse_regex` of the source of truth defines them).

## Python

```yaml
version_files:
  - path: pyproject.toml
    regex: '^version = "NUM"$'
```

`setup.cfg` (`^version = NUM$`) and a bare `VERSION` file
(`^NUM$`) work the same way.

## Rust — Cargo.toml and the lock stanza

```yaml
version_files:
  - path: Cargo.toml
    regex: '^version = "NUM"$'
  - path: Cargo.lock
    regex: 'name = "shipper"\nversion = "NUM"'
```

The lock entry spans two lines — the hook owns both (a multi-line match
covers all of its lines), `cargo build --locked` stays green, and the
stanza anchor (`name = "crate"`) is exact: dependencies never carry a
`name =` line of their own, so they cannot be hit. A workspace with
several crates declares one lock entry per crate. The lockfile format
header (`version = 4`) is not touched.

## Node — package.json and the two spots of package-lock.json

```yaml
version_files:
  - path: package.json
    regex: '^  "version": "NUM",?$'
  - path: package-lock.json
    regex: '^  "version": "NUM",?$'          # the root spot (2-space)
  - path: package-lock.json
    regex: '^      "version": "NUM",?$'      # packages."" (6-space, first)
```

npm writes the package's version **twice** in the lock: at the root and
inside `packages.""`. The indent anchors keep them apart — and the
second entry relies on **first-match** semantics (the default): the
self-package entry is the first 6-space `"version"` in npm's layout, so
dependency versions deeper in the file are never rewritten. pnpm and
Yarn workspaces keep the version in the workspace root's
`package.json` only — one entry, no lock mirroring.

## Java — Maven and Gradle

```yaml
version_files:
  - path: pom.xml
    regex: '<artifactId>shipper</artifactId>\s*<version>NUM'
  - path: gradle.properties
    regex: '^version=NUM$'
```

The Maven entry is anchored by the project's own `artifactId`, so the
**parent's** `<version>` (a different `artifactId` above it) is never
touched. The `-SNAPSHOT` suffix sits outside the groups and survives
every bump (`0.5.0-SNAPSHOT -> 1.3.3-SNAPSHOT`). Multi-module builds:
one entry per module's `pom.xml`.

## C# — the SDK-style csproj

```yaml
version_files:
  - path: Shipper.csproj
    regex: '^    <Version>NUM</Version>$'
```

The `<Version>` property inside `<PropertyGroup>`; `TargetFramework`
and everything else stays.

## C/C++ — the CMake project version

```yaml
version_files:
  - path: CMakeLists.txt
    regex: '^project\([^)]*VERSION NUM'
```

Anchored at `project(` — the `VERSION 3.16` of
`cmake_minimum_required` cannot false-match. Meson's `version: '…'`
and a `#define APP_VERSION "…"` header line are plain one-line regexes
of the same shape.

## Docker base images — a `VERSION` carried in an ARG

```yaml
version_files:
  - path: build/docker/shipper/Dockerfile
    regex: '^ARG APP_VERSION=NUM$'
```

The shape of the adoption that taught voohook span-aware invisibility:
the Dockerfile is both the mirror and the image's code — the `ARG` line
is the hook's, every other line is yours and classifies as work. For
upstream-tracking base images (`3.1.7-2` = upstream-revision) declare
custom groups in the source of truth's `parse_regex` and use them in
the `ARG` regex — see
[version-domains.md](version-domains.md) for the domain machinery. The
dotted `upstream` group orders component-wise (`3.1.8-1` > `3.1.7-3`),
so a hand-set upstream move survives the no-downgrade floor; it cannot
be bumped — the upstream moves by hand, the revision by the hook.

**Rolling an upstream back.** A hand-set upstream move *forward* is
honoured everywhere. A move **backwards** (`3.1.7-2` → `3.1.6-1`) is
refused by default — the no-downgrade rule reads a lower value as a typo.
For a base image that is wrong: the upstream itself rolled back. Declare
it on the domain:

```yaml
domains:
  - name: test_project_1
    rollback: true
```

Then a value you stage by hand in the source of truth is the truth in
either direction: the hook leaves the key alone and only brings the
mirrors (`ARG CONTENT_VERSION=…`) in line with it. Edit the key and the
`ARG` lines of the image in the same commit; the gate is green once they
agree. Without the flag the behaviour is unchanged.

**Adopting and migrating.** The first commit that declares a domain is a
declaration, not a bump: seed the key with the value that is already
deployed and the hook leaves it alone — the adoption merge request passes
the gate. To change the tag FORMAT later (`3.1.7` → `3.1.7-1`), move the
key **and** every mirror to the new format in the same commit: the hook
never rewrites a mirror its regex cannot read, so a mirror left in the
old format blocks loudly as soon as the image itself changes. A mirror
line whose only change is the format is still the version line — it is
not classified as work.

## Go

Go carries no version file by convention (`-ldflags` at build time). If
you keep one anyway, it is a one-line regex like any other:

```yaml
version_files:
  - path: version.go
    regex: 'const Version = "NUM"$'
```
