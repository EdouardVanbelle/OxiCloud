# Installing Enoiko from a Binary Release

Enoiko ships prebuilt binaries for common Linux and macOS platforms
attached to every tagged release on GitHub. This page covers downloading,
verifying, and running one.

If you'd rather run Enoiko as a container, see the Docker image at
`ghcr.io/enoiko/enoiko` (or `enoiko/enoiko` on Docker Hub — the same
image, published to both). If you're a Rust developer who just
wants the binary without hand-fetching a tarball, `cargo binstall
enoiko` picks the right archive for your host automatically.

## Which tarball do I want?

Every release attaches three tarballs plus a `SHA256SUMS` manifest.
Pick by your host's architecture and OS:

| Host | Tarball |
|---|---|
| Linux x86-64 (Intel / AMD servers, most VPS, WSL) | `enoiko-<version>-x86_64-unknown-linux-musl.tar.gz` |
| Linux ARM64 (Raspberry Pi 4/5, Ampere, Graviton, ARM servers) | `enoiko-<version>-aarch64-unknown-linux-musl.tar.gz` |
| macOS Apple Silicon (M-series) | `enoiko-<version>-aarch64-apple-darwin.tar.gz` |

The Linux tarballs link against musl, so they run on ANY glibc version
— Alpine, Debian, Ubuntu, Fedora, Arch, Rocky, and every version in
between. You never need to worry about `GLIBC_x.yy not found`.

**Intel macOS, Windows, and 32-bit ARM are not currently shipped as
prebuilt tarballs.** Intel Mac users have three fallbacks:

1. `cargo install enoiko --locked --features bundled-assets` from
   source (needs the Rust toolchain).
2. Docker: `docker pull --platform linux/amd64 ghcr.io/enoiko/enoiko`.
3. Run one of the two Linux musl tarballs inside a Linux VM
   (Multipass, Lima, UTM, etc.).

## Hardware notes

| Model | Notes |
|---|---|
| Pi 5 (4 GB / 8 GB) | Good experience |
| Pi 4 (4 GB / 8 GB) | Solid |
| Pi 4 (2 GB) | Works with face indexing disabled; expect swap under load |
| Pi 3 (any variant) | Marginal — only for a very light single-user personal cloud |
| Pi 2 / Pi Zero / Pi 1 | Not supported (1 GB RAM is below the practical floor) |
| Any ARM64 server | Good — the aarch64 tarball is what you want |
| Any x86-64 server from 2010 or newer | Good — Nehalem / Bulldozer + newer, per the release CPU baseline |

## Verifying the download

Every release ships a `SHA256SUMS` manifest listing every tarball with
its hash. Verify your download before extracting:

```
sha256sum -c SHA256SUMS
```

Only files present in the current directory are checked, so this
succeeds when just the tarball you downloaded matches its entry.

## Extracting

The archive lands as a per-version-per-triple directory next to it:

```
tar xzf enoiko-<version>-<triple>.tar.gz
cd enoiko-<version>-<triple>/
ls
# enoiko  example.env  LICENSE  README-install.md  README-themes.md  resources/
```

The archive contains:

- `enoiko` — the single self-contained binary. The server, all
  operator subcommands (`enoiko opaque setup`, `enoiko migrate
  nfc-filenames`, `enoiko storage select`, `enoiko geoip update`),
  and the SvelteKit web
  frontend are all baked in.
- `example.env` — every Enoiko environment variable documented with
  defaults. Copy to `.env` and edit as needed.
- `LICENSE` — the project license.
- `README-install.md` — a shorter version of this page for offline
  reference.

- `resources/themes/` — editable theme folders, including Slate and Basalt. Only the
  recovery theme `default` is embedded. Copy these folders to a persistent
  catalogue and set `OXICLOUD_THEMES_PATH` when installing outside this directory.
- `README-themes.md` — offline instructions for installing, modifying and removing
  themes. See also [theme management](../config/themes.md).

Keep customized themes across upgrades; do not replace them with the archive's
copy. `cargo binstall` installs only the executable; theme folders are installed
separately.

## Prerequisites

Only one moving part is required: a PostgreSQL 13+ instance with the
`pg_trgm` and `ltree` extensions available. Anything else you might
need is either baked into the binary or optional.

### Required

