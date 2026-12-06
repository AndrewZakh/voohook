# Adoption — flipping the forest to voohook

**Status:** sprint 3's paper (planning/2). The census: three trees on the
frozen parent ([jearless], [milkcow], [devops] — all `auto-version-hook`
consumers) and one designed-for ([Macroscada]). The flip is a swap, not a
migration: configs are read unchanged, semantics are inherited, the parents
stay clonable for old `rev:` pins.

## The flip recipe (an avh consumer → voohook)

1. **Install**: `pip install voohook` (PyPI ≥ 0.15.0; same Python 3.11+
   floor). The old `auto-version-hook` package can stay installed — the
   hooks below decide what runs.
2. **Config: nothing changes.** `version-hook.yml` / `.version-hook.yml` /
   `env.yml` are read with the same names, same fields, same semantics.
   Renaming to the unified `voohook.yml` is optional and additive — do it
   later, or never.
3. **Swap the entry points**:
   - hook-wrapper installs (`install.sh` users): re-run voohook's
     `scripts/install.sh` — it recognizes foreign hooks, backs them up, and
     `--uninstall` restores; `auto-version-hook …` command → `voohook
     version …`.
   - pre-commit framework users: `repo:` →
     `https://github.com/AndrewZakh/voohook`, ids `voohook` +
     `voohook-push`, `rev:` pinned (`v0.15.0`) or the rolling `latest`.
4. **CI**: replace the avh validator job with the
   [`ci/` example](../ci/) for your forge (pinned version), or the combined
   `voohook --check`.
5. **Verify**: `voohook --check --branch <branch>` green on a PR; the first
   feature commit after the flip bumps exactly as avh would have.

## The Macroscada pilot (the domain engine's first live run)

The acceptance is experiential, not just green CI — the friction is the
deliverable:

- **Config sketch** (from [docs/version-domains.md](version-domains.md),
  D1–D8): the product master stays `env.yml: version`; `csvsink` becomes
  the first domain — `match: csvsink`, `version_files` with
  `env.yml → domains.csvsink` first (the shared-block shape; the
  per-service-file fallback is one config edit away if merge friction
  bites); `release-s{n}` rides the protected `newest: true` integration
  class.
- **Watch for**: the first domain bump landing on a feature branch; the
  catch-up on the integration branch; the merge-conflict surface of the
  shared `domains:` block under parallel features; whether `--json
  domains[]` answers the pipeline's build-skip question out of the box.
- **Feedback loop**: everything learned lands back in
  [docs/version-domains.md](version-domains.md) — the spec stays the living
  contract.

## The 1.0.0 gate

After the flips and the pilot: decide 1.0.0. The philosophy is unchanged —
a major is an explicit human decision — but the trigger is now concrete:
the first external consumers of the config format and the `--json`
contract are standing on them. Freeze what 0.x taught us; break nothing
that four trees already ride.

[jearless]: https://github.com/AndrewZakh/jearless
[milkcow]: https://github.com/AndrewZakh/milkcow
[devops]: https://github.com/AndrewZakh/devops
[Macroscada]: docs/version-domains.md#the-problem
