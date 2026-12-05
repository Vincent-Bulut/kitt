Common conventions
==================

Prices
------

All prices are daily Yahoo Finance closes (weekly or monthly bars for the volatility
endpoint), downloaded by :mod:`backend.api.analytics.market_data`.

``auto_adjust=true`` (the default everywhere) uses closes adjusted for splits and
distributions, i.e. a total-return series: returns include dividends. With ``false``, raw
closes are used and a dividend shows up as a price drop. Responses that care report the
choice as ``price_type`` (``"Adjusted Close"`` or ``"Close"``).

Prices are not converted between currencies, except by the benchmark regression
(:doc:`regression`), which converts everything to a base currency.

Windows
-------

Explicit dates (performance endpoints, per-ticker VaR)
   ``start_date`` and ``end_date`` are anchored on the **nearest close on or before**
   each date (:func:`~backend.api.analytics.quant.returns.nearest_prev_price`). A Saturday
   start uses Friday's close, so the window always has an anchor price. The response
   reports both the requested and the ``*_used`` dates. Downloads therefore start 5 to 60
   days before ``start_date``.

Lookback periods (portfolio endpoints)
   The window ends **today** and starts ``N`` calendar days earlier:

   .. list-table::
      :header-rows: 1

      * - ``lookback_period``
        - ``1M``
        - ``3M``
        - ``6M``
        - ``1Y``
        - ``2Y``
        - ``3Y``
        - ``5Y``
        - ``10Y``
      * - days
        - 30
        - 90
        - 180
        - 365
        - 730
        - 1095
        - 1825
        - 3650

   Any other value falls back to 3 years
   (:data:`~backend.api.analytics.market_data.PERIOD_DAYS`). Because the window moves with
   the date, cache keys include today's date.

Overlapping history
-------------------

Multi-asset statistics (covariance, portfolio returns) are computed on the dates where
**every** asset has a price (``dropna(how="any")``). One recently listed ETF therefore
shortens the window for the whole portfolio, and different exchange holidays remove the
days on which any market was closed. Each endpoint requires a minimum number of
overlapping prices (20 or 30) and returns a 400 below it. ``observations`` and
``start_date_used`` / ``end_date_used`` tell what was actually used.

The portfolio sampler applies stricter rules (:ref:`sampler-data-quality`).

Returns
-------

.. list-table::
   :header-rows: 1
   :widths: 30 25 45

   * - Endpoint
     - Returns
     - Why
   * - Annualised volatility, correlation, PCA
     - log by default (``return_mode``)
     - time-additive; close to arithmetic for daily data
   * - Per-ticker VaR / ES
     - arithmetic by default
     - a VaR is the loss of a linear position
   * - Portfolio VaR / ES, portfolio health, regression
     - arithmetic (fixed)
     - the portfolio return is exactly :math:`\sum_i w_i r_{i}` only for arithmetic returns
   * - Efficient frontier, Black-Litterman, sampler, Monte Carlo
     - log (fixed)
     - GBM parameters (Monte Carlo); historical convention for :math:`\mu` and :math:`\Sigma`

Annualisation
-------------

Means are multiplied by :math:`N` and volatilities by :math:`\sqrt{N}`, with :math:`N`
= 252 for daily data, 52 for weekly and 12 for monthly. This assumes independent returns;
it is a convention, not a forecast.

Weights
-------

Weights must be non-negative and are renormalised to sum to 1. Where they are optional,
the default is equal weights. A ticker without data is dropped (reported in ``errors``)
and the remaining weights are renormalised. Portfolio returns use **fixed weights**:
the portfolio is implicitly rebalanced every period (every day, or every horizon window for
the portfolio VaR). The Monte Carlo simulation is the exception (buy-and-hold).

Units
-----

Returns, volatilities, drawdowns and risk figures are decimals (``0.12`` = 12 %), except
the performance table and the arithmetic-return endpoint, which return percentages.
VaR and ES are positive numbers representing losses.
