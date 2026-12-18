# ad_bonus_monthly

Job `ad_bonus_monthly` (worker cron 18:10 UTC = 00:10 Asia/Dhaka, every day; it acts on the
1st, and on the 2nd and 3rd for a shop that was missed). Code: `backend/app/credits/jobs.py`.

Each active shop gets `min(cap, rate × whole ৳1,000)` SMS and calls for last month's settled
creator deals (`app/fees/settled.py`), with the rates of that day's Pricing Book. It writes, in
one transaction per shop: one `promotion_ledger` row (`GRANT`, `AD_BONUS`,
`dedupe_key = ad_bonus:<month>:<tenant>`), one SMS pack and one call pack that end with the
month, and one notification.

**Nothing given?** It gives nothing while the Pricing Book does not meter SMS and calls, below
৳1,000 of deals, and to test or closed shops. The log line `ad bonus` has `granted` and `failed`;
`ad bonus not given` names the shop that failed.

**Re-run:** safe. The ledger key makes it once per shop and month. After the 3rd, grant the shop
by hand.