- **PostgreSQL 13+** with `pg_trgm` and `ltree` extensions. Any distro
  package works (Debian/Ubuntu's `postgresql`, Alpine's `postgresql`,
  Homebrew's `postgresql@17`, etc.). Cloud databases like Neon,
  Supabase, and RDS also work provided the two extensions are enabled.

### System libraries (usually pre-installed)

- **`ca-certificates`** — for outbound HTTPS (OIDC discovery, S3, magic
  links). Pre-installed on essentially every distribution.
- **`tzdata`** — timezone database. Pre-installed on nearly every
  distribution; alpine minimal images sometimes need it added.

### Optional

- **`ffmpeg`** — only needed if you want the server to extract a
  thumbnail frame from uploaded videos. When ffmpeg is missing the
  server logs a warning at boot and videos get a placeholder icon —
  everything else keeps working. If your client uploads video
  previews itself (some desktop and mobile clients do), or if you
  simply don't want thumbnails, set
  `OXICLOUD_ENABLE_VIDEO_THUMBNAILS=false` in your `.env` to silence
  the warning.

Distro install commands for the optional prerequisite:

| Distro | Command |
|---|---|
| Alpine | `apk add ffmpeg` |
| Debian / Ubuntu | `apt install ffmpeg` |
| Fedora / RHEL | `dnf install ffmpeg` (RPM Fusion for the full codec set) |
| Arch | `pacman -S ffmpeg` |
| macOS | `brew install ffmpeg` |
| Any Linux (portable) | grab a static build from https://github.com/BtbN/FFmpeg-Builds/releases and point `OXICLOUD_FFMPEG_PATH` at it |

## First run

The absolute minimum to boot the server is a PostgreSQL connection
string in `OXICLOUD_DB_CONNECTION_STRING`:

```
OXICLOUD_DB_CONNECTION_STRING="postgres://oxicloud:secret@localhost:5432/oxicloud" \
    ./oxicloud
```

`DATABASE_URL` is also accepted as a deprecated fallback (boots with
a `config.deprecated_env_var` audit warning) — new deployments
should set `OXICLOUD_DB_CONNECTION_STRING` instead.

The binary applies its embedded database migrations on startup, then
listens on `127.0.0.1:8086` by default. Open your browser at
`http://localhost:8086/` and follow the setup flow to create the first
admin account.

For anything more than a smoke test, copy `example.env` to `.env`,
edit it, and run `./oxicloud --config .env` — that pins the config
source and makes stray shell environment variables not silently leak
in.

## Running as a systemd service (Linux)

Move the binary to a system location and create a systemd unit. The
example below runs as a dedicated `enoiko` user, loads config from
`/etc/enoiko/enoiko.env`, and stores data under `/var/lib/enoiko`.

```
sudo useradd --system --home /var/lib/enoiko --create-home --shell /usr/sbin/nologin enoiko
sudo install -m 0755 enoiko /usr/local/bin/oxicloud
sudo mkdir -p /etc/enoiko
sudo cp example.env /etc/enoiko/enoiko.env
sudo chown -R enoiko:enoiko /etc/enoiko
sudo chmod 0640 /etc/enoiko/enoiko.env
```

Create `/etc/systemd/system/enoiko.service`:

```
[Unit]
Description=Enoiko self-hosted cloud storage
After=network-online.target postgresql.service
Wants=network-online.target

[Service]
Type=simple
User=enoiko
Group=enoiko
WorkingDirectory=/var/lib/enoiko
ExecStart=/usr/local/bin/oxicloud --config /etc/enoiko/enoiko.env
Restart=on-failure
RestartSec=5

# Sandbox — plenty of room to tighten further per your policy
NoNewPrivileges=true
ProtectSystem=strict
ProtectHome=true
ReadWritePaths=/var/lib/enoiko
PrivateTmp=true

[Install]
WantedBy=multi-user.target
```

Enable and start:

```
sudo systemctl daemon-reload
sudo systemctl enable --now enoiko
sudo systemctl status enoiko
journalctl -u enoiko -f
```

Terminate the reverse-proxy (nginx, Caddy, HAProxy, Traefik) in front
of it for TLS and public exposure — Enoiko itself binds plaintext
HTTP on `127.0.0.1` by default.

## Upgrading

Replace the binary and restart the service:

```
# Download and verify the new tarball
sha256sum -c SHA256SUMS
tar xzf enoiko-<new-version>-<triple>.tar.gz
cd enoiko-<new-version>-<triple>/

sudo systemctl stop enoiko
sudo install -m 0755 enoiko /usr/local/bin/oxicloud
sudo systemctl start enoiko
```

Database migrations apply automatically on startup. Rollbacks are not
supported by sqlx's migration model; if you need to roll back, stop
the server, roll back your Postgres data directory to a snapshot, and
install the previous binary.

### Upgrading from a release without a server owner

**Upgrade-only.** A fresh installation already has an owner: the
account created during first-run setup. Skip this section if you
installed from scratch.

Newer releases distinguish the **server owner** from ordinary
administrators. The owner is the one account other administrators
cannot act on — they cannot change its role, deactivate it, delete
it, or reset its password. Without that distinction, any
administrator can lock out any other, including you.

An upgraded instance starts with no owner, because the server has no
safe way to guess which administrator it should be — on a long-lived
instance the earliest admin is often not the current maintainer.
The server runs normally in this state; what it refuses is
administrator-on-administrator changes, with a log line pointing
here.

Name your owner once, on the server, with the database reachable:

```
enoiko user promote-to-owner <email-or-username>
```

Add `--dry-run` to see what it would change first. The command
refuses if an owner already exists — from then on, ownership moves
only by transfer, from the admin interface, by the owner themselves.

A running server can take up to 30 seconds to notice the change.

### Upgrading from a case-sensitive-usernames release

Releases that predate the case-insensitive-usernames change stored
`Alice`, `alice`, and `ALICE` as three separate accounts. The
current release treats usernames as case-insensitive (canonical
lowercase in the database). What happens on the first boot after
upgrade depends on your data:

**No mixed-case usernames.** The check is a no-op; the server
starts normally. Nothing to do.

**Mixed-case usernames with no collision.** The server
**auto-lowercases** them in one atomic transaction at boot and
continues. Each rename is recorded in the audit log
(`user.username_lowercased_on_boot`) and a WARN summary line
names the total count. `Alice` (with no `alice` row alongside)
becomes `alice`; no ops action needed. This covers the vast
majority of single-admin self-hosted deployments.

**Mixed-case usernames WITH a collision** (`Alice` + `alice`
both exist as active accounts). The server **refuses to boot**
— tiebreak requires a human. Run the migration:

```
# Preview the tiebreak — no writes.
sudo -u enoiko OXICLOUD_DB_CONNECTION_STRING="postgres://..." \
    /usr/local/bin/oxicloud migrate lowercase-usernames --dry-run

# Apply. Renames run in a single transaction; safe to re-run if aborted.
sudo -u enoiko OXICLOUD_DB_CONNECTION_STRING="postgres://..." \
    /usr/local/bin/oxicloud migrate lowercase-usernames
```

On collision, the migration picks a winner by `(last_login_at
DESC NULLS LAST, created_at ASC)` — most recently active keeps
the canonical lowercase name; the loser gets `alice-2`, `-3`, …
as a suffix. **Sessions and grants survive the rename** — both
key on the user's UUID, not the username.

Skipped in every path above: soft-deleted / disabled accounts
and OPAQUE-migrated users whose `username` column is NULL.
Neither blocks boot.

After the migration completes, restart the service:

```
sudo systemctl start enoiko
```

**Nextcloud desktop clients** will prompt a one-time re-sync on
their first PROPFIND after upgrade — the account URL case
changed. Data is safe (files re-verify via ETag, not re-uploaded).
DAVX5 (calendars, contacts) and NC mobile handle the URL case
change silently. **No client upgrade or reconfiguration is
required** — the server accepts uppercase URL segments (`Alice`
in `/remote.php/dav/files/Alice/...`) indefinitely.

The refusal message printed by the server on boot (collision
path only) includes the exact CLI command above, so you can't
miss it. Full plan and rationale in
`docs/plan/username-lowercase.md`.

**Explicit-preview path.** If you'd rather run the migration
before the binary swap — to review renames on your own schedule
or to gate a backup step — run `enoiko migrate
lowercase-usernames --dry-run` against the OLD binary's DB
first, then apply. On next boot the new binary sees a
lowercase-clean DB and the auto-rename path is a no-op.

## Installing via `cargo binstall`

If you already have the Rust toolchain and just want the binary
without hand-picking a tarball:

```
cargo binstall enoiko
```

`cargo-binstall` reads the URL template baked into the release
metadata, downloads the tarball for your host triple, verifies its
signature (when present), and installs `enoiko` into
`~/.cargo/bin`. This resolves to the same tarball you'd download by
hand.

## Where to go from here

- Environment reference — see [`docs/config/env.md`](../config/env.md)
  for every `OXICLOUD_*` variable and its default.
- Authentication setup (OPAQUE, OIDC, magic links) — see
  [`docs/config/authentication.md`](../config/authentication.md).
- Storage backends (local disk, S3, Azure Blob, encryption) — see
  [`docs/config/storage.md`](../config/storage.md) if present, or the
  entries under `OXICLOUD_STORAGE_*` in the environment reference.
- File a bug or a feature request — GitHub issues at
  https://github.com/Enoiko/enoiko.
