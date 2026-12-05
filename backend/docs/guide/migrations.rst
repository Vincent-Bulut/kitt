Database migrations
===================

Schema changes go through `Alembic <https://alembic.sqlalchemy.org/>`_, never
``Base.metadata.create_all()``. The configuration lives in ``backend/alembic.ini``, the
environment in ``backend/migrations/env.py`` (it reuses the engine of
:mod:`backend.api.database`, hence the ``DATABASE_*`` variables) and the revisions in
``backend/migrations/versions/``.

Applying migrations
-------------------

.. code-block:: bash

   uv run --project backend --env-file backend/.env python -m backend.migrate

:func:`backend.migrate.main` upgrades the database to ``head``. A database created before
Alembic was introduced (it has a ``portfolio`` table but no ``alembic_version`` table) is
first stamped at the baseline revision :data:`backend.migrate.BASELINE`, then upgraded
like any other.

The API container runs this command before starting uvicorn (see
``backend/Dockerfile``), so deploying a new image migrates the production database.

Changing the schema
-------------------

1. Edit the models in :mod:`backend.api.model`.
2. Generate a revision against an up-to-date database:

   .. code-block:: bash

      uv run --project backend --env-file backend/.env \
          alembic -c backend/alembic.ini revision --autogenerate -m "add asset ter date"

3. **Review the generated file**: autogenerate misses renames (it emits drop + add),
   server defaults and some enum changes. Make sure ``downgrade()`` reverts
   ``upgrade()``.
4. Apply it (``python -m backend.migrate``) and check that models and database agree:

   .. code-block:: bash

      uv run --project backend --env-file backend/.env alembic -c backend/alembic.ini check

Continuous integration
----------------------

The ``migrations`` job of ``.github/workflows/ci.yml`` runs against a PostgreSQL 17
service: upgrade to head, ``alembic check`` (models and migrations in sync), then a full
``downgrade base`` / ``upgrade head`` round trip.
