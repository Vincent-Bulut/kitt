Value-at-Risk and Expected Shortfall
====================================

The Value-at-Risk at confidence :math:`\alpha` is the loss that is exceeded with
probability :math:`1-\alpha` over the horizon; the Expected Shortfall is the average loss
*given* that the VaR is exceeded. Both are returned as **positive fractions** of the
position (``0.021`` = a 2.1 % loss) and :math:`\mathrm{ES}_\alpha \ge \mathrm{VaR}_\alpha`
for the historical and Gaussian estimators.

Estimators
----------

The six estimators of :mod:`backend.api.analytics.quant.risk`, applied to a return series
:math:`r` (NaN and infinite values removed):

.. list-table::
   :header-rows: 1
   :widths: 22 48 30

   * - Field
     - Formula
     - Function
   * - ``var_historical``
     - :math:`-q_{1-\alpha}(r)`, empirical quantile (linear interpolation)
     - :func:`~backend.api.analytics.quant.risk.var_historical`
   * - ``es_historical``
     - :math:`-\operatorname{mean}\{r_t : r_t \le q_{1-\alpha}(r)\}`
     - :func:`~backend.api.analytics.quant.risk.es_historical`
   * - ``var_gaussian``
     - :math:`-(\mu + \sigma z_{1-\alpha})`
     - :func:`~backend.api.analytics.quant.risk.var_gaussian`
   * - ``es_gaussian``
     - :math:`-\mu + \sigma\,\varphi(z_{1-\alpha}) / (1-\alpha)`
     - :func:`~backend.api.analytics.quant.risk.es_gaussian`
   * - ``var_cornish_fisher``
     - :math:`-(\mu + \sigma z_{CF})` (below)
     - :func:`~backend.api.analytics.quant.risk.var_cornish_fisher`
   * - ``es_cf_empirical_tail``
     - :math:`-\operatorname{mean}\{r_t : r_t \le -\mathrm{VaR}_{CF}\}`
     - :func:`~backend.api.analytics.quant.risk.es_cf_empirical_tail`

:math:`\mu` and :math:`\sigma` are the sample mean and standard deviation
(``ddof=1``) and :math:`z_{1-\alpha} = \Phi^{-1}(1-\alpha) < 0`.

Cornish-Fisher expansion
   Adjusts the normal quantile for the sample skewness :math:`S` and *excess* kurtosis
   :math:`K`:

   .. math::

      z_{CF} = z + \frac{(z^2-1)\,S}{6} + \frac{(z^3-3z)\,K}{24} - \frac{(2z^3-5z)\,S^2}{36},
      \qquad z = z_{1-\alpha}

   With :math:`S = K = 0` it reduces to the Gaussian VaR; a fat left tail (:math:`S<0`,
   :math:`K>0`) widens it. The expansion is not reliable for extreme skewness / kurtosis
   (the quantile can even become non-monotonic). There is no closed-form Cornish-Fisher
   ES: ``es_cf_empirical_tail`` averages the realised returns beyond the Cornish-Fisher
   VaR, and is 0 if no realised return reaches it.

Degenerate inputs return 0 rather than raising: an empty series, fewer than 2 points
(Gaussian) or 5 points (Cornish-Fisher), or a zero volatility.

Per-ticker VaR / ES
-------------------

``/analytics/yahoo/var-es`` — :func:`~backend.api.analytics.services.risk.run_var_es`.

For each ticker, daily returns (arithmetic by default, log on request) between the
anchored ``start_date`` and ``end_date``; at least 10 prices and 10 returns. Horizon: one
day. Confidence levels must lie strictly between 0.5 and 1.

Portfolio VaR / ES
------------------

``/analytics/yahoo/portfolio-var-es`` —
:func:`~backend.api.analytics.services.risk.run_portfolio_var_es`.

Horizon returns
   Daily **arithmetic** returns are computed on the overlapping history of the holdings,
   then compounded over rolling, overlapping windows of :math:`h` = ``horizon_days``
   (:func:`~backend.api.analytics.quant.risk.overlapping_horizon_returns`):

   .. math:: R^{(h)}_{t,i} = \prod_{s=t-h+1}^{t} (1 + r_{s,i}) - 1, \qquad
             R^{(h)}_{t,p} = \sum_i w_i R^{(h)}_{t,i}

   Weights are fixed over each window, so the portfolio return is exactly additive in the
   assets — the property the decompositions below rely on. This is **not** the
   :math:`\sqrt{h}` scaling of a one-day VaR: autocorrelation and compounding are captured
   by the data.

   The estimators of the previous section are applied to :math:`R^{(h)}_{p}`. With
   ``portfolio_value``, every figure is also given in currency (``*_value`` fields).

Component (Euler) VaR — Gaussian
   With :math:`\Sigma_h` and :math:`\mu_h` the covariance and mean of the horizon returns
   and :math:`\sigma_p = \sqrt{w^\top\Sigma_h w}`:

   .. math::

      \frac{\partial\, \mathrm{VaR}}{\partial w_i} = -\mu_{h,i} - z_{1-\alpha}\,\frac{(\Sigma_h w)_i}{\sigma_p},
      \qquad
      \mathrm{CVaR}_i = w_i\,\frac{\partial\, \mathrm{VaR}}{\partial w_i},
      \qquad
      \sum_i \mathrm{CVaR}_i = \mathrm{VaR}_{gaussian}

   (``marginal_var``, ``component_var``, ``component_var_pct``). ``beta_to_portfolio`` is
   :math:`(\Sigma_h w)_i / \sigma_p^2`. A negative component marks a holding that hedges
   the portfolio.

Component ES — historical
   On the tail days :math:`\mathcal T = \{t : R^{(h)}_{t,p} \le q_{1-\alpha}\}` used by the
   historical ES:

   .. math::

      \mathrm{CES}_i = -w_i \operatorname{mean}_{t \in \mathcal T} R^{(h)}_{t,i},
      \qquad \sum_i \mathrm{CES}_i = \mathrm{ES}_{historical}

   It tells which holdings actually lost money on the portfolio's worst days.

Diversification
   ``standalone_var`` is each asset's own historical VaR over the horizon.

   .. math::

      \text{undiversified} = \sum_i w_i\, \mathrm{VaR}_i, \qquad
      \text{benefit} = \text{undiversified} - \mathrm{VaR}_{historical,p}

   The benefit is what the portfolio saves because its holdings do not all lose on the
   same days (historical VaR is not sub-additive in general, so it can occasionally be
   negative).

Normality check
   ``gaussian_breaches`` counts the observations with :math:`R^{(h)}_{t,p} \le
   -\mathrm{VaR}_{gaussian}`. If the returns were normal the breach rate would be close
   to ``expected_breach_rate`` :math:`= 1-\alpha`; a markedly higher rate means fat
   tails, and the historical or Cornish-Fisher figures should be preferred.

Statistics
   Volatility, mean, skewness, excess kurtosis, worst and best horizon return (with the
   date of the worst). ``portfolio_volatility_annualized``, ``weighted_avg_volatility``
   (:math:`\sum_i w_i\sigma_i`) and ``diversification_ratio`` are computed from the
   *daily* returns.

Warnings
   * :math:`h > 1`: overlapping windows share :math:`h-1` days, so :math:`n` observations
     carry only about :math:`n/h` independent ones — the tail estimate is noisier than
     ``observations`` suggests.
   * Fewer than 10 expected observations beyond a confidence level (:math:`n(1-\alpha) <
     10`): the historical VaR / ES at that level rests on very few points.

At least 30 overlapping prices and 20 horizon returns are required.
