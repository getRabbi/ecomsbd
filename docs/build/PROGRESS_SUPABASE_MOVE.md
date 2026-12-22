# Supabase move: Seoul (OLD) to Singapore (NEW)

Runbook: `docs/runbooks/SUPABASE_MOVE.md`. No refs, keys, addresses or account numbers here: the
repository is public. The numbers are in the git-ignored backup folder.

| Phase | State | Result |
| --- | --- | --- |
| 0 Preflight | OLD side done, 2026-12-22 | see below; waits for the NEW values |
| 1 Auth settings in NEW | open | waits for the NEW values |
| 2 Bridge for installed phones | live since 2026-12-22 18:24 UTC | PR #195, main `f04b8e9`; legacy settings empty |
| 3 Rehearsal into NEW | open | script practised locally; `dump` run once on OLD: 78 s |
| 4 Cutover | open | not between 30 December and 2 January |
| 5 Checks after | open | |
| 6 Phone app and docs | open | Flutter is on this machine; upload keystore, Android SDK and JDK are not |

## Phase 0

- The release before this one is finished: API and worker on `581a9ac`, `/health/ready` 200 `at_head`
  (`a77001`), no build running, Northflank CI and CD on.
- OLD: PostgreSQL 17.6, UTC, 224 tables, RLS on all, no policy, function, type or trigger of our own,
  no grant for PUBLIC, `anon` or `authenticated`. Far below the 500 MB of the free plan.
- OLD accounts: no MFA factor, no SSO user, no trigger on `auth.users`. Signs with ES256. On: e-mail,
  Google, Apple (native only, the hosted Apple flow has no client id).
- Three SUPABASE identities have no sign-in account in OLD. They were like that before the move;
  `verify` expects the same three in NEW.
- Rollback copy of the live secret group saved, git-ignored, with its sha256.
- PostgreSQL 17.10 client programs installed. Docker is not used.
- This machine has one disk, so the second backup copy needs a disk from the operator.

## Phase 2

- API: two issuers, each with its own keys; a legacy token never creates or links an account; account
  deletion covers both projects and sends `sb_secret_...` keys in `apikey` only.
- Practice of `move_supabase.py` between two local PostgreSQL 17 databases with made-up data and the
  open default grants of a new project: 3,584 open grants before `revoke`, 0 after; everything matches;
  a changed right, column right, RLS flag, password, constraint or table is caught; `reset` leaves
  nothing and refuses tables and accounts it did not create.

### Release of the bridge

- CI green, #195 merged 18:22 UTC. API and worker on `f04b8e9` at 18:24, no failed readiness sample.
- After it: `/health/ready` 200 `at_head`, the test account signs in with the same id and opens its shop,
  19 public pages answer 200, no error line in the API or worker log. Production is still on OLD.
- Rollback point: main `581a9ac`. No migration, web and site not deployed.
- The first CI run stopped at the secret scan: a made-up test token looked like a JWT. No real value was in it.
- Still to do from this phase: the NEW values in the git-ignored `production.json` of the phone app.

## Phase 3

- Trial `dump` of OLD through the session pooler, read only: works, 78 s. The files are in the git-ignored
  backup folder. This was not the rehearsal; that starts with a new dump.
