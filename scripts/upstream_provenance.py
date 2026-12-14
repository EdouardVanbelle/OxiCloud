#!/usr/bin/env python3
"""Normalise the provenance of commits cherry-picked from upstream OxiCloud.

Enoiko tracks upstream by cherry-picking. Three things must be true of every
such commit, and all three are easy to forget by hand:

1. it records WHICH upstream commit it came from;
2. that reference is CLICKABLE on GitHub;
3. issue references in the borrowed message point at UPSTREAM's tracker.

Why each one
------------
(1) ``git cherry-pick -x`` writes ``(cherry picked from commit <sha>)``. That
    is the canonical form — the Linux stable convention — and the only thing
    that survives rebasing, conflict resolution and context drift. Matching by
    content instead (``git cherry``, patch-id) degrades as the fork diverges:
    one renamed comment in the surrounding context changes the patch-id, and
    ``git cherry`` then reports an applied commit as missing. That happened
    here with the Dockerfile healthcheck pick.

(2) ``Enoiko/enoiko`` is NOT a GitHub fork of upstream (``fork: false``, no
    parent), so upstream commits sit outside this repository's network and a
    bare SHA renders as plain text. ``owner/repo@sha`` is the cross-repo form
    GitHub resolves. Added as a separate ``Upstream:`` line rather than by
    editing the trailer, because ``-x`` writes the trailer automatically and
    other tooling keys on its exact shape.

(3) A borrowed message saying ``#907`` means upstream's #907. Transplanted
    here it resolves to ``Enoiko/enoiko#907`` — which today does not exist, so
    GitHub renders plain text and nothing looks wrong. Reach #907 and it
    silently becomes a link to an unrelated issue of ours.

Appending trailers preserves the author's meaning. Leaving a reference that
will point somewhere wrong CHANGES the meaning, just with a delay — which is
why (3) is a fix rather than an edit of someone else's words.

Why Python and not shell
------------------------
The first version of this was bash with a perl regex nested inside an
unquoted heredoc, plus ``grep -c … || true`` fighting ``set -e``. It worked,
but a single quoting slip would silently mangle a commit message rather than
fail — the worst failure mode for a tool that rewrites history. The regex and
the newline handling here are the whole job, so they belong somewhere with
real string handling.

Usage
-----
    scripts/upstream_provenance.py --check [<range>]   # report, change nothing
    scripts/upstream_provenance.py --fix   [<range>]   # rewrite messages
    scripts/upstream_provenance.py --filter            # stdin -> stdout

``<range>`` defaults to ``origin/main..HEAD``. ``--filter`` is the mode
``git filter-branch`` invokes; it is not meant to be run by hand.

``--fix`` REWRITES HISTORY for that range: only use it on an unmerged branch,
and expect a force-push. It never touches file contents — it verifies that
itself against a backup branch and fails loudly if a tree changed.
"""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
import time

UPSTREAM_REPO = os.environ.get("UPSTREAM_REPO", "AtalayaLabs/OxiCloud")

# The `-x` trailer. Case-insensitive because git has used both spellings over
# the years, and a missed match here would mean a silently unlinked commit.
TRAILER_RE = re.compile(r"cherry picked from commit ([0-9a-f]{40})", re.I)

# A BARE issue reference: `#123` not already qualified and not inside a URL.
#
# The negative lookbehind rejects three things that are already correct:
#   `owner/repo#123`  -> preceded by a word char
#   `.../pull/123`    -> preceded by `/`
#   `##123`           -> preceded by `#`
# and the trailing \b stops it matching the digits of a longer token.
BARE_ISSUE_RE = re.compile(r"(?<![\w/#])#(\d+)\b")

UPSTREAM_LINE_RE = re.compile(r"^Upstream:\s", re.M)


