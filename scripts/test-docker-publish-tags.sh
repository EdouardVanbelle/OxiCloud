#!/usr/bin/env bash
# =============================================================
# Unit tests for `scripts/compute-docker-tags.sh`.
#
# Exercises every trigger channel the docker-publish workflow
# supports, plus the invalid-input path. Runs standalone in
# under a second — cheap regression check to lock the tag-set
# contract before pushing changes to `.github/workflows/
# docker-publish.yml`.
#
# Run:
#   bash scripts/test-docker-publish-tags.sh
# =============================================================

set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
SCRIPT="$SCRIPT_DIR/compute-docker-tags.sh"

if [ ! -f "$SCRIPT" ]; then
    echo "compute-docker-tags.sh not found at $SCRIPT" >&2
    exit 2
fi

REGISTRY_IMAGE=enoiko/enoiko
GHCR_REGISTRY_IMAGE=ghcr.io/enoiko/enoiko

pass=0
fail=0

# Runs the script with the given env, compares stdout against expected.
# `env "$@" bash ...` passes the env vars only for this invocation so
# leftover state from a prior case can't leak across.
expect() {
    local name="$1" expected="$2"
    shift 2
    local actual rc
    actual=$(env -i \
        REGISTRY_IMAGE="$REGISTRY_IMAGE" \
        GHCR_REGISTRY_IMAGE="$GHCR_REGISTRY_IMAGE" \
        PATH="/usr/bin:/bin" \
        "$@" \
        bash "$SCRIPT" 2>&1)
    rc=$?
    if [ "$rc" -ne 0 ]; then
        echo "FAIL: $name — script exited $rc:"
        echo "$actual" | sed 's/^/    /'
        fail=$((fail + 1))
        return
    fi
    if [ "$actual" = "$expected" ]; then
        echo "PASS: $name"
        pass=$((pass + 1))
    else
        echo "FAIL: $name"
        echo "  expected:"
        echo "$expected" | sed 's/^/    /'
        echo "  actual:"
        echo "$actual" | sed 's/^/    /'
        fail=$((fail + 1))
    fi
}

expect_fail() {
    local name="$1"
    shift
    if env -i \
        REGISTRY_IMAGE="$REGISTRY_IMAGE" \
        GHCR_REGISTRY_IMAGE="$GHCR_REGISTRY_IMAGE" \
        PATH="/usr/bin:/bin" \
        "$@" \
        bash "$SCRIPT" >/dev/null 2>&1
    then
        echo "FAIL: $name (script should have exited non-zero)"
        fail=$((fail + 1))
    else
        echo "PASS: $name"
        pass=$((pass + 1))
    fi
}

# ── Happy paths ─────────────────────────────────────────────────

expect "push to main → :main only, no :latest" \
"version=main
channel=main
tags:
  enoiko/enoiko:main
  ghcr.io/enoiko/enoiko:main" \
    EVENT_NAME=push GITHUB_REF=refs/heads/main

expect "push of version tag → :<v> + :latest" \
"version=0.8.7
channel=release
tags:
  enoiko/enoiko:0.8.7
  enoiko/enoiko:latest
  ghcr.io/enoiko/enoiko:0.8.7
  ghcr.io/enoiko/enoiko:latest" \
    EVENT_NAME=push GITHUB_REF=refs/tags/v0.8.7

expect "release event → :<v> + :latest" \
"version=0.9.0
channel=release
tags:
  enoiko/enoiko:0.9.0
  enoiko/enoiko:latest
  ghcr.io/enoiko/enoiko:0.9.0
  ghcr.io/enoiko/enoiko:latest" \
    EVENT_NAME=release RELEASE_TAG=v0.9.0

expect "workflow_dispatch with 'v' prefix" \
"version=1.0.0
channel=release
tags:
  enoiko/enoiko:1.0.0
  enoiko/enoiko:latest
  ghcr.io/enoiko/enoiko:1.0.0
  ghcr.io/enoiko/enoiko:latest" \
    EVENT_NAME=workflow_dispatch DISPATCH_VERSION=v1.0.0

expect "workflow_dispatch without 'v' prefix (permissive)" \
"version=1.0.0
channel=release
tags:
  enoiko/enoiko:1.0.0
  enoiko/enoiko:latest
  ghcr.io/enoiko/enoiko:1.0.0
  ghcr.io/enoiko/enoiko:latest" \
    EVENT_NAME=workflow_dispatch DISPATCH_VERSION=1.0.0

# A PRERELEASE must not move `:latest`.
#
# This fixture previously asserted the opposite — `0.9.0-rc1` claiming
# `:latest` — which meant shipping a release candidate for people to test
# would silently become the version every `docker pull` returned. A one-way
# mistake: by the time anyone notices, they have already pulled it.
#
# Caught while preparing a deliberate `v0.10.2-test1` tag to exercise the
# release flow, which would have created `:latest` pointing at a test build.
expect "prerelease publishes its own tag only, never :latest" \
"version=0.9.0-rc1
channel=release
tags:
  enoiko/enoiko:0.9.0-rc1
  ghcr.io/enoiko/enoiko:0.9.0-rc1" \
    EVENT_NAME=release RELEASE_TAG=v0.9.0-rc1

