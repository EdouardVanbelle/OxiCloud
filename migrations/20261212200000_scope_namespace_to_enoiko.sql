-- Credential scopes move from the `oxicloud:` namespace to `enoiko:`.
--
-- The fork renamed the product; the scope namespace is the one piece of
-- stored credential data that follows it. `20261127080000_credential_scopes_to_areas`
-- introduced `oxicloud:` and set it as the column DEFAULT on both tables;
-- this rewrites the stored values and moves those defaults.
--
-- **The code does NOT depend on this migration having run.** `ScopeSet::parse`
-- accepts both namespaces (`SCOPE_PREFIX` and `LEGACY_SCOPE_PREFIX` in
-- `application/ports/scope_ports.rs`), which is deliberate and not
-- belt-and-braces: a scope string also rides in already-issued JWTs and in
-- whatever an app password holder has stored on their device, and a
-- migration cannot reach those. An unparseable scope fails CLOSED to an
-- empty set — a 403 on every scoped operation — so the parser has to keep
-- recognising `oxicloud:` well past this migration. This is housekeeping so
-- the stored rows read consistently; it is not what keeps anyone logged in.
--
-- Idempotent: the `WHERE` clauses match only rows still carrying the old
-- namespace, so a re-run is a no-op, and a row minted after the upgrade is
-- already in the new namespace and is left alone.
--
-- Not edited into `20261127080000_…`: that migration's checksum is recorded
-- on every instance where it has already run, and changing the file stops
-- those instances booting.

-- ── app passwords ───────────────────────────────────────────────────────────
UPDATE auth.app_passwords
   SET scopes = replace(scopes, 'oxicloud:', 'enoiko:')
 WHERE scopes LIKE '%oxicloud:%';

ALTER TABLE auth.app_passwords
  ALTER COLUMN scopes
  SET DEFAULT 'enoiko:files:rw,enoiko:calendar:rw,enoiko:contacts:rw,enoiko:sharing:ro';

-- ── device codes ────────────────────────────────────────────────────────────
UPDATE auth.device_codes
   SET scopes = replace(scopes, 'oxicloud:', 'enoiko:')
 WHERE scopes LIKE '%oxicloud:%';

ALTER TABLE auth.device_codes
  ALTER COLUMN scopes
  SET DEFAULT 'enoiko:files:rw,enoiko:calendar:rw,enoiko:contacts:rw,enoiko:sharing:ro';
