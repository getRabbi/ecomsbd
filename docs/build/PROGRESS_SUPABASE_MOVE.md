# Supabase move: Seoul (OLD) to Singapore (NEW)

Runbook: `docs/runbooks/SUPABASE_MOVE.md`. No refs, keys, addresses or account numbers here: the
repository is public. The numbers are in the git-ignored backup folder.

| Phase | State | Result |
| --- | --- | --- |
| 0 Preflight | done, 2026-12-22 | see below |
| 1 Auth settings in NEW | part done | open: SMTP, the confirm template, the e-mail limit, the NEW callback at Google |
| 2 Bridge for installed phones | live since 2026-12-22 18:24 UTC | PR #195, main `f04b8e9`; legacy settings empty |
| 3 Rehearsal into NEW | done, 2026-12-22 | everything matches; 5 min 21 s in all; NEW empty again |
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
- NEW: Singapore, PostgreSQL 17.12, UTC, same extensions, same 44 columns in the two account tables, signs
  with ES256, was empty. Its `search_path` has no `"$user"`, which changes nothing: no schema has that name.

## Phase 1

- Set and read back: Site URL, the three redirect URLs, e-mail with confirmation, 8-digit code, phone,
  anonymous and Facebook off. Data API off; Auth still answers.
- Templates cannot be changed on the free plan before custom SMTP is set, so SMTP comes first.
- OLD read with its own token and compared field by field. Google (same web client, its secret checked with
  Google) and Apple (native) are set as in OLD. OLD also allows two retired redirect addresses, left out on purpose.
- Google does not accept the NEW callback address yet; it has to be added to the web client.
- Left: SMTP with its password, then the confirm template and subject and 30 e-mails an hour, as in OLD.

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
- Rehearsal, 18:30 to 18:35 UTC, production running: dump 81 s, restore 204 s, revoke 25 s (3,584 open grants
  before, 0 after), accounts 4 s, verify 6 s. All 224 tables, accounts, ids and password hashes match.
  `verify_restore.py` passes, `a77001`.
- The test account signs in on NEW with its old password and the same id. The API of `f04b8e9`, run locally
  against NEW with the bridge on (no worker, no Redis, no provider keys), opens the same shop for a NEW and an
  OLD token and refuses a broken signature. A throwaway account is gone after `delete_auth_identity`.
- `reset`: 0 tables and 0 accounts left in NEW.
