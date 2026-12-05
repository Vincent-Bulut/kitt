Configuration
=============

The backend is configured only through environment variables. No code loads ``.env``
files: locally they are passed with ``uv run --env-file backend/.env``, in Docker by the
``environment`` section of ``docker-compose.yml``.

Backend variables
-----------------

.. list-table::
   :header-rows: 1
   :widths: 25 20 55

   * - Variable
     - Default
     - Purpose
   * - ``DATABASE_USER``
     - ``admin``
     - PostgreSQL user.
   * - ``DATABASE_PASSWORD``
     - *(none)*
     - PostgreSQL password.
   * - ``DATABASE_HOST``
     - ``localhost``
     - PostgreSQL host (``postgres`` in Docker Compose).
   * - ``DATABASE_PORT``
     - ``5433``
     - PostgreSQL port (the dev database of ``docker-compose.dev.yml``; 5432 in Docker).
   * - ``DATABASE_NAME``
     - ``kitt``
     - Database name.
   * - ``CORS_ORIGINS``
     - ``http://localhost:5173,http://localhost``
     - Comma-separated origins allowed by CORS. Only needed when the frontend is not
       served from the same origin as the API (behind nginx it is).
   * - ``LOG_LEVEL``
     - ``INFO``
     - Root logging level (``DEBUG``, ``INFO``, ``WARNING``...).
   * - ``ENV_KITT``
     - *(none)*
     - Set to ``prod`` in Docker. Informational only.

They are read at import time by :mod:`backend.api.database`, :mod:`backend.api.main` and
:func:`backend.api.observability.configure_logging`.

Docker Compose variables
------------------------

The root ``.env`` (template: ``.env.example``, git-ignored) feeds Docker Compose:

.. list-table::
   :header-rows: 1
   :widths: 40 60

   * - Variable
     - Purpose
   * - ``POSTGRES_USER`` / ``POSTGRES_PASSWORD`` / ``POSTGRES_DB``
     - PostgreSQL credentials, also injected into the API container as ``DATABASE_*``.
   * - ``PGADMIN_DEFAULT_EMAIL`` / ``PGADMIN_DEFAULT_PASSWORD``
     - pgAdmin login.
   * - ``CORS_ORIGINS``
     - Forwarded to the API.

Built-in limits
---------------

Some limits are constants rather than settings:

.. list-table::
   :header-rows: 1
   :widths: 45 55

   * - Limit
     - Where
   * - Analytics cache TTL: 10 minutes; total budget ~256 MB
     - ``TTLStore(ttl=600, max_mb=...)`` in each service module
   * - Quote currency cache: 1 day, 5,000 tickers
     - :data:`backend.api.analytics.market_data.CURRENCY_CACHE`
   * - Yahoo HTTP timeout: 15 s per call
     - :data:`backend.api.yahoo_client.TIMEOUT_SECONDS`
   * - Excel upload: 10 MB (nginx: 12 MB per request)
     - :data:`backend.api.referential.MAX_UPLOAD_BYTES`
   * - Monte Carlo: ``n_simulations x horizon_days`` ≤ 10 M
     - :data:`backend.api.analytics.schemas.MONTE_CARLO_MAX_POINTS`
   * - Tickers per request (500 / 200 / 100 / 50 / 300 depending on the endpoint)
     - ``max_length`` of the request schemas, ``max_tickers`` of the GET routes
