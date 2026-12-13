#!/usr/bin/env bash
# Unit-test `verify-docker-image.sh` against deliberately broken images.
#
# A verification step that cannot fail is worse than none: it reports success
# and nobody looks again. That is precisely the bug this gate replaces — the
# old "Verify image starts correctly" ran every command with `|| true` and
# exited 0 while the container lay dead in `docker ps -a`.
#
# So the gate itself is tested: three tiny Alpine images reproduce a healthy
# entrypoint and the two ways it has actually broken, and this asserts the
# script's verdict on each. Sibling of `test-docker-publish-tags.sh`, same
# role — unit-test the CI logic, not the product.
#
# Needs Docker. Builds three ~10 MB images; takes a few seconds.
set -euo pipefail

cd "$(dirname "$0")/.."
VERIFY="scripts/verify-docker-image.sh"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"; docker rmi -f enoiko-vtest:good enoiko-vtest:bad enoiko-vtest:silent >/dev/null 2>&1 || true' EXIT

pass=0; fail=0
expect() { # expect <label> <image> <want-rc>
    local label="$1" image="$2" want="$3" rc=0
    bash "$VERIFY" "$image" 0.9.1 >"$WORK/out" 2>&1 || rc=$?
    if [ "$rc" -eq "$want" ]; then
        printf 'PASS: %s (exit %s)\n' "$label" "$rc"; pass=$((pass+1))
    else
        printf 'FAIL: %s — wanted exit %s, got %s\n' "$label" "$want" "$rc"
        sed 's/^/    /' "$WORK/out"; fail=$((fail+1))
    fi
}

# A healthy entrypoint: resolves its user, rewrites /etc/passwd for PUID/PGID,
# then drops privileges. Same shape as the real entrypoint.sh.
cat > "$WORK/ep-good.sh" <<'EP'
#!/bin/sh
set -e
PUID="${PUID:-1001}"; PGID="${PGID:-1001}"
if [ "$(id -u)" -eq 0 ]; then
    CUR_UID="$(id -u enoiko)"; CUR_GID="$(id -g enoiko)"
    [ "$PGID" != "$CUR_GID" ] && sed -i "s/^enoiko:x:${CUR_GID}:/enoiko:x:${PGID}:/" /etc/group
    if [ "$PUID" != "$CUR_UID" ] || [ "$PGID" != "$CUR_GID" ]; then
        sed -i "s/^enoiko:x:${CUR_UID}:${CUR_GID}:/enoiko:x:${PUID}:${PGID}:/" /etc/passwd
    fi
    exec su-exec enoiko "$@"
fi
exec "$@"
EP

# BREAKAGE 1 — `su-exec` names a user the image never created. The LOUD one:
# the container dies on every boot with "getpwnam(...): Invalid argument".
sed 's/su-exec enoiko/su-exec oxicloud/' "$WORK/ep-good.sh" > "$WORK/ep-bad.sh"

# BREAKAGE 2 — only the /etc/passwd anchor still names the old user. The
# SILENT one: nothing errors, the container starts, PUID/PGID is ignored and
# it runs as the wrong uid with volume ownership quietly incorrect.
sed 's|s/\^enoiko:x:${CUR_UID}:${CUR_GID}:/enoiko:|s/^oxicloud:x:${CUR_UID}:${CUR_GID}:/oxicloud:|' \
    "$WORK/ep-good.sh" > "$WORK/ep-silent.sh"
grep -q 'oxicloud:x:' "$WORK/ep-silent.sh" \
    || { echo "FAIL: the silent-probe fixture did not apply — it would be identical to the healthy one"; exit 1; }

cat > "$WORK/Dockerfile" <<'DOCKER'
FROM alpine:3.24.0
ARG EP
ARG VER=0.9.1
RUN apk add --no-cache su-exec && \
    addgroup -g 1001 -S enoiko && adduser -u 1001 -S enoiko -G enoiko && \
    mkdir -p /app/static && echo '<html></html>' > /app/static/index.html && \
    printf '#!/bin/sh\necho "Enoiko v%s (branch=x commit=y)"\n' "$VER" > /usr/local/bin/enoiko && \
    chmod +x /usr/local/bin/enoiko
COPY --chmod=755 ${EP} /usr/local/bin/entrypoint.sh
LABEL org.opencontainers.image.version="${VER}"
ENTRYPOINT ["/usr/local/bin/entrypoint.sh"]
CMD ["sleep","3600"]
DOCKER

for v in good bad silent; do
    docker build -q --build-arg "EP=ep-$v.sh" -t "enoiko-vtest:$v" "$WORK" >/dev/null
done

expect "healthy image verifies"                         enoiko-vtest:good   0
expect "entrypoint naming a missing user is REJECTED"   enoiko-vtest:bad    1
expect "silent PUID/PGID no-op is REJECTED"             enoiko-vtest:silent 1

printf '\n─────────────────────────\nPassed: %s  Failed: %s\n' "$pass" "$fail"
[ "$fail" -eq 0 ]
