# CI cache and Docker layers — measured, and what to do about it

**Status:** levers 1–3 and 6 IMPLEMENTED; 4 and 5 still open. Measured
2026-12-13 while PR #1 (the Enoiko rename) merged; the numbers are from that
day's runs, and are kept as the before-picture.

Started from "we are creating many layers" in the Docker build log. The
layers turned out to be a red herring; the cache budget is the real problem.

## The shipped image is fine

Eight layer-creating instructions in the final stage. The ~34 layers in the
build log are the **cache export**, not the image — `cache-to:
type=gha,mode=max` writes every layer of every builder stage, and the
42s/48s/23s entries are Rust build artefacts. Nothing to optimise there.

## The cache was 98% full of garbage

| measurement | value |
|---|---|
| GitHub Actions cache, per-repo limit | **10 GB** (hard) |
| in use when measured | **9.82 GB** |
| entries scoped to `refs/pull/1/merge` | **47** |
| entries scoped to `refs/heads/main` | **3** (0.11 GB) |

A cache is readable from the current branch or the default branch only. So a
PR's caches can read `main`'s, but **`main` can never read a PR's**. PR #1's
47 entries — including every Docker layer blob — were unreadable from `main`
and occupying ~9.7 GB of the 10 GB budget, which evicted anything `main`
tried to write. The cold build on `main` after the merge therefore recompiled
everything, then had nowhere to store the result.

Those 47 were deleted by hand (the API, `DELETE
/repos/.../actions/caches/{id}`), taking the repo to 0.11 GB. **GitHub does
not delete a closed PR's caches** — they linger until LRU eviction or the
7-day unused expiry, so this recurs on every PR.

`mode=max` also creates **one cache entry per layer blob**, not one per
build, which is why 47 entries came from so few runs.

## Root cause: 10 of 14 `rust-cache` blocks save on every branch

| workflow | uses | `save-if` | `shared-key` |
|---|---|---|---|
| `ci.yml` | 10 | 4 | 0 |
| `docker-publish.yml` | 1 | 0 | 0 |
| `release-binaries.yml` | 1 | 0 | 0 |
| `load-nightly.yml` | 1 | 0 | 1 |
| `load-smoke.yml` | 1 | 0 | 1 |

Each writes its own 0.5–1.4 GB entry, keyed per job. Every PR branch writes a
full set that `main` can never read. Four blocks in `ci.yml` already use
`save-if: ${{ github.ref == 'refs/heads/main' }}`, so the pattern is
established here — it is simply not applied to the other ten.

## A push to `main` compiles Rust three times

- `ci.yml` — the test and check matrix
- `docker-build.yml` — single-arch validation build (`push: false`, `load: true`)
- `docker-publish.yml` — two-arch publish build

The second is redundant on `main`: the merge queue already built and tested
`main + PR` on its temp ref before merging, and a rebase preserves content
exactly. It remains valuable on **pull requests**, where publishing does not
run — it is what would have caught the `chown: unknown user/group` break.

## The dominant cost is QEMU, not the cache

`docker-publish.yml` uses `setup-qemu-action` with
`platforms: linux/amd64,linux/arm64` on a single `ubuntu-latest` runner, so
**arm64 is compiled under emulation**. For a compile-bound Rust workload QEMU
typically runs 3–10× slower than native, and the two platforms build on the
one machine.

Measured: the publish run after PR #1 merged took **3 h 30 min** for the two
architectures, cold. That is not a tuning problem — it is the difference
between a release being a coffee break and an afternoon, and it dwarfs
everything else on this page. The cache levers below save minutes; this one
saves hours.

The repository is **public**, so GitHub's native arm64 runners
(`ubuntu-24.04-arm`) are free. The documented shape is a matrix job building
one platform per native runner, pushing **by digest**, then a final job that
assembles the manifest list with `docker buildx imagetools create`. Both
halves then run natively and in PARALLEL, rather than sequentially with one
emulated.

This is listed first below because it is the only lever that attacks the
build itself; everything after it attacks the cache around the build.

## Levers, in order of value