# The shape Ed is about to push, pinned explicitly: a `-test1` suffix is a
# prerelease like any other.
expect "a -test tag is a prerelease too" \
"version=0.10.2-test1
channel=release
tags:
  enoiko/enoiko:0.10.2-test1
  ghcr.io/enoiko/enoiko:0.10.2-test1" \
    EVENT_NAME=push GITHUB_REF=refs/tags/v0.10.2-test1

# And a STABLE release still moves it — the behaviour being narrowed, not
# removed. Without this the change could be over-applied and nothing would
# notice that `:latest` had stopped moving at all.
expect "stable release still moves :latest" \
"version=2.0.0
channel=release
tags:
  enoiko/enoiko:2.0.0
  enoiko/enoiko:latest
  ghcr.io/enoiko/enoiko:2.0.0
  ghcr.io/enoiko/enoiko:latest" \
    EVENT_NAME=push GITHUB_REF=refs/tags/v2.0.0

# ── SKIP_DOCKERHUB path (forks without DOCKERHUB_TOKEN) ─────────

expect "push to main + SKIP_DOCKERHUB → GHCR only" \
"version=main
channel=main
tags:
  ghcr.io/enoiko/enoiko:main" \
    EVENT_NAME=push GITHUB_REF=refs/heads/main SKIP_DOCKERHUB=true

expect "release + SKIP_DOCKERHUB → GHCR :<v> + :latest only" \
"version=0.9.0
channel=release
tags:
  ghcr.io/enoiko/enoiko:0.9.0
  ghcr.io/enoiko/enoiko:latest" \
    EVENT_NAME=release RELEASE_TAG=v0.9.0 SKIP_DOCKERHUB=true

expect "dispatch + SKIP_DOCKERHUB → GHCR :<v> + :latest only" \
"version=1.0.0
channel=release
tags:
  ghcr.io/enoiko/enoiko:1.0.0
  ghcr.io/enoiko/enoiko:latest" \
    EVENT_NAME=workflow_dispatch DISPATCH_VERSION=v1.0.0 SKIP_DOCKERHUB=true

expect "explicit SKIP_DOCKERHUB=false behaves like default (both registries)" \
"version=main
channel=main
tags:
  enoiko/enoiko:main
  ghcr.io/enoiko/enoiko:main" \
    EVENT_NAME=push GITHUB_REF=refs/heads/main SKIP_DOCKERHUB=false

# ── Case-safety — GHCR / DH reject mixed-case names ─────────────
#
# Regression pin: `${{ github.repository_owner }}` inserts a
# GitHub username verbatim, which is often mixed-case
# (e.g. EdouardVanbelle). The registries reject that with
# "repository name must be lowercase". The script normalises
# both inputs; these cases assert it.

# Local override so we can pass a mixed-case owner without touching
# the harness's defaults on other cases.
_orig_ghcr="$GHCR_REGISTRY_IMAGE"
_orig_dh="$REGISTRY_IMAGE"

GHCR_REGISTRY_IMAGE=ghcr.io/EdouardVanbelle/Enoiko \
REGISTRY_IMAGE=ghcr.io/EdouardVanbelle/Enoiko \
expect "mixed-case owner and image lowercased in tags" \
"version=main
channel=main
tags:
  ghcr.io/edouardvanbelle/enoiko:main" \
    EVENT_NAME=push GITHUB_REF=refs/heads/main \
    REGISTRY_IMAGE=enoiko/enoiko \
    GHCR_REGISTRY_IMAGE=ghcr.io/EdouardVanbelle/Enoiko \
    SKIP_DOCKERHUB=true

expect "release with mixed-case DH namespace lowercased" \
"version=0.8.7
channel=release
tags:
  enoiko/enoiko:0.8.7
  enoiko/enoiko:latest
  ghcr.io/edouardvanbelle/enoiko:0.8.7
  ghcr.io/edouardvanbelle/enoiko:latest" \
    EVENT_NAME=release RELEASE_TAG=v0.8.7 \
    REGISTRY_IMAGE=enoiko/enoiko \
    GHCR_REGISTRY_IMAGE=ghcr.io/EdouardVanbelle/Enoiko

REGISTRY_IMAGE="$_orig_dh"
GHCR_REGISTRY_IMAGE="$_orig_ghcr"
unset _orig_dh _orig_ghcr

# ── Error paths ─────────────────────────────────────────────────

expect_fail "unknown event rejected" \
    EVENT_NAME=cron GITHUB_REF=refs/heads/main

expect_fail "push without GITHUB_REF rejected" \
    EVENT_NAME=push

expect_fail "release without RELEASE_TAG rejected" \
    EVENT_NAME=release

expect_fail "dispatch without DISPATCH_VERSION rejected" \
    EVENT_NAME=workflow_dispatch

# ── Report ──────────────────────────────────────────────────────

echo ""
echo "─────────────────────────"
echo "Passed: $pass  Failed: $fail"
[ "$fail" -eq 0 ]
