Writing this documentation
==========================

The documentation is built with `Sphinx <https://www.sphinx-doc.org/>`_ and the
`Furo <https://pradyunsg.me/furo/>`_ theme. Its sources live in ``backend/docs/``:

.. code-block:: text

   backend/docs/
     conf.py              Sphinx configuration
     index.rst            home page
     guide/               architecture, setup, rules (hand-written)
     methodology/         formulas behind each metric (hand-written)
     reference/           API reference (autodoc directives, content from the docstrings)
     _ext/kitt_endpoints.py   the kitt-endpoints directive (HTTP API page)
     _static/custom.css

Building
--------

The Sphinx tool chain is in the ``docs`` dependency group of ``backend/pyproject.toml``,
outside the default ``dev`` group and the Docker image.

.. code-block:: bash

   make docs          # HTML in backend/docs/_build/html (open index.html)
   make docs-live     # same, then serve it on http://localhost:8001

or directly:

.. code-block:: bash

   uv run --project backend --group docs \
       sphinx-build -W --keep-going backend/docs backend/docs/_build/html

``-W`` turns warnings (broken reference, malformed docstring, unknown directive) into
errors, as in CI. The build imports the package but needs no database (the engine
connects lazily) and no Yahoo access; it does fetch the intersphinx inventories of
Python, NumPy, pandas, SciPy, SQLAlchemy and Pydantic.

Extensions in use
-----------------

* ``sphinx.ext.autodoc`` + ``sphinx.ext.napoleon`` — API reference from Google-style
  docstrings;
* ``sphinxcontrib.autodoc_pydantic`` — Pydantic models with their fields, defaults,
  constraints and validators;
* ``sphinx.ext.viewcode`` — "[source]" links to the highlighted code;
* ``sphinx.ext.mathjax`` — LaTeX formulas;
* ``sphinx.ext.intersphinx`` — links to the Python, NumPy, pandas... documentation;
* ``myst_parser`` — Markdown pages, if needed;
* ``sphinx_copybutton`` — copy button on code blocks;
* ``kitt_endpoints`` (local) — ``.. kitt-endpoints:: :tags: ADMIN`` renders the routes of
  the FastAPI app for the given tags.

Docstring conventions
---------------------

Use Google style. Document what a caller cannot guess from the signature: units
(decimal or percent, annualised or not), conventions (which date is used, what happens
with missing data), error cases.

.. code-block:: python

   def var_gaussian(returns: pd.Series, alpha: float) -> float:
       r"""Parametric (Gaussian) VaR from the sample mean and standard deviation.

       .. math:: \mathrm{VaR}_\alpha = -(\mu + \sigma\, z_{1-\alpha})

       Args:
           returns: Return series.
           alpha: Confidence level, e.g. 0.95.

       Returns:
           The VaR as a positive loss; 0.0 with fewer than 2 points.
       """

* Use a raw docstring (``r"""``) as soon as it contains LaTeX backslashes.
* Document module constants and model fields with a ``#:`` comment, before the line or at
  its end:

  .. code-block:: python

     #: Maximum size of an uploaded Excel file.
     MAX_UPLOAD_BYTES = 10_000_000

     class PCAStats(BaseModel):
         condition_number: float  #: lambda_max / lambda_min (redundancy flag)

* Docstrings of route handlers also become the endpoint descriptions of the OpenAPI
  page (``/docs``): keep them short and user-facing there, and put the details in the
  service.
* Prefer ``ruff``-clean ASCII for symbols in docstrings (``x`` rather than ``×``); use
  ``:math:`` for real formulas.

Adding a module
---------------

Add an ``automodule`` directive for it in the matching page of ``backend/docs/reference/``.
A new endpoint appears automatically on :doc:`http-api`; describe its methodology in
``backend/docs/methodology/`` if it computes something.
