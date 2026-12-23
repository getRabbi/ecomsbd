# Supabase move: Seoul (OLD) to Singapore (NEW)

Runbook: `docs/runbooks/SUPABASE_MOVE.md`. No refs, keys, addresses or account numbers here: the
repository is public. The numbers are in the git-ignored backup folder.

| Phase | State | Result |
| --- | --- | --- |
| 0 Preflight | done, 2026-12-22 | see below |
| 1 Auth settings in NEW | done, 2026-12-22 | as in OLD, field by field |
| 2 Bridge for installed phones | live since 2026-12-22 18:24 UTC | PR #195, main `f04b8e9`; legacy settings empty |
| 3 Rehearsal into NEW | done, 2026-12-22 | everything matches; 5 min 21 s in all; NEW empty again |
| 4 Cutover | done, 2026-12-22 19:43 UTC | 8 minutes of downtime, everything matches |
| 5 Checks after | done, 2026-12-22 | open: one real sign-up mail, Google sign-in by a person |
| 6 Phone app and docs | docs done | the AAB is not built: no upload keystore, Android SDK or JDK on this machine |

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
- The NEW callback is added to the web client; Google accepts it. SMTP has its own new key at Brevo.
- SMTP, the confirm template and subject and the limits are set. Of 244 fields only the redirect list differs.
- A sign-up on NEW was accepted and its mail handed to Brevo. It could not be read: the domain of our test
  inbox no longer exists. So the arrival of a code is not proven yet.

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
- The git-ignored `production.json` of the phone app has the NEW values (after the cutover); build number 315.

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

## Phase 4

| UTC | Step |
| --- | --- |
| 19:34:49 | CI and CD off, API and worker pinned to `f04b8e9`; new sign-ups off in OLD |
| 19:34:55 | API paused: downtime starts |
| 19:35:56 | worker stopped, outbox empty, nothing in use on OLD |
| 19:40:32 | dump 73 s, restore 173 s, revoke 17 s, accounts 3 s, verify 4 s: all 224 tables, accounts, ids and password hashes match, 0 open grants |
| 19:40:55 | secret group switched and read back, 110 -> 113 keys, the other 106 unchanged |
| 19:42:18 | API ready, `at_head`, connected to NEW, nothing connected to OLD |
| 19:42:50 | the test account opens the same shop through NEW and through OLD; orders, products, money, deals 200 |
| 19:43:08 | worker, web and site live: downtime ends |

- Live: API and worker `f04b8e9`, web version `a6cca34e`, site version `91afa31b`.
- Before: the same API build on OLD, web `330e34af`, site `dbd4d5e9`.
- Backups: one copy only, on the one disk of this machine. The operator agreed to that on 2026-12-23. OLD is untouched.

## Phase 5

- Web sign-in with a password, realtime refresh on the open Orders page, a test order made, edited and
  cancelled, an export written to R2 and read back, a password reset mail accepted, worker jobs running.
- A new sign-up on OLD is refused (`signup_disabled`). A legacy sign-in writes its counter line.
- A fresh dump of NEW is readable: 224 tables and the two account tables.
- 15-minute watch: 54 of 54 readiness samples 200; no 5xx, no `EMAXCONNSESSION`, no error line in the API or worker log.
- One query from the API: about 180 ms to OLD, about 213 ms to NEW (`Server-Timing` of `/health/ready`, half of its two
  queries). Slower, as expected: the API is still in the USA. The gain comes only when the API moves near Singapore.
- CI and CD on again at 19:59 UTC, one more rollout of the same build, no failed readiness sample.

## Left for the operator

1. Phone app: an AAB needs the upload keystore, the Android SDK and a JDK on this machine. Until sellers install
   that build, their phones use the bridge.
2. Google sign-in on web and phone by a person; one new sign-up with an e-mailed code.
3. The Supabase values in the Codemagic iOS group before the next iOS build.
4. A second copy of the backups on another disk; delete the two Supabase access tokens.
5. Do not pause or delete OLD: at least 30 days, and until the legacy sign-ins have nearly stopped. Installed apps
   use OLD's legacy `anon` key, so the announced end of those keys (early 2027) is the real deadline for updating.
