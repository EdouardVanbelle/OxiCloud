# Test credentials carry a `TEST` prefix

**Status:** proposed, not implemented. The convention and its one carve-out
are settled; the mechanical change and its verification are not done.

## The problem

GitGuardian flags the fixture credentials in `tests/`. The committed
exclusion (`.gitguardian.yaml`, and the same patterns in the dashboard)
silences them by PATH — `tests/**`, `**/*.test.*`, `benches/**`.

That trade is bad in one specific way: an excluded path is excluded for
*real* secrets too. A test file is exactly where someone pastes a live
token while debugging, and with `tests/**` excluded nothing would ever say
so.

## The convention

Every test credential that is **plausible** — i.e. shaped like something a
scanner would flag — starts with `TEST`:

```
TestPassword1!   →  TESTPassword1!
BobPassword1!    →  TESTBobPassword1!
CharliePicked3!  →  TESTCharliePicked3!
```

Then the GitGuardian rule becomes a **secret-pattern exclusion** instead
of a path exclusion, and the property Ed wanted falls out: a credential
literal anywhere in `tests/` that does NOT carry the prefix is still a
finding.

### The mechanism, and what is NOT known about it

Documented. Workspace settings → Secrets detection → Secret pattern
exclusions
(`dashboard.gitguardian.com/settings/secrets/secret-pattern-exclusions`):
*"The secret pattern you define must use the regular expression pattern."*
It links to specific repositories exactly as filepath exclusions do, and it
applies **retroactively** — *"newly created secret pattern exclusions will
also apply to existing secret incidents and these would therefore be
removed from your incidents table"* — so the backlog clears without
dismissing incidents one by one.

NOT documented, and therefore the gate on this whole plan:

- the regex **flavour** (PCRE, RE2, Python, JS) is never named;
- **what the regex is matched against** — the raw secret value, the whole
  line, or the detector's match span — is never stated. `^TEST` only works
  if it is the value, anchored at its start;
- case sensitivity, minimum length, and whether an over-broad pattern is
  rejected are all unstated.

**So step 0 is to prove the regex, not to edit 246 sites.** The dashboard
has a "test a secret pattern coverage" feature; run `^TEST` against a real
incident there first. If the match is against the line rather than the
value, the prefix convention needs a different anchor (or a different
marker entirely — e.g. a suffix, or a distinctive infix that needs no
anchoring), and the 246 edits would otherwise have bought nothing.

### ggshield cannot express this

`.gitguardian.yaml` has **no regex equivalent**. Its `ignored_matches`
entries take `match:` as *"the SHA256 of the occurrence obtained at output
or the secret itself"* — a hash or a literal, exact. So:

- the DASHBOARD gets the `^TEST` regex, and it is what gates the GitHub App;
- `.gitguardian.yaml` keeps PATH exclusions, because that is the only
  pattern-shaped tool it has. The two files therefore stay deliberately
  different, and the comment in `.gitguardian.yaml` should say so rather
  than look like drift.

That asymmetry is an argument for doing the dashboard regex FIRST and
treating the prefix refactor as the optional second half: the regex alone,
with no code change, already silences the incidents — it just cannot
distinguish a fixture from a real leak until the prefix exists.

### The carve-out

Fixtures whose value is **deliberately invalid** keep it, because the value
IS the assertion. Three exist:

| fixture | length | what it asserts |
|---|---|---|
| `short` | 5 | below the 8-char minimum |
| `sevench` | 7 | one below the minimum |
| `` | 0 | the empty case |

Prefixing `short` yields `TESTshort` — nine characters, which PASSES the
minimum, so the test expecting a 4xx would fail. These three are also the
only fixtures a scanner will never flag (low entropy, dictionary words), so
they do not need the prefix for the exclusion to work. The rule costs
nothing by excluding them.

## Scope

- **113 of 116** distinct literal values to prefix, **246 occurrences**
  across **77 files** (`tests/api/*.hurl`, `tests/oidc/*.hurl`).
- `tests/api/test.env`'s `password=TestPassword1!` becomes
  `TESTPassword1!`. The **176** sites already using `{{password}}` need no
  edit — they resolve through `--variables-file`, which `tests/api/run.sh`
  already passes.
- Playwright (`tests/e2e/**`) and Vitest (`**/*.test.ts`) fixtures follow
  the same rule.
- `benches/` carries three literals, one of which —
  `Xk29-a83Q-p01M-77zL` in `bench_round19_micro.rs`, commented "NC
  app-password shape" — is the single most scanner-trippable string in the
  repo. It gets the prefix too.

## What makes this safe to sed, and what does not

Checked before proposing:

- **No password-derived value is pinned.** The pinned hashes in the suite
  (`dedup_create`, `refcount_cascade`, `chunked_upload_cap`, …) are CONTENT
  hashes, unaffected by a password change. OPAQUE scenarios compute
  registration and login messages at runtime via the
  `opaque-hurl-helper` bin, so nothing derived is committed.
- **No max-length or exact-length password assertion exists**, so growing a
  password by four characters cannot overflow one.
- **Strength validation is unaffected** — `TEST` adds uppercase letters to
  values that already satisfy the complexity rule.
- **The three short fixtures are the whole risk**, and the carve-out covers
  them.

A blind `sed` is still wrong: a password string may appear in an expected
error message or a `[Captures]` reference, so each file needs its literals
changed consistently rather than pattern-matched once.

## Verification

The change is mechanical but its blast radius is the whole API suite:

```bash
just api-test          # the gate — Ed's shared DB, run on request only
just test              # inline Rust fixtures, if any are touched
npm run test:unit      # Vitest fixtures
```

Red-then-green is not available here (there is no bug to reproduce), so the
evidence is simply that the suite is green before and after.

## Follow-on, once it lands

1. Add the `^TEST` regex under the dashboard's secret-pattern exclusions,
   linked to this repo, and REMOVE the filepath exclusions there — that is
   what restores the signal for the GitHub App. `.gitguardian.yaml` keeps
   its path globs, since ggshield has no regex form; prefix the three
   `benches/` literals so that glob can go.
2. Mirror it in the dashboard (Settings → Secrets detection), which is what
   actually gates the GitHub App.
3. Record the convention in `AGENTS.md` under the test-organisation
   section, so it is a rule agents apply rather than a fact they rediscover.
4. The remaining blind spot is unaffected either way: inline
   `#[cfg(test)]` fixtures live in `src/` beside production code
   (`password_hasher.rs`'s `test_password_123`), and no path or prefix rule
   should ever exclude `src/`. Those stay on `ignored_matches`.
