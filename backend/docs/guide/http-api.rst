HTTP API
========

Every endpoint of the application, generated at build time from the FastAPI routes
(``backend.api.main.api``), so this page always matches the code. Click a model to see
its fields and constraints, or a handler to see its implementation.

Paths are given as seen by uvicorn. Behind nginx, prefix them with ``/api`` (for
example ``/api/analytics/yahoo/perf``). The live OpenAPI documentation is served at
``/docs`` (``/api/docs`` behind nginx).

General rules
-------------

* Request bodies and responses are JSON, except the CSV variants (``format=csv``) and
  the Excel upload (``multipart/form-data``).
* Dates are ``YYYY-MM-DD`` strings; an invalid date is a 422.
* Comma-separated query lists (``tickers``, ``confidence_levels``) are parsed by
  :mod:`backend.api.analytics.routes.params`.
* Status codes: 200/201 success; 400 business error with an explanatory ``detail``
  (analytics); 404 unknown id; 409 constraint violation or
  concurrent change (stale portfolio ``version``); 413 file too large; 422
  validation error; 502 upstream failure (Euronext); 500 unexpected error with a
  ``request_id`` (see :doc:`errors-and-observability`).
* Every response carries an ``X-Request-ID`` header.

Health
------

.. kitt-endpoints::
   :tags: HEALTH

Portfolios (admin)
------------------

.. kitt-endpoints::
   :tags: ADMIN

Transactions and positions
--------------------------

.. kitt-endpoints::
   :tags: TRANSACTIONS

Referential
-----------

.. kitt-endpoints::
   :tags: REFERENTIAL

Analytics
---------

All analytics endpoints download prices from Yahoo Finance and cache their results for
ten minutes. See :doc:`/methodology/index` for what each figure means.

.. kitt-endpoints::
   :tags: ANALYTICS
