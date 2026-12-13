# Release order (API + worker on Northflank)

Since 2026-12-13. Written after the network-glass release (a70001) was rolled back: the new pod
was killed by its liveness probe before it finished booting, and the old pod went 503 the moment
the migration landed, because readiness demanded the exact migration head.

## Rules

1. **Every migration is additive (expand first).** New tables, new nullable columns, new indexes,
   new enum values. The previous build must keep working on the migrated schema.
   A destructive change (drop, rename, NOT NULL on existing rows, type change) ships in a
   **later** release, once no running build reads the old shape (contract).
2. **Readiness accepts a database that is ahead.** `/health/ready` is 200 when the DB revision
   is this build's head (`checks.database.state = at_head`) or a revision this build does not
   know (`ahead`). It is 503 when the revision is an older one in this build's history
   (`behind`) or there is none (`missing`). So migrating first never takes the running pods out.
3. **Probes** (ecomsbd-api): a startup probe on `/health/live` gives a slow boot 180 s
   (first check at 10 s, every 10 s, 17 failures). Liveness stays short and runs only after
   startup passes: `/health/live`, every 30 s, 3 failures. Never point liveness at `/health`
   or `/health/ready` (a database blip would restart the process). Readiness is `/health/ready`.
   The worker (arq, no HTTP port) has no probes.
4. The image ships precompiled bytecode (`compileall --invalidation-mode unchecked-hash`):
   boot is CPU-bound on 0.2 vCPU.

## Order

Production stays on the old build until the migration step.

1. Northflank CI and CD paused on ecomsbd-api while main is ahead of production.
2. `pg_dump` of the public schema (keep the file name with the revision and UTC time).
3. Run the migration (`alembic -x database-only=true upgrade head`). The running build stays
   ready with `checks.database.state = ahead`. If it does not, stop: the migration was not additive.
4. Deploy the new build to the API, then the worker. Confirm `/health/ready` 200 with
   `at_head`. Then the web.
5. Wait 2 minutes, light smoke (each changed URL once, 2 s apart), 10-minute watch.
6. Resume Northflank CI and CD on ecomsbd-api.

Record each pod's boot time: container `createdAt` to the "Application startup complete" log line.

## Rollback (pre-approved, do not wait)

After any deploy step: if `/health/ready` is not 200 within 5 minutes, or the smoke fails, put the
API and worker back on the previous build at once (web: its previous version), then report.

Leave the database where it is: the old build is ready on an `ahead` database because the
migration was additive. Ask before any `alembic downgrade`.
