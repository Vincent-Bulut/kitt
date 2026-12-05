Data model
==========

The PostgreSQL schema is defined by the SQLAlchemy models of :mod:`backend.api.model` and
evolves through Alembic revisions (:doc:`migrations`).

.. code-block:: text

   ┌──────────────┐        ┌──────────────────┐        ┌──────────────┐
   │  portfolio   │ 1    * │   transactions   │ *    1 │    assets    │
   │──────────────│────────│──────────────────│────────│──────────────│
   │ id (PK)      │        │ id (PK)          │        │ symbol (PK)  │
   │ name (uniq)  │        │ portfolio_id (FK)│        │ isin         │
   │ start_date   │        │ symbol (FK)      │        │ name         │
   │ end_date     │        │ date, side       │        │ currency     │
   │ description  │        │ quantity, price  │        │ fees (TER)   │
   │ manager_name │        │ transaction_fee  │        │ asset_class  │
   │ version      │        │ amount, currency │        │ geo_focus    │
   └──────────────┘        └──────────────────┘        │ category 1-4 │
          │ 1                                          └──────────────┘
          │ *
   ┌──────────────────┐                                       │ 1
   │    positions     │ * ────────────────────────────────────┘
   │ (unused by API)  │
   └──────────────────┘

Tables
------

``portfolio`` (:class:`~backend.api.model.Portfolio`)
   A named portfolio with a start date and an optional end date (``end_date >= start_date``).
   Deleting it deletes its transactions and positions: PostgreSQL does it with
   ``ON DELETE CASCADE``, the ORM does not load them (``passive_deletes=True``). ``version`` is an
   optimistic-locking counter incremented on every update: ``PUT`` must send back the
   version it read, or gets a 409 (see :doc:`concurrency-and-caching`).

``assets`` (:class:`~backend.api.model.Assets`)
   The instrument referential, keyed by Yahoo Finance ticker. ``fees`` is the total
   expense ratio as a decimal (0.0038 = 0.38 % per year). The four ``asset_category_lv*``
   columns form a taxonomy from broadest to finest. Loaded by Excel upsert
   (``POST /referential/upload-excel``).

``transactions`` (:class:`~backend.api.model.Transaction`)
   BUY / SELL records. ``quantity`` is always positive and ``price`` non-negative; ``side``
   gives the direction. ``transaction_fee`` defaults to 0, ``amount`` to
   ``quantity * price`` and ``currency`` to the asset's currency. Indexed on
   ``(portfolio_id, symbol, date)``, which also serves lookups by portfolio alone.

``positions`` (:class:`~backend.api.model.Positions`)
   A static (portfolio, symbol) link, unique per pair. Kept in the schema but **unused
   by the API**: positions are computed from transactions.

Integrity in the database
-------------------------

Invariants are enforced by PostgreSQL, not only by the Pydantic schemas, so that writes
that bypass the API (SQL, pgAdmin, scripts) cannot break them:

* unique ``portfolio.name`` and ``(portfolio_id, symbol)`` of positions;
* foreign keys to ``portfolio`` (``ON DELETE CASCADE``) and ``assets``;
* ``CHECK`` constraints ``ck_portfolio_end_after_start``,
  ``ck_transactions_quantity_positive`` and ``ck_transactions_price_non_negative``.

The ``CHECK`` constraints were added ``NOT VALID`` (revision ``0005``): enforced for every
new or updated row, not checked on rows written before. Once a query confirms that no
old row violates one, ``ALTER TABLE ... VALIDATE CONSTRAINT <name>`` extends it to them.

Relationships are loaded lazily, on access. A query that reads the asset of many
transactions loads it explicitly with ``joinedload`` (as the positions view does) to avoid
one query per row.

Type conventions
----------------

* Money and quantity columns are ``Numeric(p, s, asdecimal=False)``: PostgreSQL stores
  exact decimals, Python receives floats (quantity and price: 20 digits / 8 decimals; fees
  and amounts: 20 / 6; TER: 8 / 6).
* ``transaction_side`` is a PostgreSQL enum mapped to
  :class:`~backend.api.model.TransactionSide`.
* Dates are ``DATE`` (no time zone).

The positions view
------------------

``GET /portfolios/{id}/positions-view`` (:func:`~backend.api.transactions.get_positions_view`)
rebuilds the holdings on every call:

1. load the transactions of the portfolio and group them by symbol;
2. replay each group with weighted-average-cost accounting
   (:func:`~backend.api.transactions._compute_position`, see
   :doc:`/methodology/positions`);
3. fetch the last close of every symbol in one Yahoo call
   (:func:`~backend.api.transactions._fetch_last_prices`);
4. derive market value, unrealised P&L, weight, TER cost and P&L contribution, and
   portfolio totals.

Amounts are not converted between currencies: totals add the rows as they are, which is
exact only for a single-currency portfolio.

Pydantic schemas
----------------

The CRUD endpoints exchange the models of :mod:`backend.api.schema`;
``*Read`` models are built from ORM objects (``from_attributes=True``). The analytics
endpoints use :mod:`backend.api.analytics.schemas`.
