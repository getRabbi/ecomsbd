# Runbook: client addresses behind Cloudflare → Northflank (trusted-origin mode)

V5 M7, before merge (2026-12-06). Code is in; **nothing here has been done in
Cloudflare or Northflank yet**.

## Why
`api.ecomsbd.com` is proxied by Cloudflare and runs on Northflank. Rate limits
(OTP, login, public market pages, `/go`) key on the client address. Without
this mode the API takes the `X-Forwarded-For` entry `TRUSTED_PROXY_HOPS` from
the right (D3, default 1). If Northflank appends the Cloudflare edge's address,
that entry is the **edge**, so every visitor routed through the same edge
shares one bucket: one busy visitor can lock the others out.

Cloudflare puts the visitor's real address in `CF-Connecting-IP`, but anyone
can send that header straight to the Northflank origin. So the API trusts it
only when the request also carries a secret that only our Cloudflare zone adds.

## What the code does
- `ORIGIN_AUTH_SECRET` empty (default) → mode **off**, nothing changes.
- Set, and the request's `X-Origin-Auth` equals it (constant-time compare) →
  the client address is `CF-Connecting-IP` (must be one valid IPv4/IPv6
  address, else the D3 rule).
- Header missing or wrong → the D3 rule; any `CF-Connecting-IP` is ignored.
- The middleware removes `X-Origin-Auth` from the request before any handler
  runs; it is never logged, and the Sentry scrubber redacts it by name.
- In deployed environments the API refuses to start if the secret is set and
  shorter than 32 characters.
- Landing orders still use the web Worker's signed address first
  (`X-Market-Client-IP`), as before.

A mismatch (API and Cloudflare holding different values) never blocks
traffic: requests fall back to the D3 rule, i.e. per-edge buckets.

## Steps (operator)
Order matters: API first, then Cloudflare. Until both hold the same value the
API behaves exactly as today.

1. **Make the secret** on your own machine, never in chat or the repo:
   `python -c "import secrets; print(secrets.token_hex(32))"` (64 characters).
   Keep it in your password manager.
2. **Northflank:** project `ecomsbd` → the secret group / environment the
   `ecomsbd-api` service reads → add `ORIGIN_AUTH_SECRET=<the value>` → save
   and restart (redeploy the current build) `ecomsbd-api`. The worker does not
   serve HTTP and needs nothing. The API now accepts the header but nobody
   sends it yet.
3. **Cloudflare:** dashboard → zone `ecomsbd.com` → **Rules** → **Transform
   Rules** (newer dashboards: **Rules → Overview → Create rule → Request Header
   Transform Rule**) → **Modify Request Header** → **Create rule**:
   - Rule name: `API origin auth`
   - If incoming requests match → **Custom filter expression** →
     `(http.host eq "api.ecomsbd.com")`
     (Field `Hostname`, Operator `equals`, Value `api.ecomsbd.com`).
   - Then → **Set static** → Header name `X-Origin-Auth` → Value `<the value>`.
     "Set" overwrites a header a visitor sent with the same name.
   - **Deploy**. Leave other rules as they are; the free plan allows this
     rule.
4. Check that the DNS record `api` is still **Proxied** (orange cloud): a
   grey-cloud record bypasses the rule (the API then falls back to D3, safe
   but per-edge).

## Verify
1. Cloudflare dashboard → **Trace** (account home → Trace): URL
   `https://api.ecomsbd.com/health/live`, method GET → the trace lists
   `API origin auth` under request header modification.
2. Two visitors, one edge: on staging (or with `market_public_enabled` on),
   from one network run
   `for i in $(seq 121); do curl -s -o /dev/null -w "%{http_code}\n" https://api.ecomsbd.com/v1/public/market/categories; done | sort | uniq -c`
   → 120 × 200 and 1 × 429; then the same URL from another network (a phone
   on mobile data) right away → 200. Before this mode both could share the
   edge's bucket.

## Rotate
Set the new value in Northflank and in the Cloudflare rule within a few
minutes of each other (either order). In between, requests fall back to the
D3 rule; nothing is refused.

## Roll back
Disable the Cloudflare rule, or empty `ORIGIN_AUTH_SECRET` on `ecomsbd-api`
and restart. Either one alone turns the mode off.

## Notes
- Server-side calls from the web Worker to the API carry the Worker's
  Cloudflare address, as before; landing orders are keyed on the signed
  visitor address instead.
- `TRUSTED_PROXY_HOPS` still matters for requests without the header (direct
  origin calls, a disabled rule); keep it at 1 unless the staging check in
  `docs/V5_SECURITY_PRIVACY_REVIEW.md` finding 1 says otherwise.
