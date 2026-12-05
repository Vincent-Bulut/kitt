Concurrency, caching and memory
===============================

The endpoints are synchronous ``def`` functions, so FastAPI runs them in a thread pool:
several requests execute **in parallel threads of the same process**. Shared state must
therefore be thread-safe. Three rules follow.

Rule 1 — never call yfinance directly
-------------------------------------

yfinance is not thread-safe: ``yf.download`` collects its results in a module-level
dict (``yfinance.shared._DFS``) that every call resets, and ``Ticker.history`` writes to
the same dict on errors. Two concurrent downloads silently receive each other's tickers
or price series.

Every Yahoo call goes through :mod:`backend.api.yahoo_client`, which:

* serialises calls behind one re-entrant lock;
* copies the result before releasing the lock, detaching it from yfinance's shared state;
* sets a 15-second timeout per HTTP call, so that a hanging call cannot hold the lock
  indefinitely.

.. code-block:: python

   # wrong
   import yfinance as yf
   df = yf.download(tickers, start=..., end=...)

   # right
   from backend.api import yahoo_client
   df = yahoo_client.download(tickers=tickers, start=..., end=...)

Serialisation costs little because results are cached upstream.
``backend/tests/test_concurrency.py`` reproduces the race.

Rule 2 — use ``TTLStore``, never a bare ``TTLCache``
----------------------------------------------------

``cachetools.TTLCache`` is not thread-safe, and the idiom
``if key in cache: return cache[key]`` is a check-then-act race: the entry can expire
between the two calls and raise :class:`KeyError`. :class:`backend.api.cache.TTLStore`
exposes atomic :meth:`~backend.api.cache.TTLStore.get` /
:meth:`~backend.api.cache.TTLStore.set` under a lock:

.. code-block:: python

   from backend.api.cache import TTLStore

   MY_CACHE = TTLStore(ttl=600, max_mb=16)

   def run_something(tickers, lookback_period):
       key = ("something", tuple(tickers), lookback_period, pd.Timestamp.now().date().isoformat())
       cached = MY_CACHE.get(key)
       if cached is not None:
           return cached
       out = ...  # download + compute
       MY_CACHE.set(key, out)
       return out

Cache keys
   Include *every* parameter that changes the result (floats rounded, lists as tuples) and,
   for endpoints whose window ends today, today's date, so that results roll over at
   midnight.

Rule 3 — bound memory, not entries
----------------------------------

The API container is limited to **1.5 GB** (``restart: unless-stopped``: an
out-of-memory kill restarts it, losing every in-flight request).

Caches in megabytes
   One analytics result weighs from 1 KB (a performance row) to several MB (a drawdown
   series, a correlation matrix of 100 assets). Analytics caches are therefore bounded in
   *estimated* megabytes (``max_mb``): each entry weighs
   :func:`~backend.api.cache.estimated_size` bytes (pickled size x 5, measured on real
   results). The budgets add up to about 256 MB:

   .. list-table::
      :header-rows: 1

      * - Cache
        - Budget
        - Module
      * - ``PERF_CACHE`` / ``DRAWDOWN_CACHE`` / ``ANNVOL_CACHE``
        - 16 / 64 / 8 MB
        - :mod:`~backend.api.analytics.services.performance`
      * - ``RISK_CACHE`` / ``MC_CACHE`` / ``PORTVAR_CACHE``
        - 32 / 32 / 16 MB
        - :mod:`~backend.api.analytics.services.risk`
      * - ``CORR_CACHE`` / ``HEALTH_CACHE`` / ``PCA_CACHE`` / ``REGRESSION_CACHE``
        - 8 / 8 / 16 / 16 MB
        - :mod:`~backend.api.analytics.services.portfolio`
      * - ``EF_CACHE`` / ``SAMPLER_CACHE`` / ``BL_CACHE``
        - 16 / 16 / 8 MB
        - :mod:`~backend.api.analytics.services.optimization`

   A single result larger than its whole budget is served but not cached.

No ``n_sims x horizon x n_assets`` arrays
   A Monte Carlo of 20,000 paths x 2,520 days x 100 assets would need 40 GB per
   intermediate array. :func:`~backend.api.analytics.quant.simulation.simulate_gbm_paths`
   works in chunks of ~4 M floats per array and keeps only the portfolio paths; the random
   stream is consumed in the same order, so results are bit-identical.
   :class:`~backend.api.analytics.schemas.MonteCarloRequest` additionally caps
   ``n_simulations x horizon_days`` at 10 M values (~80 MB of kept paths).

``backend/tests/test_memory.py`` checks these bounds.

Database sessions and concurrent writes
---------------------------------------

Each request gets its own session from :func:`~backend.api.database.get_db`, closed
when the request ends. Sessions are never shared between threads; the SQLAlchemy engine
(connection pool) is. Thread safety inside the process does not make concurrent *writes*
consistent: two requests (or two API workers, or pgAdmin) each hold their own copy of a
row, and only PostgreSQL sees all of them. Consistency therefore relies on the database:

Constraints
   Uniqueness (portfolio name, ``(portfolio_id, symbol)`` of positions) and foreign keys
   are checked atomically by PostgreSQL; :func:`~backend.api.database.commit_or_conflict`
   turns a violation into a 409.

Optimistic locking of portfolios
   ``portfolio.version`` is SQLAlchemy's ``version_id_col``: every ORM update increments
   it and adds ``WHERE version = <version read>``. A client sends back the version it read
   (``PUT /admin/portfolio/{id}`` requires it, ``DELETE`` accepts it as a query parameter);
   if another user changed the portfolio in between, the request gets a 409 instead of
   silently overwriting that change (*lost update*). The same check covers a change
   committed between a request's own read and write (``StaleDataError`` → 409).

   .. code-block:: text

      Alice  GET  → version 1          Bob  GET → version 1
                                       Bob  PUT {…, version: 1} → 200, version 2
      Alice  PUT {…, version: 1} → 409 (reload, then PUT with version 2)

   An update that changes no field emits no ``UPDATE`` and keeps the version. Changes
   made outside the ORM (raw SQL, pgAdmin) do not increment it.

Atomic upserts
   The Excel upload is a single ``INSERT … ON CONFLICT DO UPDATE``. Rows are deduplicated
   and sorted by symbol first, so that two overlapping uploads lock rows in the same order
   (they wait for each other instead of deadlocking).

No connection held during network calls
   ``GET /portfolios/{id}/positions-view`` loads the transactions (with their assets),
   then closes its session before calling Yahoo Finance; otherwise every waiting request
   would hold a pooled connection and a slow Yahoo would exhaust the pool.

A future business rule that reads before writing (e.g. "cannot sell more than the
position") must lock what it reads, with ``with_for_update=True`` on the portfolio row,
or two concurrent requests would both pass the check.
