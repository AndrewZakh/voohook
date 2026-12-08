# owlfood — the example monorepo

The owl feeds the owl: a miniature three-service monorepo exercising the
whole [version-domains contract](../../docs/version-domains.md) — slugs,
path triggers, passengers, mirrors, the moving integration train. Every
name here is fictional; every behavior is real voohook.

## The three services, the three patterns

| Service | Source of truth | Selection | Extras |
|---|---|---|---|
| `test_project_1` | shared block (`env.yml` → `domains.test_project_1`) | slug + **triggers** (tests carved out) | a v-less text mirror (`pyproject.toml`) |
| `test_project_2` | **its own file** (`services/test_project_2/release.yml`) | slug | the conflict-free shape |
| `test_project_3` | shared block | slug only | the D2 back-compat shape |

The shared root `Dockerfile` belongs to no domain — change it and only the
**product** version moves.

## Try it

```sh
cp -r examples/owlfood /tmp/owlfood && cd /tmp/owlfood
git init -b main && git add -A && git commit -m "seed the monorepo"

# the hook needs an origin with the seed (the live base comes from there)
git init --bare ../owlfood-origin.git
git remote add origin ../owlfood-origin.git
git push -u origin main

pip install voohook
voohook version --graph        # the branch lifecycle, drawn
```

Now feed the owl:

```sh
# 1. the named feature: slug + code both speak for test_project_1
git checkout -b feature/test_project_1-greeting
echo 'print("hello again")' >> services/test_project_1/app.py
git add services/test_project_1/app.py
git commit -m "greet harder"
#   -> product v1.0.0 -> v1.1.0, domain test_project_1 v1.2.0 -> v1.3.0,
#      and pyproject.toml renders 1.3.0 (the v-less mirror)

# 2. the passenger: a branch for one service, a retouch of another
git checkout main && git checkout -b feature/test_project_3-tooling
echo 'print("hi")' >> services/test_project_1/app.py
git add services/test_project_1/app.py
git commit -m "retouch the neighbor"
#   -> test_project_1 rides along: selected_by "paths", bump inherited

# 3. the silence: a tests-only diff bumps nothing
git checkout main && git checkout -b feature/test_project_1-tidy
echo "# tidy" >> services/test_project_1/tests/test_app.py
git add services/test_project_1/tests/test_app.py
git commit -m "tidy a test"
#   -> the carve-out rule (bump: ignore) claims the file; the product
#      still bumps per its class — the domain does not

# 4. the data: ask the json, decide in the pipeline
voohook version --dry-run --json --branch feature/whatever
#   -> domains[]: current, next, selected_by, files, would_change
```

## The pipeline checks

[`ci/github-actions.yml`](ci/github-actions.yml) and
[`ci/gitlab-ci.yml`](ci/gitlab-ci.yml) — the same two beats for both forges:

1. **The gate** — `voohook version --check`: exit 1 whenever any level
   (the product or a domain) would bump. A PR that forgot to run the hook
   cannot merge.
2. **The scope** — `voohook version --dry-run --json`: which domains
   moved? The examples extract the `would_change` names and hand them to
   the build/deploy jobs — rebuild, retest and redeploy only what actually
   changed. voohook reports; the pipeline decides (D8).

## The config variants

- [`voohook.yml`](../voohook.yml) — **the full house** (active): trunk flow +
  the integration train + three domains + triggers + mirrors.
- [`configs/voohook.trunk-minimal.yml`](configs/voohook.trunk-minimal.yml) —
  variant 1: the trunk-based minimum. Start here; grow by adding.
- [`configs/voohook.gitflow-integration.yml`](configs/voohook.gitflow-integration.yml) —
  variant 2: features target the `release-s{n}` train (`newest: true`),
  hotfixes bypass it to main.

All three stay loadable — the test suite checks them
(`tests/version/test_example_configs.py`): the example cannot rot.
