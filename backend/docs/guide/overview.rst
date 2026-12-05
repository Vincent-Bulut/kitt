Architecture
============

Package layout
--------------

.. code-block:: text

   backend/
     api/
       main.py            FastAPI app: CORS, observability, routers, /health
       observability.py   logfmt logs, X-Request-ID, generic 500 handler
       database.py        engine, session dependency, commit_or_conflict()
       model.py           SQLAlchemy models (Portfolio, Assets, Positions, Transaction)
       schema.py          Pydantic schemas of the CRUD endpoints
       admin.py           /admin: portfolio CRUD
       transactions.py    /portfolios/{id}/..., /transactions/...: CRUD + positions view
       referential.py     /referential: assets, Excel upsert, PEA scraping
       pea.py             Euronext scraper (PEA-eligible ETFs)
       yahoo_client.py    the only door to yfinance (thread-safe)
       cache.py           TTLStore: thread-safe, memory-bounded TTL cache
       utils.py           date normalisation
       analytics/         /analytics: quantitative analytics (layered, see below)
     migrations/          Alembic environment and revisions
     migrate.py           stamps pre-Alembic databases, then upgrades to head
     tests/               pytest suite (no network, no PostgreSQL)
     docs/                this documentation

Components
----------

``backend.api.main``
   Creates the :data:`~backend.api.main.api` instance, configures logging, installs CORS
   and :mod:`~backend.api.observability`, mounts the four routers and exposes
   ``GET /health``.

CRUD routers
   :mod:`~backend.api.admin`, :mod:`~backend.api.transactions` and
   :mod:`~backend.api.referential` talk to PostgreSQL through a request-scoped session
   (:func:`~backend.api.database.get_db`). The positions view of
   :mod:`~backend.api.transactions` is computed on the fly from the transactions and
   the last Yahoo Finance closes.

Analytics package
   :mod:`backend.api.analytics` is stateless with respect to the database (except the
   sampler, which reads instrument names to exclude leveraged ETFs): every request
   downloads the prices it needs, computes, and caches the result for ten minutes.

The analytics layers
--------------------

Dependencies only point downwards:

.. code-block:: text

   routes/      thin FastAPI routers: parse and validate the request, call a service,
       │        turn its ValueError into a 400
       ▼
   services/    use cases run_*: download prices, call quant, cache the result
       │
       ├──────▶ market_data.py   Yahoo Finance prices, quote currencies, FX conversion
       │              │          (the only network I/O, through yahoo_client)
       ▼              ▼
   quant/       pure functions: returns, drawdown, VaR/ES, optimisation, PCA,
                regression, simulation — no FastAPI, no network, no cache

``schemas.py`` holds the Pydantic request / response models of every layer and
``instruments.py`` classifies instruments by name (leveraged / inverse detection).

This split keeps the mathematics testable: :mod:`~backend.api.analytics.quant` takes
arrays and returns numbers, so the unit tests exercise it without mocking anything.

Life of an analytics request
----------------------------

Take ``POST /analytics/yahoo/portfolio-var-es``:

1. nginx forwards ``/api/analytics/...`` to uvicorn, stripping ``/api``.
2. The :mod:`~backend.api.observability` middleware assigns a request id.
3. FastAPI validates the body against
   :class:`~backend.api.analytics.schemas.PortfolioVaREsRequest` (422 on failure) and
   calls :func:`~backend.api.analytics.routes.risk.yahoo_portfolio_var_es_post` in a
   worker thread (endpoints are synchronous ``def``).
4. The route calls
   :func:`~backend.api.analytics.services.risk.run_portfolio_var_es`, which builds a cache
   key from every parameter and today's date and returns the cached result if any.
5. Otherwise it downloads the closes with
   :func:`~backend.api.analytics.market_data.download_close_daily_multi` (serialised
   behind the yfinance lock), computes returns, calls the estimators of
   :mod:`~backend.api.analytics.quant.risk`, stores the result and returns it.
6. FastAPI serialises the dict through
   :class:`~backend.api.analytics.schemas.PortfolioVaREsResponse`; the middleware logs
   the request and adds ``X-Request-ID`` to the response.

Response conventions
--------------------

* **Partial results.** Multi-ticker endpoints never fail because one ticker is unknown:
  they return what they could compute in ``data`` (or drop the ticker and renormalise the
  weights) and explain the rest in ``errors`` (ticker → message). ``warnings`` carries
  statistical caveats (short history, overlapping windows, missing FX rate...).
* **Dates used vs requested.** Windows are anchored on the nearest close *on or before*
  each requested date; responses report both the requested and the ``*_used`` dates.
* **Units.** Returns and risk figures are decimals (``0.12`` = 12 %), except the
  performance table and the arithmetic-return endpoint, which return percentages.
  Annualised figures use 252 trading days (52 weeks, 12 months).
