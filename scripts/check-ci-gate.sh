#!/usr/bin/env bash
# `all-checks` and `all-tests` must PARTITION every job in ci.yml.
#
# Those two jobs are the only required status checks in the branch ruleset,
# so a job in neither gates nothing — while the settings page still reads
# "2 required checks". Adding a job to ci.yml and forgetting to list it is
# the exact silent drift the aggregate jobs were introduced to remove, and
# without this check it would simply have moved from settings into the
# workflow.
#
# A partition, not just coverage: in BOTH is also an error. It would make a
# failure block twice and muddy which category the PR reports as broken,
# which is the whole reason the list is split.
#
# Deliberately dependency-free (no PyYAML, no js-yaml): this runs in
# `pre-pull-request` ahead of any install step, and ci.yml's shape is fixed —
# top-level job ids at two-space indent, `needs:` as a block list.
set -euo pipefail

cd "$(dirname "$0")/.."

python3 - <<'PY'
import re, sys

GATES = ("all-checks", "all-tests")

body = open(".github/workflows/ci.yml").read().split("\njobs:\n", 1)[1]
jobs = re.findall(r"^  ([a-z][a-z0-9_-]*):$", body, re.M)

for g in GATES:
    if g not in jobs:
        sys.exit(f"FAIL: ci.yml has no `{g}` job — it is a required status check")

def needs_of(gate):
    m = re.search(rf"^  {gate}:$(.*?)(?=^  [a-z]|\Z)", body, re.M | re.S)
    nm = re.search(r"^    needs:\s*\n((?:      - .*\n)+)", m.group(1), re.M)
    if not nm:
        sys.exit(f"FAIL: `{gate}` has no block-list `needs:` — write one entry per line")
    return set(re.findall(r"^      - ([a-z][a-z0-9_-]*)$", nm.group(1), re.M))

declared = {g: needs_of(g) for g in GATES}
expected = set(jobs) - set(GATES)

union = set().union(*declared.values())
both = declared[GATES[0]] & declared[GATES[1]]
missing = sorted(expected - union)
unknown = sorted(union - expected)

bad = False
if missing:
    bad = True
    print(f"FAIL: {len(missing)} job(s) are in neither gate, so nothing requires them:")
    for j in missing:
        print(f"    - {j}")
    print(f"\n  Add each to `all-checks` (static: lint, drift, build) or")
    print("  `all-tests` (executes the product).")
if both:
    bad = True
    print(f"FAIL: {len(both)} job(s) are in BOTH gates:")
    for j in sorted(both):
        print(f"    - {j}")
    print("\n  Pick one. In both, a failure blocks twice and the PR cannot say")
    print("  which category broke — which is why the list is split at all.")
if unknown:
    bad = True
    print(f"FAIL: a gate depends on {len(unknown)} job(s) that no longer exist:")
    for j in unknown:
        print(f"    - {j}")
if bad:
    sys.exit(1)

print(f"ci gates partition all {len(expected)} jobs: "
      f"all-checks={len(declared['all-checks'])}, all-tests={len(declared['all-tests'])}")
PY
