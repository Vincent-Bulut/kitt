Errors and observability
========================

Error handling rules
--------------------

**Never put exception text in** ``HTTPException.detail``. It reaches the client and can
reveal internals (SQL, file paths, library messages). Raise a deliberate, generic
message, log the details server-side, or let the exception propagate to the generic
handler.

.. code-block:: python

   # wrong
   except Exception as e:
       raise HTTPException(status_code=500, detail=str(e))

   # right: let it propagate (500 + request id, traceback in the logs)

The exception to the rule: the :class:`ValueError` exceptions raised **on purpose** by
the analytics services ("Not enough overlapping price observations (need >= 30)",
"weights length must match tickers length"...). They describe a problem with the
request, so the routes return them as 400s:

.. code-block:: python

   try:
       return run_pca_risk(...)
   except ValueError as e:
       raise HTTPException(status_code=400, detail=str(e)) from e

Database writes
   Commit with :func:`~backend.api.database.commit_or_conflict`: a constraint violation
   (duplicate portfolio name, unknown symbol...) or a concurrent change (a row updated or
   deleted by another request since it was read) is rolled back and returned as a 409
   with a generic message; other database errors propagate.

Validation
   Pydantic validates bodies and query parameters (422). Analytics dates use
   :data:`~backend.api.analytics.schemas.IsoDate`. In GET routes, declare them as
   ``Annotated[IsoDate, Query(...)]``: with the ``= Query(...)`` default syntax FastAPI
   skips the ``AfterValidator`` and an invalid date would cause a 500. Comma-separated
   lists are parsed with :mod:`~backend.api.analytics.routes.params`.

Per-ticker errors
   Multi-ticker services catch failures ticker by ticker and report them in the
   ``errors`` field of the response, so that one bad ticker does not fail the request.

Logging
-------

:func:`~backend.api.observability.configure_logging` sends single-line ``key=value``
records (logfmt) to stderr:

.. code-block:: text

   ts=2026-01-05 10:12:00,123 level=INFO logger=backend.api request_id=3f2a9c1d0b7e msg=method=POST path="/analytics/yahoo/pca-risk" status=200 duration_ms=842

* one INFO line per request (method, path, status, duration), written by the middleware
  of :func:`~backend.api.observability.install`;
* the level comes from ``LOG_LEVEL``;
* yfinance logs every unknown or delisted ticker at ERROR; these records are
  downgraded to WARNING (:class:`~backend.api.observability._DowngradeLibraryErrors`) since
  the application already reports them in ``errors``. ERROR stays reserved for
  application failures.

Request ids
-----------

Every request gets an id: the client's ``X-Request-ID`` header if present (nginx forwards
it), otherwise 12 random hex digits. The id is

* stored in the context variable :data:`~backend.api.observability.request_id_var` and
  added to every log record emitted while serving the request;
* returned in the ``X-Request-ID`` response header;
* included in the body of 500 responses.

Unhandled exceptions
--------------------

An exception that no route turned into an HTTP response is caught by the handler
installed by :func:`~backend.api.observability.install`: the traceback is logged at ERROR
with the request id, and the client receives only

.. code-block:: json

   {"detail": "Internal server error", "request_id": "3f2a9c1d0b7e"}

To investigate a user report, search the logs for that ``request_id``.
