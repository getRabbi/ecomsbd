# Staff panel: the way in

The panel's pages are the `/admin/*` routes of `apps/web`, served only at a secret address on
`app.ecomsbd.com`. `/admin` itself is a 404. Never write the address in the repository, a pull
request, a log or a ticket.

```
browser → Cloudflare Access (proves an e-mail address)
        → ecomsbd-web Worker (lib/panel-route.ts): /<address>/… → page, /<address>/api/… → API
        → API /v1/admin/* (app/admin/auth.py): checks Access's signature, finds the person, their role
```

## Settings

| Where | Name | What |
|---|---|---|
| Worker secret `ecomsbd-web` | `ADMIN_PATH` | the address, without a slash: 12 to 64 of `a-z 0-9 -`. Missing or shorter = no panel |
| API | `CF_ACCESS_TEAM` | the Zero Trust team name (`name` of `name.cloudflareaccess.com`) |
| API | `CF_ACCESS_AUD` | the Access application's audience (AUD) tag |
| API | `ADMIN_ACCESS_REQUIRED` | `true` = every admin request must have passed Access. Needs the two above |
| API, optional | `CF_ACCESS_ACCOUNT_ID`, `CF_ACCESS_GROUP_ID`, `CF_ACCESS_API_TOKEN` | the panel keeps the Access group equal to its people. The token needs only *Access: Organizations, Identity Providers, and Groups: Edit*; the group's whole list is overwritten |

Change the address: put the new `ADMIN_PATH` secret, change the path of the Access application, tell the
people ("Invite again" on the People page sends it).

## People

The People page (SUPERADMIN): invite by e-mail address with a role, change the role or the end date, remove
access. Removing works on the person's next click. One SUPERADMIN without an end date always stays.
Without the optional settings, add or take off the address in the Access policy as well: the API alone
decides who gets in, but Access must let them reach it.

A sign-in, a refusal (at most one a minute per caller) and every change of people are in `audit_logs`:
`admin.authenticated`, `admin.access_denied`, `admin.person_added`, `.person_changed`, `.person_revoked`.
After 10 refusals in 15 minutes a caller gets 429 until the window ends.

## Access is down, or nobody can get in

1. The emergency key (an `ADMIN_API_TOKENS` entry) works on the panel's first screen, behind Access.
2. If Access itself is down, set `ADMIN_ACCESS_REQUIRED=false` and restart the API: `X-Admin-Token` then works
   by itself against the API. Turn it on again afterwards.

Scripts that call the admin API need the same: go through `/<address>/api/*` with an Access service token
(`CF-Access-Client-Id`, `CF-Access-Client-Secret`), an `Origin: https://app.ecomsbd.com` header for changes, and
their own `X-Admin-Token`.
