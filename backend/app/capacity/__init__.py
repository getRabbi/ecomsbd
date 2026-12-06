"""Launch capacity checks for the marketplace (V5 WP-M7.1, spec §1.7).

* :mod:`app.capacity.sizes` — PostgreSQL bytes per row, estimated from the
  models or measured on a database.
* :mod:`app.capacity.projection` — database growth per table and Cloudflare
  Worker requests per day for 1k / 5k / 10k daily active creators
  (``python -m app.capacity.projection``).
* :mod:`app.capacity.bench` — every V5 cron job in its own process: seconds,
  peak memory, rows written (``python -m app.capacity.bench``).
* :mod:`app.capacity.load` — staged HTTP load on the feed, ``/go``, the landing
  form and the public pages (``python -m app.capacity.load``). Refuses the
  production hosts.

None of this runs in the API or the worker.
"""