def normalise(message: str) -> str:
    """Return *message* with provenance normalised. Idempotent.

    Only commits carrying an ``-x`` trailer are treated as borrowed. That
    distinction is load-bearing, not a nicety: in a message WE wrote, a bare
    ``#19`` means Enoiko/enoiko#19 and is already correct. Qualifying it would
    make it point at an unrelated upstream issue — turning a right reference
    into a wrong one, which is worse than the problem being solved.

    Checked against reality: five commits on ``main`` carry bare ``#NNN``
    (``#13-#19``, ``PR #17``) referring to this repository's own pull
    requests. An earlier version of this function rewrote by range rather
    than by provenance and would have corrupted every one of them.
    """
    borrowed = TRAILER_RE.search(message)
    out = BARE_ISSUE_RE.sub(rf"{UPSTREAM_REPO}#\1", message) if borrowed else message

    m = TRAILER_RE.search(out)
    if m and not UPSTREAM_LINE_RE.search(out):
        # Append as its own line, keeping exactly one trailing newline so the
        # message does not grow a blank line on every pass.
        out = out.rstrip("\n") + f"\nUpstream: {UPSTREAM_REPO}@{m.group(1)}\n"

    return out


def problems(message: str) -> list[str]:
    """Return human-readable problems with *message*, empty if clean."""
    found = []
    borrowed = TRAILER_RE.search(message)
    if borrowed and not UPSTREAM_LINE_RE.search(message):
        found.append("missing Upstream: line")
    # Only flag bare refs in BORROWED messages — see normalise().
    if borrowed and BARE_ISSUE_RE.search(message):
        refs = ", ".join("#" + n for n in BARE_ISSUE_RE.findall(message))
        found.append(f"bare issue reference ({refs})")
    return found


def git(*args: str) -> str:
    return subprocess.run(
        ["git", *args], capture_output=True, text=True, check=True
    ).stdout


def cmd_check(rng: str) -> int:
    bad = 0
    for sha in git("rev-list", rng).split():
        body = git("log", "-1", "--format=%B", sha)
        found = problems(body)
        if found:
            bad += 1
            subject = git("log", "-1", "--format=%s", sha).strip()[:44]
            print(f"  {sha[:9]}  {subject}")
            for p in found:
                print(f"      {p}")
    if bad:
        print(f"\n{bad} commit(s) need fixing. Run:")
        print(f"  {sys.argv[0]} --fix {rng}")
        return 1
    print(f"upstream provenance ok for {rng}")
    return 0


def cmd_fix(rng: str) -> int:
    backup = f"provenance-backup-{int(time.time())}"
    git("branch", backup, "HEAD")
    print(f"  safety branch: {backup}")

    env = dict(os.environ, FILTER_BRANCH_SQUELCH_WARNING="1")
    script = os.path.abspath(__file__)
    subprocess.run(
        ["git", "filter-branch", "-f", "--msg-filter",
         f"{sys.executable} {script} --filter", rng],
        check=True, env=env, capture_output=True, text=True,
    )

    # The one invariant worth asserting: messages changed, trees did not.
    if subprocess.run(["git", "diff", "--quiet", f"{backup}..HEAD"]).returncode:
        print(f"  ERROR: file contents changed — inspect against {backup}",
              file=sys.stderr)
        return 1
    print(f"  rewritten: messages only, trees identical to {backup}")
    return cmd_check(rng)


def main() -> int:
    ap = argparse.ArgumentParser(add_help=True, description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true", help="report problems, exit 1 if any")
    g.add_argument("--fix", action="store_true", help="rewrite messages (history!)")
    g.add_argument("--filter", action="store_true", help="stdin->stdout, for filter-branch")
    ap.add_argument("range", nargs="?", default="origin/main..HEAD")
    a = ap.parse_args()

    if a.filter:
        sys.stdout.write(normalise(sys.stdin.read()))
        return 0

    os.chdir(git("rev-parse", "--show-toplevel").strip())
    return cmd_fix(a.range) if a.fix else cmd_check(a.range)


if __name__ == "__main__":
    sys.exit(main())
