Testing
=======

.. code-block:: bash

   uv run --project backend pytest          # whole suite
   uv run --project backend pytest -k sampler -q
   uv run --project backend ruff check backend

The suite needs neither network access nor PostgreSQL.

Kinds of tests
--------------

Pure-function tests
   Target :mod:`backend.api.analytics.quant`, the weighted-average-cost accounting of
   :mod:`backend.api.transactions` and the PEA parsing of :mod:`backend.api.pea` with
   synthetic inputs: known return series, hand-computed VaR, covariance matrices with a
   known optimum, HTML fixtures.

HTTP tests
   Mount the routers on a FastAPI app with :func:`~backend.api.database.get_db` overridden
   to an in-memory SQLite session, and call them with FastAPI's ``TestClient``. Where an
   endpoint needs prices, the download function is monkeypatched with synthetic data.

Regression tests for past incidents
   ``test_concurrency.py`` reproduces the yfinance race fixed by
   :mod:`backend.api.yahoo_client`; ``test_memory.py`` checks the cache budgets and the
   chunked Monte Carlo; ``test_observability.py`` checks that internal errors never leak.

.. list-table::
   :header-rows: 1
   :widths: 30 70

   * - File
     - Covers
   * - ``test_api.py``
     - portfolio and transaction CRUD over HTTP (404, 409, validation)
   * - ``test_concurrency.py``
     - thread safety of the yfinance client and of ``TTLStore``
   * - ``test_instruments.py``
     - leveraged / inverse ETF detection
   * - ``test_memory.py``
     - memory-bounded caches, chunked simulation, Monte Carlo cap
   * - ``test_observability.py``
     - request ids, request logs, generic 500, Excel upload errors (413 / 400), yfinance log level
   * - ``test_optimization.py``
     - portfolio statistics, minimum-variance and maximum-Sharpe optimisers
   * - ``test_pea.py``
     - Euronext parsing and ISIN merge
   * - ``test_performance.py``
     - returns, volatility, drawdowns
   * - ``test_positions.py``
     - weighted-average-cost accounting
   * - ``test_risk.py``
     - historical, Gaussian and Cornish-Fisher VaR / ES estimators
   * - ``test_sampler.py``
     - sampler score, diversification ratio, history coverage, leveraged ETF exclusion
   * - ``test_validation.py``
     - request validation (dates, lists, bounds)

Migrations are not tested here (SQLite is not PostgreSQL): the ``migrations`` CI job
covers them (see :doc:`migrations`).

Continuous integration
----------------------

``.github/workflows/ci.yml`` runs on every push to ``main`` and every pull request:

* **backend** — ``uv sync --locked``, ruff, pytest;
* **migrations** — Alembic upgrade / check / round trip on PostgreSQL 17;
* **docs** — Sphinx build with warnings treated as errors (see :doc:`documentation`);
* **frontend** — ``npm ci`` and ``npm run build``.
