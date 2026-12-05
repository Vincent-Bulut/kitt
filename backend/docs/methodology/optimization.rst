Portfolio construction
======================

Three endpoints of :mod:`backend.api.analytics.services.optimization`, built on the
optimisers of :mod:`backend.api.analytics.quant.optimization`. All portfolios are
**long-only and fully invested** (:math:`w_i \ge 0`, :math:`\sum_i w_i = 1`); the
optimiser is SciPy's SLSQP started from equal weights.

Inputs: :math:`\mu` and :math:`\Sigma` are the mean and covariance of **daily log
returns** over the lookback window (overlapping history, at least 30 prices), annualised
(:math:`\times 252`).

.. warning::

   Mean-variance optimisation is very sensitive to :math:`\mu`, which historical data
   estimates poorly: a few years of returns give an expected return with a standard error
   of several percent per year. Optimal weights tend to concentrate on the assets with the
   best past returns. Black-Litterman and weight bounds exist to temper this.

Efficient frontier
------------------

``POST /analytics/yahoo/efficient-frontier`` —
:func:`~backend.api.analytics.services.optimization.run_efficient_frontier`.

Minimum-variance portfolio (:func:`~backend.api.analytics.quant.optimization.min_variance_portfolio`)
   .. math:: \min_w\ w^\top\Sigma w \quad \text{s.t.}\quad \textstyle\sum_i w_i = 1,\ 0 \le w_i \le 1

Maximum-Sharpe (tangency) portfolio (:func:`~backend.api.analytics.quant.optimization.max_sharpe_portfolio`)
   .. math:: \max_w\ \frac{w^\top\mu - r_f}{\sqrt{w^\top\Sigma w}} \quad \text{s.t.}\quad \textstyle\sum_i w_i = 1,\ 0 \le w_i \le 1

Frontier (:func:`~backend.api.analytics.quant.optimization.min_variance_for_target`)
   ``n_points`` target returns :math:`\mu^*` evenly spaced between the minimum-variance
   return and the highest single-asset return; for each,

   .. math:: \min_w\ w^\top\Sigma w \quad \text{s.t.}\quad \textstyle\sum_i w_i = 1,\ w^\top\mu = \mu^*,\ 0 \le w_i \le 1

   Targets the optimiser cannot reach are skipped. The response also places every asset
   and, if ``weights`` are given, the current portfolio in the (volatility, return) plane.

Black-Litterman
---------------

``POST /analytics/yahoo/black-litterman`` —
:func:`~backend.api.analytics.services.optimization.run_black_litterman` and
:func:`~backend.api.analytics.quant.optimization.black_litterman_posterior`.

Black-Litterman starts from the returns that would make a reference portfolio optimal,
and tilts them towards the investor's views in proportion to their confidence.

Prior (implied equilibrium returns)
   Reverse optimisation of the reference weights :math:`w_{mkt}` (``prior_weights``,
   equal by default) with risk aversion :math:`\delta` (``risk_aversion``, default 2.5):

   .. math:: \Pi = r_f + \delta\, \Sigma\, w_{mkt}

   :math:`\Pi` is a total return (the risk-free rate is added back).

Views
   Each :class:`~backend.api.analytics.schemas.BLView` adds a row to the pick matrix
   :math:`P` and an entry to :math:`Q`:

   * absolute — "asset A returns 8 %": :math:`P_{k,A} = 1`, :math:`Q_k = 0.08`;
   * relative — "A outperforms B by 2 %": :math:`P_{k,A} = 1`, :math:`P_{k,B} = -1`,
     :math:`Q_k = 0.02`.

   Views on tickers without data, or comparing an asset with itself, are skipped with a
   warning.

View uncertainty
   :math:`\Omega` is diagonal. For view :math:`k` with confidence :math:`c_k` (clipped to
   [0.01, 0.99]):

   .. math:: \Omega_{kk} = \left(P\,\tau\Sigma\,P^\top\right)_{kk} \frac{1-c_k}{c_k}

   :math:`c_k = 0.5` makes the view exactly as uncertain as the prior on the same
   portfolio; :math:`c_k \to 1` makes it nearly binding; :math:`c_k \to 0` ignores it.

Posterior (master formula)
   .. math::

      \mu_{BL} = \Pi + \tau\Sigma P^\top \left(P\,\tau\Sigma\,P^\top + \Omega\right)^{-1} (Q - P\Pi)

   with :math:`\tau` = ``tau`` (default 0.05). A pseudo-inverse is used if the middle
   matrix is singular. Without views, :math:`\mu_{BL} = \Pi`.

Portfolios
   A maximum-Sharpe and a minimum-variance portfolio are optimised on :math:`\mu_{BL}`
   and :math:`\Sigma` with per-asset bounds ``[min_weight, max_weight]``
   (:func:`~backend.api.analytics.quant.optimization.optimize_with_bounds`; bounds are
   relaxed to :math:`[\min(lo, 1/n), \max(cap, 1/n)]` so that a solution always exists).
   If the maximum-Sharpe optimisation fails, equal weights are returned with a warning.

Results are cached for ten minutes by the route, keyed on the full request and the
date.

Random portfolio sampler
------------------------

``POST /analytics/yahoo/portfolio-sampler`` —
:func:`~backend.api.analytics.services.optimization.run_portfolio_sampler`.

The sampler explores a large universe (up to 300 tickers) that is too big for a single
optimisation, by drawing many small portfolios and ranking them.

Algorithm
   Repeat until ``n_simulations`` portfolios have been evaluated (at most
   :math:`5 \times` ``n_simulations`` draws):

   1. draw ``portfolio_size`` distinct tickers at random (seeded; a combination already
      drawn is skipped);
   2. estimate :math:`\mu` and :math:`\Sigma` on the dates common to those tickers;
   3. weight them: bounded maximum-Sharpe (``optimization="max_sharpe"``,
      :func:`~backend.api.analytics.quant.optimization.optimize_subset`) or equal weights;
   4. compute return, volatility, Sharpe ratio, average pairwise correlation and the
      diversification ratio, and score the portfolio.

Score
   .. math::

      \text{score} = \text{Sharpe} + \lambda \ln DR, \qquad
      DR = \frac{\sum_i w_i\sigma_i}{\sigma_p} \ge 1

   :math:`\lambda` = ``diversification_weight`` (default 1). :math:`DR` is computed with
   the actual weights (:func:`~backend.api.analytics.quant.optimization.diversification_ratio`):
   :math:`\ln DR = 0` for a single asset or perfectly correlated assets, and grows as the
   weighted holdings offset each other. The response returns the ``top_k`` portfolios by
   score and by Sharpe ratio, plus the whole cloud for plotting.

.. _sampler-data-quality:

Data-quality rules
   * **History coverage.** A ticker needs at least
     :math:`\max(60, \lceil c \cdot B \rceil)` daily observations, where :math:`B` is the
     number of business days in the lookback window and :math:`c` =
     ``min_history_coverage`` (default 0.8). Otherwise it is excluded with the reason,
     instead of having its statistics annualised from a few months of data.
   * The same threshold applies to the *common* history of each drawn portfolio
     (different exchange holidays can shrink it); a portfolio below it counts as failed.
   * **Leveraged and inverse ETFs** are excluded by default (``exclude_leveraged``):
     the route reads their names from the referential and
     :func:`~backend.api.analytics.instruments.is_leveraged_or_inverse` flags names such
     as "Daily (-2x) Inverse". These products reset their exposure daily; in a
     mean-variance search they act as hedges (strongly negative correlation) and can win
     on Sharpe while only cancelling exposure.

   ``excluded`` in the response maps every left-out ticker to its reason.
