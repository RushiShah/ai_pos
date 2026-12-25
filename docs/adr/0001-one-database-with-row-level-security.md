# 1. One database, row-level security per business

**Status:** accepted.

**Decision.** Every business shares one PostgreSQL database. Each table with a `tenant_id` has forced row-level
security, and the application connects as a role that cannot bypass it.

**Why.** One thing to run, back up and upgrade, and isolation that does not depend on every query being right.

**Cost.** Work across businesses (jobs, the operator console) loops over them or needs a narrow, named exception
(the business list and support tickets). A very large customer cannot be moved to their own server without work.
