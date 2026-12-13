# CI secrets: who can read them, and who cannot

What protects the publishing credentials, stated once so nobody has to
re-derive it — and so nobody relies on a control that is not one.

## The credentials

| name | scope | kind |
|---|---|---|
| `DOCKERHUB_USERNAME` | repository **variable** | public — it is half the image name |
| `DOCKERHUB_TOKEN` | repository **secret** | the only publishing credential |
| `GITHUB_TOKEN` | automatic, per-run | GHCR; scoped to the run, expires with it |

Referenced by exactly one workflow, `docker-publish.yml`.

## An outside contributor cannot reach the token

Three independent reasons, all of which must hold — so changing any one of
them is a security change, not a refactor:

1. **GitHub withholds secrets from `pull_request` runs originating in a
   fork.** This is unconditional: editing a workflow file inside the PR does
   not change it, because the run never receives the secrets to begin with.
2. **`docker-publish.yml` does not run on `pull_request` at all** — only
   `push` to `main`, `v*` tags, published releases, and `workflow_dispatch`.
3. **No workflow uses `pull_request_target` or `workflow_run`.** These are
   the triggers that run in the BASE repository's context — with secrets —
   against a fork's code, and they are the usual source of exactly this
   vulnerability. Adding either, especially combined with checking out the
   PR head, would open the hole that items 1 and 2 currently close.

## The exposure boundary is write access

Anyone who can push a branch can read the repository's secrets. Not a flaw
in this setup — it is true of every CI system — but it is worth stating
plainly, because the mechanism is not obvious:

`workflow_dispatch` runs the workflow file **as it exists on the chosen
branch**. So a collaborator can push a branch carrying a modified
`docker-publish.yml` and dispatch it; the secrets are provided, and the
modified file decides what happens to them.

While this repository has one member with write access, that is not a
practical concern. **It becomes one the day a collaborator is added**, and
the remedy already exists in GitHub:

- a `dockerhub` **environment** holding the credentials, with *required
  reviewers*, and `environment: dockerhub` on the publish job. Approval is
  then needed before anything reaches a registry, even from someone with
  write access.

Environment secrets are **not** less protected than repository secrets —
they are encrypted identically and never readable through the API or UI. They
are strictly *more* restricted: reachable only by a job that declares the
environment, and gateable behind protection rules. The reason the credentials
live at repository scope here is reachability, not secrecy: a job with no
`environment:` cannot see them, which is what once left `REGISTRY_IMAGE` as
the invalid `/enoiko` while both values sat in an environment of that name.

## Log masking is not a control

GitHub masks secret values in output. That prevents **accidental**
disclosure, and nothing more: base64-encoding the value, or printing it a
character at a time, defeats it trivially. Never treat a masked log as
evidence that a secret cannot escape, and never argue that a step is safe
because "it would be masked anyway".

One practical consequence of masking, in the other direction: holding a
PUBLIC value in `secrets` is actively harmful. `DOCKERHUB_USERNAME` is a
variable precisely so the image name prints as `enoiko/enoiko` rather than
`***/enoiko`, which would make a failed push unreadable.

## Half-configuration fails closed and quiet

`SKIP_DOCKERHUB` requires **both** halves — the variable and the secret —
because they live in different places in the settings UI and setting one
while forgetting the other is easy. With either missing, the run publishes
to GHCR and says nothing about Docker Hub, rather than failing at push time
with an invalid reference.

So "Docker Hub was skipped" means a missing credential, never a broken
build. Check `SKIP_DOCKERHUB` in the run log before looking anywhere else.
