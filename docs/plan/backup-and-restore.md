# Plan — Backup and restore: one bundle format, two profiles

**Status:** design captured 2026-10-15, **not started**. Triggered by the state
of the current tooling: [`scripts/backup.sh`](../../scripts/backup.sh) is five
lines of hardcoded sandbox `pg_dump` with no error handling, and
[`scripts/restore.sh`](../../scripts/restore.sh) — which is careful and
well-reasoned — covers the database only, and says so:

> this restores the DB ONLY. Blob storage on disk (`${OXICLOUD_STORAGE_PATH}`)
> is NOT touched — snapshot + restore that separately with rsync if you need
> lockstep DB/disk state.

So today there is no way to back up the blob store, and no documented way to
obtain a consistent database/blob pair. For a product whose stated first design
axis is **no data loss, no data corruption, ever**, and whose ref-counting and
content-addressing are load-bearing rather than decorative, that is the gap.

Two use cases drove this design and both are first-class:

1. **Operator disaster recovery** — take a backup, keep several, restore one.
2. **CI regression fixtures** — upload a small set of documents, back it up,
   commit the bundle, and use it to prove that an OxiCloud upgrade does not
   alter or break previously stored data. *Are old documents still readable?*

The second is the more valuable of the two, for a reason that is easy to miss:
it keeps the first honest. Most deployments discover their restore path is
broken during an incident. Here, every PR restores a real backup and reads it
back through the product.

Progress, kept current as work lands:

| phase | state |
|---|---|
| §0 delete `backup.sh` | **NOT STARTED** — one implementation (job + CLI); its defects become the job's acceptance criteria |
| §0b `storage.blobs.stored_bytes` | **NOT STARTED** — pulled forward from compression; see below |
| §1 bundle format + manifest | **NOT STARTED** — the foundation everything composes on |
| §2 backup as a registry job | **NOT STARTED** — DB dump + blob copy, ordering, reclaim interlock |
| §3 restore + verification gate | **NOT STARTED** — asymmetric version rule, consistency pass, two modes (full / selective) |
| §4 CI fixture profile | **NOT STARTED** — `expected.json` and the harness |
| §5 retention by reachability | **NOT STARTED** — N dumps over one blob set |
| §6 scrub at rest | **NOT STARTED** — `backend_consistency ?deep=true` with the manifest as its registry side; interval coupled to §5's window |

---

## The machinery already exists

This feature is mostly composition. The jobs registry already carries every
moving part:

| job | role here |
|---|---|
| `backend_migration` | copies blobs between backends — **the blob half of a backup** |
| `backend_reclaim` + `storage.pending_actions` | blob deletion is **deferred**, not inline |
| `blobs_consistency` | DB-side blob reference integrity |
| `backend_consistency` | DB ↔ backend reconciliation |

Deferred deletion (`migrations/20261031000000_pending_actions.sql`) is the
load-bearing detail — see §2.

## Three properties that fall out for free

Because blobs are content-addressed and immutable:

**Incremental with no diff logic.** Blob names *are* their hashes, so a second
backup copies only what the target lacks. "Skip if exists" is the entire
algorithm. Only the SQL dump is full each time — see § Incremental for why that
split lands well, and why it applies to the DR profile only.

**Self-verifying without the original — but only with the key.** Recompute
BLAKE3 over a backed-up blob and compare against its own filename. A backup can
be proven intact years later with no checksum sidecar — the names *are* the
checksums.

Corrected 2026-11-15, because the earlier phrasing ("offline, no sidecar") was
wrong in a way that would have shipped: the content-address is BLAKE3 of
**plaintext**, while what a bundle copies is the **stored** form — OXCPT header
+ nonce + ciphertext + tag on an encrypted drive today, and a compressed body
under the v3 header once [`chunk-compression.md`](chunk-compression.md) lands.
Hashing the copied object does not reproduce its name on either. The property
holds after `decrypt → decompress`, not over the bytes on disk.

