Benchmark regression
====================

``POST /analytics/yahoo/portfolio-regression`` —
:func:`~backend.api.analytics.services.portfolio.run_portfolio_regression` and
:func:`~backend.api.analytics.quant.regression.ols_simple`.

Single-factor model of the portfolio against a benchmark (default ``URTH``, an MSCI World
ETF):

.. math:: r_{p,t} = \alpha + \beta\, r_{b,t} + \varepsilon_t

Data preparation
----------------

1. Daily closes of the holdings and the benchmark over the lookback window.
2. **Currency conversion**: every series is expressed in ``base_currency`` (default EUR)
   with :func:`~backend.api.analytics.market_data.convert_close_to_base`. Without it, an
   EUR portfolio regressed on a USD benchmark would have the EUR/USD moves in its
   residual, depressing R². Minor units (GBp, ZAc...) are scaled first; a missing FX rate
   leaves the series unconverted and adds a warning.
3. Overlapping dates only; for ``frequency="weekly"``, Friday closes
   (``resample("W-FRI").last()``).
4. Arithmetic returns; portfolio return :math:`r_p = \sum_i w_i r_i` (fixed weights,
   rebalanced each period). At least 20 returns.

Statistics
----------

OLS with classical standard errors (:math:`n` returns, :math:`n-2` degrees of freedom,
:math:`N` = 252 or 52 periods per year):

.. list-table::
   :header-rows: 1
   :widths: 30 70

   * - Field
     - Definition
   * - ``beta``, ``beta_std_err``, ``beta_t_stat``
     - :math:`\hat\beta = S_{xy}/S_{xx}`, :math:`se = \sqrt{s^2/S_{xx}}`, :math:`\hat\beta/se`
   * - ``alpha``, ``alpha_annualized``
     - :math:`\hat\alpha = \bar r_p - \hat\beta \bar r_b` per period, :math:`N\hat\alpha`
   * - ``alpha_t_stat``, ``alpha_p_value``
     - :math:`\hat\alpha / se(\hat\alpha)`; two-sided Student-t p-value with :math:`n-2` d.o.f.
   * - ``r_squared``, ``adj_r_squared``
     - :math:`1 - SSE/S_{yy}`; :math:`1 - (1-R^2)(n-1)/(n-2)`
   * - ``correlation``
     - :math:`\operatorname{sign}(\hat\beta)\sqrt{R^2}`
   * - ``total_volatility``
     - :math:`\sqrt N \operatorname{std}(r_p)`
   * - ``systematic_volatility``
     - :math:`|\hat\beta|\,\sigma_b` (annualised)
   * - ``idiosyncratic_volatility``
     - :math:`\sqrt N\, s`, with :math:`s^2 = SSE/(n-2)`
   * - ``tracking_error``
     - :math:`\sqrt N \operatorname{std}(r_p - r_b)`
   * - ``information_ratio``
     - :math:`N\,\overline{(r_p - r_b)} \,/\, \text{tracking\_error}`
   * - ``portfolio_return_annualized``, ``benchmark_return_annualized``
     - :math:`N \bar r_p`, :math:`N \bar r_b` (arithmetic means)

.. math::

   \hat\beta = \frac{S_{xy}}{S_{xx}}, \quad
   s^2 = \frac{SSE}{n-2}, \quad
   se(\hat\alpha) = \sqrt{s^2\left(\frac1n + \frac{\bar x^2}{S_{xx}}\right)}

Rolling fit
-----------

Over a window of 63 days (daily) or 26 weeks (weekly), the rolling :math:`R^2` is the
squared rolling correlation and the rolling beta is
:math:`\operatorname{cov}(r_p, r_b)/\operatorname{var}(r_b)`. A drifting beta means the
portfolio's market exposure changed over the period.

Per holding
-----------

Each asset is regressed on the benchmark. Because OLS is linear in the response, the
weighted betas add up to the portfolio beta: ``beta_contribution`` :math:`= w_i \beta_i`
and :math:`\sum_i w_i \beta_i = \beta_p`.

Reading the results
-------------------

* :math:`R^2` close to 1 and :math:`\beta \approx 1`: the portfolio behaves like the
  benchmark (a closet tracker if fees are higher).
* An alpha is only meaningful with a small p-value; over three years of daily data
  even a few percent per year is rarely significant.
