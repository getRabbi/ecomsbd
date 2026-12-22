# Moving to another Supabase project

What moves: the `public` schema and the sign-in accounts (`auth.users`, `auth.identities`).
The account ids stay the same: `auth_identities.provider_subject` is `auth.users.id`, so a new id
would cut a seller off from the shop. Sessions do not move; people sign in again on the web.

The projects are called OLD and NEW here. No refs, keys or addresses: this repository is public.
State of the move itself: `docs/build/PROGRESS_SUPABASE_MOVE.md`.

## The script

`infra/backup/move_supabase.py`, steps `dump restore revoke auth verify reset`. It needs the
PostgreSQL client programs of the server's major version or newer. The variables it reads are listed
at its top. It never prints a value, reads OLD in one read-only transaction, and refuses to write
unless the target is NEW and is not OLD.

| Step | What it does | Why |
| --- | --- | --- |
| dump | `public`, then the two account tables, data only; checksums of every table from the same snapshot | the checksums describe exactly what was dumped, also while people work |
| restore | leaves out `SCHEMA - public` and its comment | the schema exists already and the restore would stop there |
| revoke | takes every right on `public` from PUBLIC, `anon`, `authenticated`, also for future tables | a new project grants them everything on each restored table |
| auth | users, then identities, in one transaction | generated columns are left out by `pg_dump` |
| verify | migration, columns, indexes, constraints, RLS, rows and md5 of every table, accounts, ids, password hashes, grants | anything that differs stops the move |
| reset | drops the restored tables and copied accounts, nothing else | after a rehearsal |

Then `DATABASE_URL=... python infra/backup/verify_restore.py` on NEW.

## The bridge for installed phone apps

A phone app has the project address built in, so an app installed before the move keeps signing in on
OLD until it is updated. While these are set, the API accepts both:

| Variable | Value |
| --- | --- |
| `SUPABASE_LEGACY_URL` | OLD project origin |
| `SUPABASE_LEGACY_ANON_KEY` | OLD public key |
| `SUPABASE_LEGACY_SERVICE_ROLE_KEY` | OLD service key; without it the final account deletion fails |

- The token's issuer picks the project, and only that project's keys can verify it.
- A legacy token opens an account that exists already. It never creates or links one: the answer is
  `UNSUPPORTED_APP_VERSION` (426), "please update", in Bangla and English.
- If OLD cannot be reached, only old apps are affected.
- An account deletion removes the sign-in from both projects.
- Passwords are separate from the move on. A password changed on the web does not change on OLD, so an
  old app still wants the old password, and a reset asked for in an old app changes only OLD.

### Ending the bridge

Each legacy session writes one log line a day and process: `metric: legacy_sign_in`, with
`app_version` and `accepted`. End the bridge when these have nearly stopped, and not before 30 days:

1. Empty the three `SUPABASE_LEGACY_*` values together (half a set is refused at start-up) and
   redeploy the API and the worker.
2. Watch sign-ins for a day. To undo it, put the values back.
3. Only then pause or delete OLD.
