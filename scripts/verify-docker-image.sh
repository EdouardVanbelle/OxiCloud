#!/usr/bin/env bash
# Verify a built Enoiko image before anything is published.
#
# Shared by `docker-build.yml` (every PR) and `docker-publish.yml` (before
# the multi-arch push), because two copies of these assertions would drift
# exactly the way the container's user name did.
#
# Usage: verify-docker-image.sh <image-tag> <expected-version>
#
# ## Why the entrypoint is tested with `id` rather than by booting the server
#
# The server needs Postgres, so "is the container still up after 3s" is not
# a valid assertion — it exits legitimately without a database. That is why
# the check this replaces tolerated failure, printed the logs and passed
# regardless: a container that died on start was reported as success.
#
# `ENTRYPOINT` is entrypoint.sh and `CMD` is the server, so passing a command
# runs the FULL entrypoint — PUID/PGID rewrite of /etc/passwd, the chown, and
# `su-exec <user>` — and then execs that command instead of the server. `id -u`
# therefore reports the uid the server WOULD have run as, needs no database,
# and fails loudly if the entrypoint is broken.
#
# That is the gap this closes. A rename once left the Dockerfile creating
# `enoiko` while entrypoint.sh still said `su-exec oxicloud`; the image built
# cleanly, every check passed, and the container died on boot with
# "su-exec: getpwnam(oxicloud): Invalid argument".
set -euo pipefail

IMAGE="${1:?usage: verify-docker-image.sh <image-tag> <expected-version>}"
EXPECTED_VERSION="${2:?expected version (the build-arg value) is required}"

fail() { printf '❌ %s\n' "$1" >&2; exit 1; }
ok()   { printf '✅ %s\n' "$1"; }

printf '=== image ===\n'
docker image ls "$IMAGE"

# ── 1. the entrypoint resolves its user and drops privileges ────────────────
printf '\n=== entrypoint drops privileges ===\n'
if ! uid="$(docker run --rm "$IMAGE" id -u 2>&1)"; then
    printf '%s\n' "$uid" >&2
    fail "the entrypoint failed before it could exec. A container that cannot
   resolve its own user dies on every boot — this is the check that a
   half-renamed user:group pair would otherwise slip past."
fi
printf 'uid=%s\n' "$uid"
[ "$uid" = "1001" ] || fail "entrypoint ran as uid '$uid', expected 1001"
ok "entrypoint execs as uid 1001"

# ── 2. PUID/PGID retargeting, the SILENT failure mode ──────────────────────
# If only the /etc/passwd sed anchor drifts, nothing errors — the container
# starts, as the WRONG uid, and volume ownership is quietly incorrect. So the
# assertion is on the resulting uid, not on the exit status.
printf '\n=== PUID/PGID retargeting ===\n'
if ! uid568="$(docker run --rm -e PUID=568 -e PGID=568 "$IMAGE" id -u 2>&1)"; then
    printf '%s\n' "$uid568" >&2
    fail "the entrypoint failed with PUID/PGID set"
fi
printf 'uid=%s with PUID=568\n' "$uid568"
[ "$uid568" = "568" ] || fail "PUID=568 produced uid '$uid568' — the
   /etc/passwd rewrite did not take. Operators who set PUID/PGID (the
   documented TrueNAS path) would silently get the wrong uid."
ok "PUID/PGID rewrite applies"

# ── 3. the image carries what it claims ────────────────────────────────────
printf '\n=== image contents ===\n'
docker run --rm --entrypoint sh "$IMAGE" -c 'test -x /usr/local/bin/enoiko' \
    || fail "/usr/local/bin/enoiko is missing or not executable"
ok "binary present and executable"
docker run --rm --entrypoint sh "$IMAGE" -c 'test -f /app/static/index.html' \
    || fail "/app/static/index.html is missing — the SPA was not copied in"
ok "static assets present"

# ── 4. version: build-arg → build.rs → binary, and → OCI label ─────────────
# Two-sided: the string compiled into the binary and the label the Dockerfile
# stamps must BOTH match the version the runner computed. If they agree, the
# whole build-arg pipeline is intact.
printf '\n=== version (expected v%s) ===\n' "$EXPECTED_VERSION"
reported="$(docker run --rm --entrypoint /usr/local/bin/enoiko "$IMAGE" --version)"
printf 'binary:    %s\n' "$reported"
label="$(docker image inspect "$IMAGE" \
    --format '{{ index .Config.Labels "org.opencontainers.image.version" }}')"
printf 'OCI label: %s\n' "$label"

echo "$reported" | grep -q "v${EXPECTED_VERSION}" \
    || fail "binary reports a different version than the build-arg: expected v${EXPECTED_VERSION}, got '${reported}'"
[ "$label" = "$EXPECTED_VERSION" ] \
    || fail "OCI label mismatch: expected '${EXPECTED_VERSION}', got '${label}'"
ok "binary and OCI label both report v${EXPECTED_VERSION}"

printf '\n✅ image verified: %s\n' "$IMAGE"
