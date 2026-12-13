#!/usr/bin/env bash
# The Dockerfile's runtime user and entrypoint.sh must name the SAME user.
#
# This caught a rename that split them: the Dockerfile created `enoiko`
# while entrypoint.sh still did `su-exec oxicloud`, `id -u oxicloud` and
# `sed -i "s/^oxicloud:x:…"` on /etc/passwd. Two different failure modes,
# and only the first is loud:
#
#   * `chown -R oxicloud:enoiko` failed the BUILD — a mismatched pair is a
#     hard error, so CI stopped. Cheap to find.
#   * the entrypoint's references fail at RUNTIME. The image builds, ships,
#     and dies on start with "unknown user". Worse: had only the sed anchor
#     been left behind, PUID/PGID would have silently stopped working —
#     no error, just the wrong uid, and volume ownership quietly wrong.
#
# A unit test cannot see this (it spans a Dockerfile and a shell script),
# and a Docker build only catches the loud half, so it is a static check.
set -euo pipefail

cd "$(dirname "$0")/.."

fail=0
note() { printf '  %s\n' "$1"; }

# The user the runtime stage creates. `adduser -u <uid> -S <name> -G <group>`
dockerfile_user="$(grep -oE 'adduser +-u +[0-9]+ +-S +[A-Za-z0-9_-]+' Dockerfile | awk '{print $NF}' | head -1)"
dockerfile_group="$(grep -oE 'addgroup +-g +[0-9]+ +-S +[A-Za-z0-9_-]+' Dockerfile | awk '{print $NF}' | head -1)"

if [ -z "$dockerfile_user" ] || [ -z "$dockerfile_group" ]; then
    note "FAIL: could not find adduser/addgroup in Dockerfile"
    exit 1
fi

if [ "$dockerfile_user" != "$dockerfile_group" ]; then
    note "FAIL: Dockerfile creates user '$dockerfile_user' but group '$dockerfile_group'"
    fail=1
fi

# Every --chown / chown in the Dockerfile must use that user:group pair.
while read -r owner; do
    [ -z "$owner" ] && continue
    if [ "$owner" != "${dockerfile_user}:${dockerfile_group}" ]; then
        note "FAIL: Dockerfile chowns to '$owner', expected '${dockerfile_user}:${dockerfile_group}'"
        fail=1
    fi
done < <(grep -ohE '(--chown=|chown +-R +)[A-Za-z0-9_-]+:[A-Za-z0-9_-]+' Dockerfile | grep -oE '[A-Za-z0-9_-]+:[A-Za-z0-9_-]+$')

# entrypoint.sh must reference the same name everywhere it names a user:
# su-exec, id -u/-g, chown, and the /etc/passwd + /etc/group sed anchors.
# A name here that the Dockerfile never created fails at RUNTIME, not build.
while read -r name; do
    [ -z "$name" ] && continue
    if [ "$name" != "$dockerfile_user" ]; then
        note "FAIL: entrypoint.sh names user '$name', but the Dockerfile creates '$dockerfile_user'"
        fail=1
    fi
done < <(
    {
        grep -ohE 'su-exec +[A-Za-z0-9_-]+' entrypoint.sh | awk '{print $2}'
        grep -ohE 'id +-[ug] +[A-Za-z0-9_-]+' entrypoint.sh | awk '{print $3}'
        grep -ohE 'chown +-R +[A-Za-z0-9_-]+:' entrypoint.sh | sed -E 's/.*chown +-R +([A-Za-z0-9_-]+):/\1/'
        # The sed anchors: s/^<name>:x:…
        grep -ohE 's/\^[A-Za-z0-9_-]+:x:' entrypoint.sh | sed -E 's|s/\^([A-Za-z0-9_-]+):x:|\1|'
    } | sort -u
)

if [ "$fail" -ne 0 ]; then
    note ""
    note "The container user must be one name across Dockerfile and entrypoint.sh."
    exit 1
fi

printf 'container user consistent: %s:%s\n' "$dockerfile_user" "$dockerfile_group"
