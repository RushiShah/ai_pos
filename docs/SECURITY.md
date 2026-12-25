# Security and privacy

## What the system does

- Each business's rows are separated by PostgreSQL row-level security, forced, under a database account that cannot
  bypass it. Tests check that every table with a business ID has it.
- Passwords and PINs are stored with Argon2. Sessions are server-side, in HttpOnly cookies, with CSRF tokens.
  Optional authenticator codes, IP allow-lists and lockouts.
- Every route needs a signed-in user, a till's device token or an API key, apart from a short list checked by tests.
- Permissions are checked on the server, by role and place. Sensitive actions are written to an append-only audit log.
- Rate limits on sign-in, the public API and each business. Security headers. Request size limit.
- API keys are stored hashed. Webhooks are signed and cannot be pointed at private network addresses.
- The platform operator cannot read a business's records; a time-limited, audited summary needs the owner's consent.
  The one exception to row separation: the operator console may list businesses (name, country, status, date) to
  search and page them.
- Request logs hold the path and status only.

## What the installer must do

- TLS at the proxy; encrypted disks for the database, files and backups.
- Strong, unique values in `.env`, readable only by the service account; rotate them when staff leave.
- Keep images and packages updated. CI runs `pip-audit` and `npm audit`.

## Privacy requests

- Export: the owner downloads all of the business's data under Settings.
- Erasure of one customer: not automated. Customer details are also inside past receipts, which tax law usually
  requires you to keep.
- Closing a business: the owner closes it; after 30 days `python -m app.platform.cli purge <id>` (run where
  `OWNER_DATABASE_URL` is set) erases its database records. Uploaded files and backups expire separately.

## If something goes wrong

1. Suspend the affected business in the platform console, or stop the proxy.
2. Revoke API keys and till devices; reset passwords.
3. Keep the logs and a database copy before changing anything.
4. Tell the affected businesses, and regulators where the law requires it.

## Known gaps

No external penetration test or PCI assessment has been done. Card numbers are never handled, because payment is
simulated; a real provider must keep them on its own pages or devices. Uploaded images are checked by type and size
but not scanned for malware. A till stores its product list and unsent sales in the browser, unencrypted: revoke a
lost till's device so it cannot sign in again.
