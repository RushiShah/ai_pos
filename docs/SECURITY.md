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
  Two exceptions to row separation, both read-only: the operator console may list businesses (name, country,
  status, date) to search and page them, and may read the help tickets businesses send to it.
- A portal link shows one customer or supplier their own orders only. Its secret is stored hashed, expires, and can
  be switched off.
- Emailed sign-in links are off until a business turns them on, work once, for 15 minutes, and still ask for the
  authenticator code where one is set up.
- Uploads pass a scanner before they are stored. It is a **stand-in** that refuses programs and the industry test
  virus; it does not detect real malware.
- Request logs hold the path and status only.

## What the installer must do

- TLS at the proxy; encrypted disks for the database, files and backups.
- Strong, unique values in `.env`, readable only by the service account; rotate them when staff leave.
- Keep images and packages updated. CI runs `pip-audit` and `npm audit`.

## Privacy requests

- Export: the owner downloads all of the business's data under Settings, or one person's from their customer record.
- Erasure of one customer: on their record. Name, contacts and notes go; sales and invoices stay, because tax law
  usually requires you to keep them, and details printed on an issued invoice remain in it.
- What is held about people: staff (name, email, hours, pay rate, actions), customers (contacts, purchases, notes),
  suppliers (contacts, bank details). Decide how long to keep each and on what legal basis; publish a privacy notice.
- Closing a business: the owner closes it; after 30 days `python -m app.platform.cli purge <id>` (run where
  `OWNER_DATABASE_URL` is set) erases its database records. Uploaded files and backups expire separately.

## If something goes wrong

Name one person to lead and one to write down what happens and when.

1. **Contain.** Suspend the affected business in the platform console, or stop the proxy. Revoke API keys, portal
   links and till devices; reset passwords; change exposed secrets.
2. **Preserve.** Copy the logs and the database before changing anything else. Request and trace IDs tie log lines
   together; each business's audit log shows who did what.
3. **Assess.** Which businesses, which people, what kind of data, from when to when.
4. **Tell.** The affected businesses without delay, and regulators where the law requires it (GDPR allows 72 hours).
5. **Fix and review.** Close the cause, restore if needed, and record what will prevent it happening again.

## Known gaps

No external penetration test or PCI assessment has been done. Card numbers are never handled, because payment is
simulated; a real provider must keep them on its own pages or devices. Uploads are not scanned by a real virus
scanner. A till stores its product list and unsent sales in the browser, unencrypted: revoke a lost till's device
so it cannot sign in again.