1. **Native arm64 runners instead of QEMU** — **DONE.** `docker-publish.yml`
   now has a `build` matrix (`ubuntu-24.04` + `ubuntu-24.04-arm`, no
   `setup-qemu-action` anywhere) and a separate `publish` job. Each leg
   builds locally with `load: true`, runs
   `scripts/verify-docker-image.sh` **natively on its own architecture** —
   so arm64 is now actually exercised, which under QEMU it never was — then
   pushes **by digest**, creating no tag. `publish` assembles the manifest
   with `imagetools create`, which is the only step that moves `:main` or
   `:latest`. A failure therefore leaves an unreferenced digest nobody can
   pull, instead of a broken `:main`. Docker Hub is published by copying the
   GHCR digests rather than building again.
2. **`save-if` on the blocks that lacked it** — **DONE.** All 14
   `rust-cache` blocks across the five workflows now restore on every branch
   and save only on `main`. Trade, recorded at each call site: a PR with
   several pushes cannot cache its own intermediate work, so later pushes
   recompile more. Cheaper than the alternative, where the budget was so
   tight nothing survived.
3. **Drop `push:` from `docker-build.yml`**, leaving it `pull_request`-only.
   Removes one of the three Rust compiles on a `main` push. Do this only
   AFTER the required status checks are populated (see
   `ci/aggregate-required-checks`), or coverage drops from advisory to none.
4. **`shared-key` across `ci.yml` jobs with identical feature sets.** Biggest
   single win, needs care: jobs with different features have different
   fingerprints and sharing a key would thrash.
5. **`compression=zstd` on the cache export.** Faster and smaller than the
   gzip default. Cheap, untested here.
6. **A cleanup workflow** — **DONE.** `.github/workflows/cache-cleanup.yml`
   deletes every cache scoped to a PR's merge ref when the PR closes, and
   prints the remaining repo usage. `pull_request` + `types: [closed]`, NOT
   `pull_request_target` (see `docs/architecture/ci-secrets.md`), and
   same-repo only, since a fork PR's token is read-only regardless of
   `permissions`. With lever 2 in place this is mostly about the buildx
   layer blobs `docker-build.yml` writes on PRs — one cache entry per layer,
   which is why so few runs produced 47 entries.

Not a lever: `mode=min`. It would discard the cargo-chef cacher stage and
make every build a full ~700-crate compile — the wrong trade for Rust.

## Related

- `scripts/check-container-user.sh` — the static gate for the user:group drift
  that started this thread.
- `scripts/verify-docker-image.sh` — image verification, now run before the
  push rather than after.

## The merge queue needs `merge_group`, and nothing told us

Cost an unexplained 15-minute stall, and would have cost an hour: a merge
queue builds a temporary `gh-readonly-queue/main/...` branch and fires the
**`merge_group`** event. `ci.yml` listened only for `push` and
`pull_request`, so on that branch NOTHING ran, the required `All checks` /
`All tests` never reported, and the entry sat waiting out
`check_response_timeout_minutes` (60) before being evicted — which presents
as a mystery rejection an hour later, not as a missing trigger.

Diagnosis evidence, for anyone who sees it again: `merge_group`-triggered
runs, ever, was **0**.

Two rules follow:

- **Any workflow whose checks are REQUIRED must trigger on `merge_group`.**
  `ci.yml` now does. `docker-build.yml` deliberately does NOT, which is why
  `Build and Test Docker Image` must not be added to the required list until
  it does — it would stall every queue entry exactly as above.
- **On a merge group, run the full suite.** Every `changes`-gated job now
  ORs in `github.event_name == 'merge_group'`. `dorny/paths-filter` keys off
  a base ref, and rather than depend on how it resolves one for a merge
  group, the last gate before `main` simply runs everything. A filter that
  silently matched nothing there would turn the final gate into a false
  green, which is a worse failure than spending the minutes.

## What is left

- **lever 4**, `shared-key` across `ci.yml` jobs with identical feature sets.
  Needs care: jobs with different features have different fingerprints, and
  sharing a key would make them evict each other.
- **lever 5**, `compression=zstd` on the cache export. STILL OPEN and
  deliberately not attempted: `compression` is documented for image and
  registry exports, and whether the GHA cache backend honours it is
  unconfirmed. An unverified flag here costs a CI cycle to disprove.
- **The arm64 gain is unmeasured.** The 3 h 30 min figure is the QEMU
  before-picture; the native matrix has not run yet. Compare the first
  `main` publish after this lands against it before claiming a number.
