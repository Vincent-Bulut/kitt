Correlation and portfolio health
================================

Correlation matrix
------------------

``POST /analytics/yahoo/correlation`` —
:func:`~backend.api.analytics.services.portfolio.run_correlation`.

Pearson correlations of daily returns (log by default) on the overlapping history (at
least 20 prices). With :math:`\rho_{ij}` the off-diagonal entries (:math:`i < j`,
:math:`n(n-1)/2` pairs):

.. list-table::
   :header-rows: 1
   :widths: 35 65

   * - Statistic
     - Definition
   * - ``avg_correlation``
     - :math:`\operatorname{mean}_{i<j} \rho_{ij}`
   * - ``weighted_avg_correlation``
     - :math:`\sum_{i<j} w_i w_j \rho_{ij} \,/\, \sum_{i<j} w_i w_j` (only when weights are given)
   * - ``min_pair`` / ``max_pair``
     - least and most correlated pairs
   * - ``pct_pairs_above_0_7`` / ``pct_pairs_below_0_3``
     - share of pairs with :math:`\rho > 0.7` / :math:`\rho < 0.3`
   * - ``diversification_score``
     - :math:`1 - \text{avg\_correlation}`, clipped to [0, 1]

The average correlation ignores the weights; the diversification ratio of the PCA and
portfolio VaR endpoints accounts for them.

Portfolio health
----------------

``POST /analytics/yahoo/portfolio-health`` —
:func:`~backend.api.analytics.services.portfolio.run_portfolio_health`.

Daily arithmetic portfolio returns :math:`r_{p,t} = \sum_i w_i r_{i,t}` (fixed weights,
rebalanced daily) on the overlapping history:

.. list-table::
   :header-rows: 1
   :widths: 25 75

   * - Field
     - Definition
   * - ``annualized_return``
     - :math:`252 \cdot \bar r_p` (arithmetic mean, not compounded)
   * - ``annualized_volatility``
     - :math:`\sqrt{252}\cdot\operatorname{std}(r_p)`
   * - ``sharpe_ratio``
     - :math:`(\text{annualized\_return} - r_f) / \text{annualized\_volatility}`
   * - ``sortino_ratio``
     - :math:`(\text{annualized\_return} - r_f) / DD_{down}` with
       :math:`DD_{down} = \sqrt{252}\sqrt{\operatorname{mean}_{r_{p,t} < r_f/252}\,(r_{p,t} - r_f/252)^2}`
   * - ``max_drawdown``
     - maximum drawdown of the NAV :math:`\prod_t (1 + r_{p,t})` (negative)
   * - ``calmar_ratio``
     - :math:`\text{annualized\_return} / |\text{max\_drawdown}|`
   * - ``cumulative_return``
     - final NAV − 1
   * - ``best_day`` / ``worst_day``
     - extreme daily returns
   * - ``pct_positive_days``
     - share of days with :math:`r_{p,t} > 0`

Ratios are 0 when their denominator is 0.

.. note::

   The downside deviation averages the squared shortfalls over the *downside days
   only*. The textbook definition averages over all days (counting zero for the others),
   which gives a smaller deviation and a higher Sortino ratio; compare with other tools
   accordingly.