**Decision (Ed, 2026-11-15): verification requires the encryption key, and the
verifier reads it from the same place the server does** — `OXICLOUD_*` env or
the TOML config. So `oxicloud backup verify` is a key-holding operation, not an
offline one, and a backup host that holds only ciphertext cannot prove content
integrity. It can still detect bit-rot if the manifest carries a digest of the
stored form; whether to spend those bytes is [open question 5](#open-questions).

**N dumps share one blob store.** Thirty daily dumps against a single blob set,
because immutable blobs are shareable. This is what makes §5 cheap.

---

## §0 — Delete `backup.sh`; one implementation **NOT STARTED**

Decided 2026-11-15: the script goes, rather than being hardened. Its
replacement is the registry job plus the `oxicloud backup` subcommand
(§ Operational surface) — one implementation, reachable three ways. Hardening
the shell copy would be investing in precisely what the standing rule against
bash that duplicates production flows exists to prevent, and a second
implementation of the backup path is the kind that drifts silently and is
discovered during an incident.

What the current script is:

```bash
NOW="$(date '+%Y-%m-%d %H:%M:%S')"
pg_dump postgres://postgres:postgres@localhost:5432/oxicloud -F c --disable-triggers > "backup.${NOW}.dump"
```

Its defects are the acceptance criteria for the replacement — each one is a
thing the job must not reproduce:

- **No `set -euo pipefail`.** A failed `pg_dump` still leaves a file behind via
  the redirect: a truncated dump that looks like a successful backup, which is
  the worst failure this tooling can have. The job gets this structurally — a
  failed child process is an `Err`, and the bundle is only named once complete.
- **A timestamp containing a space and colons**, so filenames are illegal on
  SMB/Windows. `%Y%m%dT%H%M%SZ`, as §1's bundle name already specifies.
- **Hardcoded sandbox credentials.** The job uses the configured `DATABASE_URL`
  like everything else.
- **`--disable-triggers` on `pg_dump` is probably a no-op.** The option is
  documented as relevant only to `--data-only` dumps; this is a full
  custom-format dump. It belongs on `pg_restore`, where `restore.sh` already
  correctly passes it. Verify against `pg_dump --help` before carrying it over,
  and if confirmed, correct the command recorded in memory
  `bug_pg_dump_folders_circular_fk`, which is where the flag was copied from.
- **No verification.** `pg_restore --list` the archive before reporting
  success — now part of pre-flight *and* creation (§ When integrity is checked).

### What survives from `scripts/`

Two things, and they are not the code:

- **`restore.sh`'s hard-won knowledge must move into the Rust restore path**:
  drop-and-recreate the whole database rather than `pg_restore --clean`, because
  migrations added *after* the dump was taken survive the dump's DROPs and then
  block them (`files_pkey` blocked by `file_attached_blobs_file_id_fkey`, hit
  2026-08-30). That comment is the most valuable artefact in the directory and
  it belongs beside the code that depends on it.
- **A documented manual procedure**, in the operator docs rather than as a
  script: `pg_dump` plus a copy of `.blobs`, for the case where the binary will
  not start. A documented procedure cannot rot into a false promise the way a
  five-line script can — which is exactly what the truncation defect above is.

`restore.sh` stays until §3's restore path exists, since it is the only working
restore today; it goes at the same time, by the same argument.

---

## §0b — `storage.blobs.stored_bytes`, pulled forward **NOT STARTED**

Decided 2026-11-15: land the column with the backup work rather than with
compression, because the manifest needs it immediately and because having two
different meanings of "blob bytes" in flight at once is how the ambiguity gets
baked in.

`storage.blobs.size` keeps meaning **logical** (plaintext bytes, what the file
layer sees). `stored_bytes` is the on-backend size — header + nonce + tag +
body. Today those differ only by the OXCPT header and the AES-GCM overhead;
after [`chunk-compression.md`](chunk-compression.md) they differ by the
compression ratio, which is the number operators will actually ask about.

Two notes on filling it, since the compression plan's "`NULL` means not yet
measured, filled by the next read or by `backend_consistency` under
`?repair=true`" was written for a retrofit:

- **New writes can populate it exactly**, at no cost: the writer knows how many
  bytes it just handed the backend. No heuristic, no sweep.
- **Existing rows stay `NULL`** until a read or a repair sweep touches them, so
  the manifest must treat `blob_bytes` as a lower bound while any `NULL`
  remains — and say so, rather than reporting a confidently wrong total. A
  bundle whose `stored_bytes` coverage is partial is still restorable; it just
  cannot pre-detect a short copy as precisely.

This is the one piece of compression groundwork worth doing before compression:
it is additive, it has no on-disk format implications, and it removes an
ambiguity from the manifest format that would otherwise need a format bump to
fix later.

## §1 — Bundle format + manifest **NOT STARTED**

A backup is three things that must travel together, plus a fourth for the CI
profile:

```
backup-<version>-<timestampZ>/
  manifest.json      self-description — see below
  dump.sql           plain format for CI (reviewable in a diff),
                     -F c for DR (size)
  blobs/             content-addressed; inherently incremental
  expected.json      CI profile only — golden assertions (§4)
```

### The manifest is what makes it a bundle

Without it you have two artifacts and a hope. It records:

| field | why |
|---|---|
| `format` | the manifest's own version — without it, the first format change makes old fixtures unreadable |
| `migration_head` | `_sqlx_migrations` head at dump time. Drives the version rule in §3 |
| `oxicloud_version` | `OXICLOUD_VERSION` of the process that took it |
| `backend_kind` + locator | Local / S3 / Azure, and where |
| `blob_count`, `blob_bytes` | lets restore detect a partial bundle before starting. **`blob_bytes` is the STORED total** — header + nonce + tag + compressed body — because that is what the copy actually transferred and what a partial bundle is short of. Record `blob_logical_bytes` alongside it so a restore can report "3.1 GB logical, 900 MB on disk" instead of one ambiguous number |
| `blob_format_max` | the highest OXCPT body format in the bundle (`1`, or `3` once compression ships). Needed because the §3 version rule otherwise infers blob readability from `migration_head`, which only works by accident: compression happens to add a migration (`stored_bytes`), so the heads differ — but a future format change with no schema change would slip through and fail at first read instead of at the gate |
| `dump_sha256` | the dump is *not* content-addressed, so it needs its own checksum |
| `window_start`, `window_end` | the consistency window from §2 |
| `source` | `live` or `snapshot` — see § Future. Costs nothing now, avoids a format bump later |
| `encryption` | which KEK the blobs are under, or `none` — see [§ Not in the bundle](#not-in-the-bundle) |

### Two profiles, one format

| | DR profile | CI-fixture profile |
|---|---|---|
| size | whole instance, incremental | a few KB, deliberately minimal |
| blob target | remote backend | local dir, committed to a repo |
| lifetime | retention window | kept forever, one per released version |
| restore direction | same or newer binary | **deliberately older → newer** |
| dump format | `-F c` | plain, so a regenerated fixture is reviewable |
| `expected.json` | absent | present |

---

## §2 — Backup as a registry job **NOT STARTED**

Not a cron shell script. As a job it inherits cursor paging, retry-then-pause
(per [`jobs-handling-recoverable-error.md`](jobs-handling-recoverable-error.md)),
progress reporting and the shipped alert sinks — so a stalled or failed backup
pages somebody instead of silently not existing.

### The consistency problem

The database and the blob store are separate systems, and **neither ordering is
safe on its own**:

| order | what goes wrong |
|---|---|
| blobs first, then dump | uploads during the window land in the dump but not in the copy → **the dump references a missing blob**. Guaranteed on a live instance. |
| dump first, then blobs | uploads during the window become harmless orphans in the copy; the danger is GC deleting a blob the dump still references |

So: **dump first, then copy the blob set that dump references.** The residual
race is reclamation — and blob deletion already goes through
`storage.pending_actions` drained by `backend_reclaim`, rather than happening
inline at delete time.

That gives two ways to close it, and the plan should pick one:

1. **Interlock** — hold `backend_reclaim` paused for the backup window (the
   registry already supports operator pause).
2. **Grace period** — require `pending_actions` to retain entries longer than
   the longest expected backup. No coordination needed, but it is a global
   setting serving a local need.

Either way: no table locks, no read-only mode, no snapshot isolation. The
manifest records the window so a reviewer can see what it covered.

### Blob copy

Driven from the blob set the dump references, not from a backend enumeration —
that way the copy is exactly what the restore needs, and anything missing is
detected here rather than at restore time. `backend_migration` already walks
blobs between backends; this is that walk with a different target and a
different completion criterion.

### How the bytes move is per-backend — the pairing is not

Asked 2026-11-15: can the blob half just be `cp -r storage/.blobs backup/`?
Yes, and for the local backend it is the fastest correct answer. But it is a
**strategy inside the job**, not an alternative to it. A bare `cp -r` with no
dump bound to it, no window and no manifest is the "`pg_dump` + `rsync`,
documented as a runbook" option under § Rejected alternatives — the copy is not
what makes a bundle, the pairing with the dump it was taken against is.

Three properties of the local backend make the bulk copy sound:

- `.blobs/<first-2-hex>/<hash>.blob` — flat, 256-way sharded, interpretable
  without the database.
- Writes are `write_all + sync_all` then `rename(2)` into place
  (`local_blob_backend.rs`), so a file at its final path is always complete.
  A copy cannot catch a half-written blob.
- Blobs are immutable and deletion is deferred, so the tree only grows during
  the window unless `backend_reclaim` runs — which §2's interlock already
  governs.

| backend pair | strategy | cost |
|---|---|---|
| local → same filesystem | `cp --reflink=auto`, or hardlinks | O(metadata); space-free until divergence. Hardlinks are safe *because* blobs are immutable and reclaim `unlink`s rather than truncates |
| local → other filesystem | `cp -r` / `rsync` | bytes, once |
| S3 → S3, Azure → Azure | server-side `CopyObject` / AzCopy | no egress, no bytes through the host — this is NOT a network copy |
| cross-provider | the existing `backend_migration` walk | bytes over the wire; the job already does this |

The manifest records which strategy produced the bundle.

**A bulk copy takes a superset**, including orphans and blobs queued for
reclaim. That is the safe direction — a superset cannot produce the "dump
references a missing blob" failure §2 exists to prevent — but it means
`blob_count` will exceed the number of blobs the dump actually references. So
§1's partial-bundle detection needs BOTH numbers: `blob_referenced_count` from
the dump and `blob_copied_count` from the copy. Comparing the wrong pair would
report a healthy superset bundle as corrupt.

**Copy `.blobs`, not the storage root.** `.thumbnails` and `.transcoded` are
derived and regenerable; `.dedup_temp` is scratch. Including them inflates the
bundle with content that must not be restored authoritatively. Exclude
`*.replace.*.tmp` too — a crash between `sync_all` and `rename` leaves one
behind, and it is reaped at boot rather than being a blob.

#### Does the copy need a read-only window?

Asked 2026-11-15. For correctness: **no**, and it is worth writing down why,
once, because the answer depends on three separate properties and compression
will add more in-place rewriting to the mix.

There are only three things that can happen to `.blobs` while a copy runs:

| mutation | effect on the copy |
|---|---|
| **a new blob is written** | harmless either way. The dump was taken first, so every blob it references already existed before the copy started; anything newer is unreferenced by this bundle whether it lands in the copy or not |
| **a blob is rewritten in place** — `backend_rotate`, `backend_rechunk`, and compression's recompress rows | safe *only* because the writer does `write_all + sync_all` then `rename(2)`. The reader sees the old bytes or the new bytes, never a mix — and both decode to the same plaintext, since the content-address is BLAKE3 of plaintext and a rewrite never changes it |
| **a blob is deleted** | the only real hazard, and the one §2's reclaim interlock exists for |

So the ordering rule plus the interlock already cover it, which is why
§ Rejected alternatives turns down a read-only window: deferred deletion
removes the hazard at no availability cost.

Two caveats rather than a flat "never":

- **If open question 5 lands as a stored-form digest**, an in-place rewrite
  during the copy makes that digest unstable even though the plaintext is
  unchanged — the bytes genuinely differ before and after. Either pause
  `backend_rotate` alongside `backend_reclaim` for the window, or compute the
  digest from what was copied rather than from the source.
- **A provably quiescent window is already available** if an operator wants
  one: the ACL engine's `migration_readonly` short-circuit refuses every
  mutating permission globally, with its own audit reason. Heavier than the
  interlock and strictly unnecessary for the reasons above, but it exists, it
  is audited, and it is the natural companion to the snapshot-source path in
  § Future — snapshot while quiescent, then copy from the snapshot at leisure.

**The bulk path trades detection for speed, and the job buys it back.** The
DB-driven walk notices a blob the database expects but the backend lost, at
backup time. `cp -r` notices nothing. So verification below is unconditional,
whichever strategy moved the bytes — it is the step that makes a fast copy
trustworthy rather than merely quick.

**Verification is nearly free, and needs the key.** For each copied blob,
`decrypt → decompress → BLAKE3` and compare to its key. A mismatch means the
source is already corrupt, which is worth knowing immediately and separately
from the backup succeeding.

The decode step is what the earlier draft missed (see § Three properties): on an
encrypted or compressed drive the bytes on the wire are not the bytes the hash
names. The backup job runs inside the server process, so it already holds the
key — this costs a decrypt and a decompress per blob, not a key-management
problem. It is the RESTORE-side and third-party-host cases where the key may be
absent, and those are the ones § Three properties now qualifies.

---

## Operational surface — triggering, destination, resumability

### Triggering a backup: three doors, one job

Registering `backup` in the jobs registry is what makes the surface free. The
generic admin routes already exist — `POST /api/admin/jobs/{name}/trigger`,
`/cancel`, `/pause`, `/runs` (`admin_handler.rs:3710` onward) — so the job
inherits all four without a bespoke endpoint.

| door | for | notes |
|---|---|---|
| `OXICLOUD_JOBS_SCHEDULED=backup=24h` | the normal case | **not scheduled by default.** An unconfigured destination would otherwise manufacture a daily failing job and train operators to ignore the alert |
| `POST /api/admin/jobs/backup/trigger` | "before I upgrade" | the operator's button; already paged, cancellable, with run history |
| `oxicloud backup` | CI fixtures, and cron that prefers not to speak HTTP | new subcommand in the existing dispatch slot beside `migrate` / `storage` / `user` (`main.rs:230`), which already loads `.env` and `OXICLOUD_CONFIG` first |

The CLI must invoke the same job, not a parallel implementation — the standing
rule against shell that duplicates production logic applies to Rust
subcommands just as much.

### Requesting a restore: CLI only, and deliberately not the other doors

**Not an admin HTTP route**, for Mode A. The process cannot drop the database
it is connected to — `restore.sh` has to terminate every connection first —
and a destructive whole-instance restore invoked over HTTP on a serving
instance is a footgun no confirmation dialog redeems. Mode B (selective) over
HTTP is defensible later, scoped to a path and with a dry-run, because it is
additive.

**Not a startup job**, which is the tempting answer since `OXICLOUD_JOBS_STARTUP`
already exists and container shapes want exactly that hook. A stale entry
re-restores on every boot: under Kubernetes that is a crash-loop which destroys
data repeatedly and converges on the backup's contents. If a container shape
needs it, the only safe form is **self-disarming** — the restore consumes a
one-shot marker (a file in the storage root, or a row) and a restart without
re-arming is a no-op — and it must fail loudly, not silently skip, when the
marker is present but the bundle is absent.

So: `oxicloud restore <bundle>`, with `--into-schema` for Mode B and a flag for
the blue/green target in Mode A. An operator action, at a shell, with the
server stopped or pointed elsewhere.

### Where the destination lives

A **backend locator**, not a path: `local:/srv/backup`, `s3://bucket/prefix`,
`azure://container/prefix` — the same abstraction drives already use. That is
what makes same-provider server-side copy and the existing
`backend_migration` walk available instead of a bespoke uploader. Config file
with an `OXICLOUD_BACKUP_DESTINATION` override, like every other storage knob.

**Use separate credentials from the live store.** A destination reachable with
the production key is one compromised key away from losing both copies at once,
and the deletion case is the one backups exist for. Where the provider supports
it, the backup credential should be write-and-list but **not delete** — then
§5's retention runs from a separate, narrower credential, and ransomware-shaped
deletion cannot reach the bundles.

**Pre-flight space check, because a backup that dies at 80% wasted the window:**

- **Local destination:** `statvfs` free bytes against an estimate — the dump's
  expected size plus the sum of `stored_bytes` for blobs the destination does
  not already have. §0b is what makes that estimate possible at all, and the
  incremental property is what makes it small.
- **Object stores:** there is no free-space concept. Check credentials and do a
  probe write instead; the failure modes there are permissions and quota, not
  capacity.
- **Refuse to start**, rather than warning and proceeding. Fail-fast on broken
  configuration is the house rule, and a half-written bundle is worse than no
  bundle because it looks like one.

### The backup job is recoverable — in two stages with different resumability

Yes, and it must follow
[`jobs-handling-recoverable-error.md`](jobs-handling-recoverable-error.md):
retry-then-pause at a cursor, never reporting success while having skipped work.
It is long-running and talks to remote storage, so transient failure is the
expected case, not the exceptional one.

The two halves do not resume alike:

| stage | resumable? | on pause |
|---|---|---|
| SQL dump | **no** — `pg_dump` is all-or-nothing | restart the dump |
| blob copy | **yes** — idempotent, content-addressed, "skip if present" | resume from the cursor |

So the cursor records which stage it stopped in **and the identity of the dump**,
because the manifest binds one specific dump to one specific blob set. Resuming
a copy against a newer dump would produce a bundle whose halves never coexisted.

**The hazard that falls out of combining retry-then-pause with §2's reclaim
interlock: an unbounded hold.** A backup paused at 03:00 and noticed at 09:00
has held `backend_reclaim` for six hours, and `storage.pending_actions` grows
the whole time — a paused backup becomes a slow-motion disk-space outage, on
the live instance, caused by the safety mechanism.

Two ways out, and it reframes [open question 1](#open-questions) rather than
answering it:

1. **Bound the interlock.** It releases after a maximum duration, and a resuming
   job re-validates that every blob its dump references is still present —
   redoing the dump if reclamation removed one. Correct, and more moving parts.
2. **Prefer the grace period.** `pending_actions` retains entries longer than
   the longest expected backup, and nothing is ever held. The "global setting
   serving a local need" objection stands, but it has no unbounded-hold failure
   mode — which is the stronger consideration now that pausing is a first-class
   outcome rather than an error path.

## §3 — Restore + verification gate **NOT STARTED**

### Two restore modes, and only one of them is destructive

Raised 2026-11-15 with the scenario that matters most in practice: a user
deletes a folder, purges the trash, and wants yesterday back — on an instance
that is **healthy and must keep running**. The plan as written only had the
other mode, and `restore.sh` drops and recreates the whole database, which is
precisely what you cannot do here.

| | **A — full restore (DR)** | **B — selective recovery** |
|---|---|---|
| live instance | gone, corrupt, or being replaced | healthy, serving traffic |
| database | whole dump | a few rows, chosen by query |
| blobs | whole set | the few the recovered rows reference |
| destructive? | yes, by definition | **must not be** |
| pivot | blue/green, see below | none — additive only |

### The blob half needs no pivot, because content-addressing makes it additive

Importing a blob is idempotent: the name IS the hash, so "skip if present,
copy if absent" is the whole algorithm, and a half-finished import leaves
orphans that no row references — harmless, and `backend_reclaim` already knows
how to collect them. There is nothing to roll back, so there is nothing to
pivot.

**One rule carries the safety, and it is not partiality — it is poisoning.**
Never let unverified bytes occupy a content-addressed name. If a corrupt blob
lands at `<hash>.blob`, dedup will *skip* a future legitimate upload of that
same content (the hash is already present) and serve the corruption forever,
to every file that dedupes against it. A content-addressed store has no way to
notice; that is the cost of the property that makes everything else cheap.

Which is why restore must not `cp` into `.blobs` — and why it does not need a
new `.incoming-blobs` either. **The staging already exists**: the local
backend writes every upload into `{storage_root}/.dedup_temp/` and `rename(2)`s
it into `.blobs` only after the bytes are down
(`local_blob_backend.rs:286-298`). Restore should import **through the backend
API**, not the filesystem, and inherit that for free — plus dedup, plus S3 and
Azure working without a second implementation, plus `stored_bytes` (§0b)
getting populated on the way in.

So the answer to "`.incoming-blobs` then move?" is: that is exactly the right
shape, and it is already built, one layer down, for the normal write path.

### The pivot belongs to the database half

Because rows cannot be half-merged. Two shapes, one per mode:

**Mode B — a temp schema inside the LIVE database.** `pg_restore` the bundle's
dump into `restore_<timestampZ>` rather than a separate database: one
connection, one transaction, FK checks against live rows, and no `postgres_fdw`.
Then query it to find what to recover, `INSERT … SELECT` into the live tables
in a single transaction, and `DROP SCHEMA … CASCADE`. The temp schema is the
"temp entry" you described, and keeping it inside the same database is what
makes the final step atomic.

**Mode A — blue/green, which is where your prefix/bucket instinct is exactly
right.** Restore into a *second* database and a *second* blob location, verify
the pair with the consistency gate below while the live instance keeps serving
from the old one, then flip:

| backend | green location | the flip |
|---|---|---|
| local | `{storage_root}/.blobs-restore-<ts>`, or a whole second storage root | config change, or an atomic symlink swap |
| S3 / Azure | a second prefix, or a second bucket | config change |

Nothing is mutated until the flip, rollback is flipping back, and the old
store is still there to compare against. This is the one place a separate blob
root earns its keep — not as staging, but as the green store.

### Ordering is the mirror image of backup

Backup is **dump first, then blobs**, so the copy is a superset of what the
dump references. Restore is **blobs first, then rows**, for the same reason
read from the other side: a row must never be visible while the blob it points
at is missing. Both orderings follow from the same rule — the database is the
thing that makes a blob *meaningful*, so it moves last on the way in and first
on the way out.

### What makes Mode B harder than it looks

Worth naming now rather than discovering during an incident:

- **Ref-counts.** Re-inserting file rows must go through the same accounting
  the upload path uses, or `storage.file_blobs` ref-counts drift — and a wrong
  ref-count is how a blob that is still referenced gets reclaimed. See
  [[bug_dual_refcount_divergence]] for the shape of that failure.
- **Path collisions.** The purged file's id is a UUID and will not collide,
  but its *path* may now hold something else. Restoring into a
  `Restored-<timestamp>/` folder sidesteps the question and lets the user
  decide, which is better than a merge policy nobody asked for.
- **Grants and drive membership.** A row restored without its ACL context is
  either invisible or over-shared. The recovery query has to pull the grant
  rows with the resources, and re-point them if the drive changed.
- **What "yesterday" means for a chunked file.** Recovering a file means its
  `chunk_manifests` row and every chunk blob, not just the file row.

None of these block the design; they decide whether Mode B ships as a
general-purpose tool or as a documented runbook for an operator with psql.
That choice is [open question 6](#open-questions).

### The version rule is asymmetric

This is the rule that makes the CI profile possible, and getting it backwards
would block the entire second use case:

| manifest `migration_head` vs the binary's | behaviour |
|---|---|
| **newer** than the binary | **refuse.** The dump contains schema the code does not know. Unrestorable; say so rather than attempting it. |
| equal | restore |
| **older** | **restore and let migrations run.** This is not a degraded case — it *is* the regression test. |

The same rule applies independently to `blob_format_max`: a bundle whose blobs
are v3 cannot be restored into a binary that only reads v1, and that is a
different question from the schema head. Two gates, same asymmetry — refuse
newer, accept older, because accepting older is the whole point of §4.

### A restore is not done when `pg_restore` exits

It is done when the restored pair is proven coherent. `blobs_consistency` and
`backend_consistency` already detect exactly the failure that matters — the
database referencing a blob the backend does not have — so the gate is wiring
rather than new logic:

1. restore the dump (reusing `restore.sh`'s drop-and-recreate, which already
   handles post-dump migrations blocking `--clean`)
2. run migrations
3. point the instance at the bundle's blob set
4. run `blobs_consistency` + `backend_consistency` and **fail the restore on any
   finding**

Compare with today's final line: `echo "[restore] Done."`

---

## When integrity is checked — before AND after, for different reasons

Asked 2026-11-15. "Before or after the restore?" is the right question and the
answer is both, because the two check different things and only one of them can
prevent a disaster:

| | **pre-flight (before)** | **the gate (after)** |
|---|---|---|
| question | *can this bundle be restored at all?* | *is what I now have correct?* |
| subject | the bundle | the restored instance |
| cost | seconds — metadata only | a consistency sweep |
| side effects | none | n/a, it is already done |
| on failure | refuse to start | fail the restore, keep the old state |

**Pre-flight, in order, cheapest first:**

1. `manifest.json` parses and its `format` is understood.
2. `dump_sha256` matches the dump on disk — the dump is the one the manifest
   describes, and it is not truncated.
3. `pg_restore --list` parses the archive. §0 already requires this at creation;
   doing it again here costs milliseconds and catches rot in between.
4. `blob_copied_count` / `blob_bytes` match what is actually in `blobs/` — the
   bundle is not short. (Compare against the COPIED counts, not the referenced
   ones; see §2 on supersets.)
5. Version gates: `migration_head` not newer than the binary, `blob_format_max`
   readable by it.

**Why pre-flight is not optional for Mode A:** a destructive restore that
starts with a truncated dump destroys the live state and then cannot finish.
That is the worst outcome this tooling can produce, and it is exactly what
today's `restore.sh` risks — it drops and recreates the database before
`pg_restore` has proven it can read the archive. Blue/green (§3) removes the
sting, which is one more argument for it: nothing is destroyed, so a failure
mid-restore is survivable rather than terminal.

**The gate, after:** `blobs_consistency` + `backend_consistency`, failing the
restore on any finding — a restored database referencing a blob the backend
does not have is precisely what they already detect. Then, for the CI profile,
`expected.json` read back **through the product's own API** (§4).

**What deliberately does NOT happen at pre-flight: full plaintext
verification.** Decrypting, decompressing and hashing every blob in a
multi-terabyte bundle is hours, and it would make every restore wait for a
check whose failure mode (bit-rot in the backup store) does not depend on the
restore. That work belongs at rest, amortised — §6 — with the post-flight gate
covering the structural half and the plaintext half sampled if an operator
wants belt-and-braces.

**What each moment cannot catch**, stated because a checklist invites the
assumption that it is complete:

- creation-time verification cannot catch rot that happens *later*;
- the scrub cannot catch data that was already logically wrong when backed up —
  garbage in, garbage verified;
- the post-flight gate proves the pair is *coherent*, not that the content is
  *correct*: every row points at a blob that exists and hashes right, which is
  silent about whether a migration mangled the metadata. That is what
  `expected.json` is for, and it is the strongest argument for
  [open question 4](#open-questions) — generating it for DR bundles too, so an
  operator's restore is verified the way CI's is.

## §4 — CI fixture profile **NOT STARTED**

The fixture is created once per released version, committed, and restored by
every later version. CI iterates over **every** retained generation, so
upgrade-from-two-versions-back is covered and not just N−1.

### `expected.json` is generated, never hand-written

The backup tool emits it at creation time by reading the instance **through the
same API the test will later use**. The expectations are therefore
true-by-construction when the fixture is made, and CI's only job is to assert
they are *still* true under a new binary. Creating a fixture generation becomes
`oxicloud backup --with-expectations`, not maintaining JSON by hand.

### Assert behaviour, not values, for anything we may intend to change

The live example is the ETag. `docs/plan/normalize-file-dates.md` deliberately
changes its formula, so pinning the exact string would fail *by design* and
teach everyone to ignore the suite. Assert instead that the ETag is stable
across two reads and that `If-None-Match` yields 304 — the mechanism, not the
value.

### Tier the strictness

The real failure mode of golden tests is becoming a wall of false failures
somebody switches off:

| tier | meaning | examples |
|---|---|---|
| `strict` | byte-identical or fail | downloaded content hash, size, path, id, folder children |
| `behavioural` | the mechanism must work; the value may differ | ETag stability, conditional 304, thumbnail *present*, share token resolves, trash item restorable |
| `informational` | record drift, do not fail | search ranking, `storage_used_bytes` totals |

### Shape

```json
{
  "format": 1,
  "created_by": "0.9.2",
  "migration_head": "20261103000004",

  "files": [{
    "id": "3f2a7c…", "path": "/Documents/report.pdf",
    "size": 184320, "sha256": "9c1e…",
    "mime": "application/pdf",
    "surfaces": ["rest", "webdav", "nextcloud"],
    "tier": "strict"
  }],

  "folders": [{
    "id": "b41d…", "path": "/Documents",
    "children": ["report.pdf", "notes.md", "photos"],
    "tier": "strict"
  }],

  "authz": [
    { "subject": "user:bob",   "op": "read",  "resource": "folder:b41d…", "expect": "allow" },
    { "subject": "user:carol", "op": "read",  "resource": "folder:b41d…", "expect": "deny", "status": 404 },
    { "subject": "user:bob",   "op": "write", "resource": "folder:b41d…", "expect": "deny", "status": 403 }
  ],

  "behavioural": [
    { "check": "etag_stable",          "file": "3f2a7c…" },
    { "check": "conditional_304",      "file": "3f2a7c…" },
    { "check": "thumbnail_present",    "file": "…", "size": "medium" },
    { "check": "share_token_resolves", "token": "…" },
    { "check": "trash_restorable",     "item": "…" }
  ],

  "informational": [
    { "check": "search_hit",  "query": "quarterly", "expect_file": "…" },
    { "check": "usage_bytes", "drive": "…", "value": 2847561 }
  ]
}
```

### Three details that decide whether this catches anything

**`sha256` is of the downloaded bytes, not the stored `blob_hash`.** They should
agree, but the point is to exercise the *serving* path. A blob can be
byte-perfect on disk while a migration broke the row pointing at it — verifying
the blob store directly would pass while the product is broken. This is the
same principle as the standing rule against bash that duplicates production
logic: exercise the real API.

**Hit every surface.** `/api/files/{id}/download`, native WebDAV GET by path,
and NC WebDAV by path are separate code paths; a migration can break one while
the other two pass. The `surfaces` array says which to check.

**The denials are the important half of `authz`.** A positive-only suite passes
if a regression makes everything world-readable — which is precisely the
regression worth catching. Assert the *status shape* too: 404 versus 403 is
load-bearing under the anti-enumeration rule, so a denial that starts returning
403 where it returned 404 is an information leak even though access is still
correctly refused.

Express the ops as capabilities (`read`, `write`, `share`) rather than role
names — `GrantRole` versus `DriveRole` naming could legitimately change and the
fixture should not break on a rename.

### A Vault drive can only be verified by its user

Decided 2026-11-15, ahead of any E2E work, because it constrains the schema
rather than the implementation. On a `Vault` drive the server never holds the
plaintext — v2 bodies are opaque by design — so `sha256` of "the downloaded
bytes" is unproducible by the backup tool and unassertable by CI. The only party
that can verify such content is the client that holds the key, i.e. the user.

So a fixture covering a Vault drive carries **behavioural** assertions only:
the bytes are stable across two reads, the size and id are unchanged, the
conditional request still 304s. Nothing in `strict` can apply to it. That is
not a gap to close later — it is what end-to-end encryption means, and a
fixture that claimed otherwise would be asserting the server had broken it.

### What this catches that nothing currently does

Several pending migrations carry exactly the risk "does old data survive", and
today that rests on reasoning:

- the **legacy whole-file blob paths** slated for removal next major — a fixture
  written by a version that used them is how you prove the removal is safe
- `backend_rechunk` and the thumbnail import migrations
- the **ETag change** in `normalize-file-dates.md` — a v0.9.2 fixture shows
  exactly which files a client would re-download
- dedup / ref-count migrations miscounting
- key rotation breaking old ciphertext

### Harness

Restore into a throwaway Postgres (`testcontainers` is already a dependency and
`tests/common/spawn-db.sh` exists), point a freshly built binary at the bundle's
blob directory, walk `expected.json`, assert. One harness, N fixtures — adding a
generation is data, not code.

---

## §5 — Retention by reachability **NOT STARTED**

Keep N dumps against one shared blob store. A blob in the backup store is
reclaimable only once **no retained dump references it** — the same ref-count
shape as production, with far simpler inputs.

CI fixtures are exempt: they are retained indefinitely and deliberately small.

---

## §6 — Scrub at rest **NOT STARTED**

The check nobody builds, and the one that decides whether a backup is real:
re-verify a bundle *without restoring it*, so rot is found while an earlier
clean generation is still retained.

**It is not a new check.** The bit-rot verification already ships:

| job | subject | what it catches | needs a live DB? |
|---|---|---|---|
| `blobs_consistency` | the database alone | DB-side reference integrity — ref-counts, rows pointing nowhere | **yes** |
| `backend_consistency` | DB ↔ backend key sets, merge-joined | `blob_orphaned` (bytes nobody references), `blob_missing_from_backend` (`data_loss` — a row whose bytes are gone) | **yes** |
| `backend_consistency ?deep=true` | the same pairs, bytes read back | `blob_corrupted` — "the key exists on both sides but the bytes behind it no longer hash to it. Silent bit-rot" — and `blob_unreadable` | **yes** |

Deep mode is opt-in because it costs a full read of every blob, and it already
carries cursor paging, cancel polling and resume. A scrub must not grow a
second hasher.

**What is missing is the subject, not the check.** All three jobs operate on a
live pair: `storage.blobs` on one side, a backend enumeration on the other. A
bundle at rest has no database — it has a dump *file* and a blob directory, and
restoring the dump to obtain a registry side is the post-flight gate, not a
scrub.

The manifest is the missing registry side. `backend_consistency`'s deep walk
notes that "the only DB input is the hash", and a manifest listing the bundle's
blob names supplies exactly that. So §6 is:

> `backend_consistency`, with the bundle's manifest standing in for
> `storage.blobs` and the bundle's blob directory as the backend.

New code is a manifest-backed registry source plus a schedule — not a service.
It inherits the finding kinds (a rotted backup reports `blob_corrupted` with the
same severity and shape as a rotted live store), the paging, the resume and the
alert sinks.

Two boundaries of that shape:

- **`blobs_consistency` stays out.** A bundle's ref-counts live inside the dump;
  verifying them means restoring it, which is the gate's job.
- **The dump needs its own check**, not being content-addressed: `dump_sha256`
  from the manifest plus `pg_restore --list` to prove the archive parses. Both
  are cheap and belong in the same pass.

**The scrub interval must be shorter than the retention window**, or rot can
outlive every good copy: with 30 daily bundles and a 60-day scrub, a blob that
rots on day 1 is discovered after the last clean generation has already been
deleted. That coupling makes §5 and §6 one decision rather than two, and it is
the reason §6 exists as a phase instead of a bullet under "future work".

Needs the key (§ Three properties), so a scrub runs where the key lives. A
backup host holding only ciphertext can participate only if the manifest
carries stored-form digests — [open question 5](#open-questions) again, now
with a second reason to answer yes.

---

## Incremental — which half, and for which profile

"Can backups be incremental?" has a different answer for each half, and the
split happens to land well.

**Blobs: incremental for free.** Names are hashes, so "skip if exists" is the
entire algorithm — no diffing, no comparison against the previous manifest. The
second backup of a mostly-unchanged instance copies almost nothing.

**The SQL dump: always full — and that is fine.** Because file content lives in
blobs, the database is *metadata only*. The part that would normally make a full
backup expensive is exactly the part that is already incremental, so the hybrid
is naturally balanced: full metadata, incremental content.

Making the database half incremental is possible but not worth it here:

- **WAL archiving** is the correct mechanism, but it is PITR — a different
  feature, requiring `archive_mode`, and a WAL stream is not a portable bundle.
- **Logical deltas** ("rows where `updated_at` > the last window") look tempting
  because `updated_at` already marks every row touch, but deletes leave no row
  to select, so it needs tombstones, and restore then depends on replaying
  deltas in FK-safe order. Too much correctness risk for a backup path.

### Incremental applies to the DR profile only

A consequence worth stating before somebody optimises the wrong profile: an
incremental bundle is **not self-contained**. Bundle N depends on blobs copied
during bundles 1…N−1 into the same shared store. For disaster recovery that is
exactly right — one blob target, many dumps, which is also what makes §5's
retention cheap.

CI fixtures are the opposite: each one must stand alone, because it is committed
and restored in isolation. So the **fixture profile is deliberately full**, on
both halves. Chaining fixtures would create a dependency graph inside the
repository, where a missing ancestor silently breaks a test years later.

## Future — volume snapshots

Noted as a likely addition rather than an alternative, because the two compose
better than they compete.

**What snapshots do better.** An atomic snapshot of the database volume and the
blob directory together (same ZFS/LVM pool, or a consistent multi-volume EBS
snapshot) is genuinely point-in-time: the §2 ordering dance and the
`backend_reclaim` interlock are simply unnecessary on that path. ZFS/LVM
snapshots are also incremental on *both* halves (`zfs send -i` ships block
deltas), which is strictly better than full-dump-plus-incremental-blobs.

**What snapshots cannot do.** They are tied to the storage layer and the host:
not portable across deployment shapes (local → S3), not committable as a CI
fixture, no manifest, no logical assertions, and restore is all-or-nothing at
the volume level rather than selective.

**The composition.** Where snapshots are available, the best arrangement is to
use a snapshot as the *source* of a bundle — snapshot for atomicity, then mount
it read-only and produce the dump and blob copy from it. That yields a
guaranteed-consistent bundle with no interlock at all, while keeping the bundle
portable. Under that arrangement §2's dump-then-blobs ordering becomes the
fallback for deployments without snapshot capability, not the only strategy.

| | bundle from live | bundle from snapshot | raw snapshot |
|---|---|---|---|
| consistency | ordering + reclaim interlock | atomic, free | atomic, free |
| incremental | blobs only | blobs only | both halves |
| portable | yes | yes | no |
| CI fixture | yes | yes | no |
| selective restore | possible | possible | no |

So the manifest carries a `source` field (`live` or `snapshot`) from §1 onward.
It costs nothing now and avoids a format bump later — which matters more than
usual here, because old fixtures must stay readable by definition.

## Not in the bundle

State this loudly, in the operator docs as well as here. A bundle that silently
omits something required for recovery is false comfort of the most expensive
kind.

- **Encryption keys.** If `EncryptedBlobBackend` is in use — and `backend_rotate`
  implies key rotation exists — the copied blobs are ciphertext and worthless
  without the KEK. The manifest records *which* key; the key itself must be
  backed up separately, by a different mechanism, with different access control.
- **Configuration and environment**, which hold the key reference.
- **Point-in-time recovery.** This produces a crash-consistent snapshot pair, not
  PITR. PITR needs WAL archiving and is a different feature — named here so
  nobody assumes otherwise.

---

## Rejected alternatives

- **`pg_dump` + `rsync`, documented as a runbook.** This is effectively today's
  state. It has no manifest, so nothing detects a mismatched pair; no ordering
  guarantee, so the dump can reference missing blobs; and no verification, so a
  bad backup is indistinguishable from a good one until needed.
- **Taking the instance read-only for the window.** Removes the ordering problem
  outright, but deferred deletion already removes it at no availability cost.
  Rejected as the DEFAULT, not as a capability: `migration_readonly` exists and
  is audited, and §2 names the two cases where reaching for it is reasonable —
  a stored-form digest that must be stable across an in-place rewrite, and the
  snapshot-source path, where the quiescent moment is a snapshot rather than a
  whole copy window.
- **Logical export (a JSON/tar of files via the API).** Portable and
  version-independent, but loses ids, grants, ref-counts, trash state and
  sharing — so it cannot test whether *this* data survives an upgrade, only
  whether bytes can be re-imported.

---

## Open questions

1. **Reclaim interlock or grace period?** (§2) The interlock is precise but
   needs the backup job to coordinate with another job's pause state; the grace
   period is simpler but sets a global to serve a local need.
2. **Does the CI fixture carry its own Postgres version expectation?** A dump
   taken under PG 16 restoring into PG 13 is its own failure mode, separate from
   the migration head.
3. **Where do fixture bundles live?** In-repo (simple, but grows the clone
   forever), Git LFS, or release assets fetched by CI. Affects nothing in the
   format; decide before the first fixture is committed, because moving them
   later rewrites history.
4. **Should `expected.json` be generated for the DR profile too?** It costs
   little and would make every operator backup self-verifying on restore, not
   just the CI ones.
5. **Does the manifest carry a digest of each blob's STORED form?** New, from
   the § Three properties correction. Plaintext verification needs the key
   (decided), so a backup host that holds only ciphertext can prove nothing
   about content — but a stored-form digest would still let it detect bit-rot
   without any key at all, for 32 bytes per blob (~320 MB on a 10M-blob
   instance, which is why it is a question and not an obvious yes). A Merkle
   root over the sorted blob list is the cheap middle: one digest proves the set
   is intact, at the cost of not naming *which* blob rotted.
6. **Does selective recovery (Mode B) ship as a tool, or as a runbook?** The
   blob half is trivial and the temp-schema pivot is mechanical, but ref-count
   accounting, grant context, path collisions and chunk manifests all have to
   be right or the recovery quietly corrupts something. A documented runbook
   plus `restore --into-schema` (which does the `pg_restore` and stops) is
   honest and shippable early; a `oxicloud restore --path /Documents/x --at
   <bundle>` is the product answer and needs every bullet in § What makes Mode
   B harder answered first.

## Decisions taken 2026-11-15

Recorded here so the reasoning survives the diff, and because three of them
constrain the §1 format — which must be right first time, since old fixtures
have to stay readable by definition.

| # | decision |
|---|---|
| Verification needs the key | And the verifier reads it from the same `OXICLOUD_*` env / TOML config the server uses. `oxicloud backup verify` is therefore a key-holding operation; § Three properties no longer claims otherwise. |
| `blob_bytes` is the stored total | With `blob_logical_bytes` beside it. Ambiguity resolved before the format exists rather than after. |
| `blob_format_max` in the manifest | A second, independent gate next to `migration_head`. Blob readability is not a schema question. |
| `stored_bytes` lands now (§0b) | Pulled forward from the compression plan; additive, no format implications. |
| Vault drives are behavioural-only in `expected.json` | The server cannot verify what it cannot read; only the user can. |
