Getting started
===============

Prerequisites
-------------

* Python 3.12 and `uv <https://docs.astral.sh/uv/>`_ (dependency manager);
* Docker, for PostgreSQL (and for the full stack);
* outbound HTTPS access to Yahoo Finance (prices) and Euronext (PEA list).

.. important::

   Run every backend command from the **project root**, not from ``backend/``: imports
   use the ``backend.api.*`` package path (``PYTHONPATH=/app`` in Docker). Nothing in the
   code reads ``.env`` files; variables are passed with ``--env-file`` locally and by the
   ``environment`` section of Docker Compose.

Local development
-----------------

1. Start PostgreSQL (``localhost:5433``) and pgAdmin (``localhost:8081``):

   .. code-block:: bash

      docker compose -f docker-compose.dev.yml up -d

2. Create ``backend/.env`` with the connection settings (see :doc:`configuration`):

   .. code-block:: bash

      DATABASE_USER=admin
      DATABASE_PASSWORD=...
      DATABASE_HOST=localhost
      DATABASE_PORT=5433
      DATABASE_NAME=kitt

3. Install the dependencies (creates ``backend/.venv``):

   .. code-block:: bash

      uv sync --project backend

4. Apply the migrations and start the API with auto-reload:

   .. code-block:: bash

      uv run --project backend --env-file backend/.env python -m backend.migrate
      uv run --project backend --env-file backend/.env uvicorn backend.api.main:api --reload

   ``make api`` runs steps 1 and 4 in one go.

5. Open the interactive OpenAPI documentation at http://localhost:8000/docs.

The frontend dev server (``cd frontend && npm run dev``, port 5173) proxies ``/api`` to
``localhost:8000``, like nginx does in production.

Full stack with Docker
----------------------

.. code-block:: bash

   cp .env.example .env      # Postgres / pgAdmin credentials
   docker compose up --build

nginx listens on port 80: ``/`` serves the static frontend and ``/api/`` the API (prefix
stripped; uvicorn runs with ``--root-path /api`` so ``/api/docs`` works). The API
container runs :mod:`backend.migrate` before uvicorn, as a non-root user, with a 1.5 GB
memory limit. Only nginx (80) and, on 127.0.0.1, PostgreSQL (5432) and pgAdmin (8080)
are published.

First steps with the API
------------------------

Load the asset referential from Excel (columns: ``symbol`` plus any of
:class:`~backend.api.model.Assets`):

.. code-block:: bash

   curl -F file=@referential.xlsx http://localhost:8000/referential/upload-excel

Create a portfolio and record a purchase:

.. code-block:: bash

   curl -X POST http://localhost:8000/admin/portfolio \
        -H 'Content-Type: application/json' \
        -d '{"name": "PEA", "start_date": "2024-01-02"}'

   curl -X POST http://localhost:8000/portfolios/1/transactions \
        -H 'Content-Type: application/json' \
        -d '{"symbol": "CW8.PA", "date": "2024-01-03", "side": "BUY",
             "quantity": 10, "price": 450.0, "transaction_fee": 1.99}'

   curl http://localhost:8000/portfolios/1/positions-view

Run an analytics query (no database needed):

.. code-block:: bash

   curl 'http://localhost:8000/analytics/yahoo/perf?tickers=CW8.PA,SPY'

   curl -X POST http://localhost:8000/analytics/yahoo/portfolio-var-es \
        -H 'Content-Type: application/json' \
        -d '{"tickers": ["CW8.PA", "SPY"], "weights": [0.6, 0.4],
             "confidence_levels": [0.95, 0.99], "horizon_days": 10,
             "portfolio_value": 100000}'

Common tasks
------------

.. list-table::
   :header-rows: 1
   :widths: 40 60

   * - Task
     - Command (from the project root)
   * - Add a runtime dependency
     - ``uv add --project backend <package>``
   * - Add a dev-only dependency
     - ``uv add --project backend --dev <package>``
   * - Lint
     - ``uv run --project backend ruff check backend``
   * - Tests
     - ``uv run --project backend pytest``
   * - New migration
     - ``uv run --project backend --env-file backend/.env alembic -c backend/alembic.ini revision --autogenerate -m "..."``
   * - Build this documentation
     - ``make docs`` (see :doc:`documentation`)
