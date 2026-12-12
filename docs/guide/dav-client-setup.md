# DAV Client Setup

This page collects platform-specific connection steps for Enoiko's WebDAV, CalDAV, and CardDAV endpoints.

## Before you start: get an app password

Every DAV client — WebDAV, CalDAV, CardDAV — authenticates with an
**app password**, not your regular Enoiko account password. Your
account password is deliberately refused on `/webdav/`, `/caldav/`, and
`/carddav/`. This applies whether you signed up with a password, use
magic-link login, or authenticate via SSO/OIDC — app passwords are the
only credential shape that works uniformly across all account types.

**Generate one:**

1. Open Enoiko in your browser and sign in as usual.
2. Go to **Profile → App Passwords**.
3. Click **Create**, give it a memorable name (e.g. "Thunderbird laptop",
   "iPhone contacts"), and copy the token shown once.
4. Use your username + that token as the credentials in every DAV client
   below.

You can revoke a single app password without touching your account
password — useful if you lose a device or want to rotate the credential
in one specific client.

## Connection Summary

| Use case | URL |
| --- | --- |
| WebDAV file access | `https://your-enoiko-server/webdav/` |
| CalDAV calendar sync | `https://your-enoiko-server/caldav` |
| CardDAV contact sync | `https://your-enoiko-server/carddav` |

## WebDAV

### Windows Explorer

1. Open File Explorer
2. Right-click This PC and choose Add a network location or Map network drive
3. Enter `https://your-enoiko-server/webdav/`
4. Provide your Enoiko username and an **app password** (see
   [above](#before-you-start-get-an-app-password) — your regular account
   password will be rejected)

If Windows refuses the connection, check the `WebClient` service and verify these registry values under `HKEY_LOCAL_MACHINE\SYSTEM\CurrentControlSet\Services\WebClient\Parameters`:

- `BasicAuthLevel = 2` when Basic auth is required
- `FileSizeLimitInBytes` if you need to allow larger transfers

### macOS Finder

1. Open Finder
2. Choose Go -> Connect to Server or press Cmd+K
3. Enter `https://your-enoiko-server/webdav/`
4. Sign in with your Enoiko username and an **app password** (see
   [above](#before-you-start-get-an-app-password))

### Linux

- GNOME Files: use `davs://your-enoiko-server/webdav/`
- KDE Dolphin: use `webdavs://your-enoiko-server/webdav/`
- `davfs2`: mount `https://your-enoiko-server/webdav/` to a local directory

## CalDAV

### Apple Calendar

Use an advanced CalDAV account and point it at `https://your-enoiko-server/caldav`.

### Thunderbird

Create a network calendar and use a CalDAV location such as:

```text
https://your-enoiko-server/caldav/calendars/your-calendar-id
```

### Android with DAVx5

Use Login with URL and username, then point the base URL at `https://your-enoiko-server/caldav`.

### Outlook on Windows

Use a CalDAV plugin such as CalDAV Synchronizer and register the calendar endpoint explicitly.

## CardDAV

### Apple Contacts

Create a CardDAV account using `https://your-enoiko-server/carddav`.

### Thunderbird

Use a remote address book with a URL such as:

```text
https://your-enoiko-server/carddav/address-books/your-address-book-id
```

### Android with DAVx5

Use the CardDAV base URL `https://your-enoiko-server/carddav`.

### Outlook on Windows

Use a CardDAV-capable synchronizer and configure the remote address book endpoint explicitly.

## Troubleshooting

### WebDAV

- **401 Unauthorized on every request?** Almost always the wrong
  credential shape. Use an app password from *Profile → App Passwords*
  — the account password is refused deliberately (see
  [Before you start](#before-you-start-get-an-app-password) above).
- Make sure the URL includes `/webdav/`
- Use HTTPS in production
- Recheck the WebClient service on Windows

### CalDAV and CardDAV

- **401 Unauthorized?** Same rule as WebDAV — use an app password, not
  your account password.
- Use the full `/caldav` or `/carddav` base path
- Verify the calendar or address book identifier when the client asks for one
- If sync works on one client and not another, compare the exact URLs being used

## Related Pages

- [WebDAV](/guide/webdav)
- [CalDAV & CardDAV](/guide/caldav-carddav)