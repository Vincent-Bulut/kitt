KITT backend
============

KITT is a self-hosted portfolio management and risk analytics platform for ETF and equity
portfolios. This documentation covers its Python backend, the ``backend`` package: a
FastAPI application backed by PostgreSQL that

* stores portfolios, transactions and an ETF reference universe;
* computes a positions view (weighted-average cost, realised / unrealised P&L);
* runs quantitative analytics on Yahoo Finance prices: performance, drawdowns,
  volatility, VaR / Expected Shortfall, correlation, PCA risk decomposition, benchmark
  regression, efficient frontier, Black-Litterman, a random portfolio sampler and Monte
  Carlo simulation.

.. code-block:: text

   Browser ──▶ nginx :80 ─┬─ /      ──▶ SvelteKit static build
                          └─ /api/  ──▶ FastAPI (backend.api.main:api) ──▶ PostgreSQL
                                             ├──▶ Yahoo Finance (prices, FX), TTL-cached
                                             └──▶ Euronext (PEA ETF list)

Where to start
--------------

* New to the code base: :doc:`guide/overview`, then :doc:`guide/getting-started`.
* Calling the API: :doc:`guide/http-api` lists every endpoint with its parameters and
  models (generated from the application itself).
* Understanding a number: :doc:`methodology/index` gives the formula behind every
  metric, with links to the functions that compute it.
* Changing the code: :doc:`guide/concurrency-and-caching` and
  :doc:`guide/errors-and-observability` describe the rules every endpoint follows.
* Looking up a function: :doc:`reference/index`.

.. toctree::
   :maxdepth: 2
   :caption: Guide

   guide/overview
   guide/getting-started
   guide/configuration
   guide/data-model
   guide/http-api
   guide/concurrency-and-caching
   guide/errors-and-observability
   guide/migrations
   guide/testing
   guide/documentation

.. toctree::
   :maxdepth: 2
   :caption: Methodology

   methodology/index

.. toctree::
   :maxdepth: 2
   :caption: API reference

   reference/index

Indices
-------

* :ref:`genindex`
* :ref:`modindex`
* :ref:`search`
