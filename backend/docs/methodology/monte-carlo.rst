Monte Carlo simulation
======================

``POST /analytics/yahoo/monte-carlo`` —
:func:`~backend.api.analytics.services.risk.run_monte_carlo` and
:func:`~backend.api.analytics.quant.simulation.simulate_gbm_paths`.

Model
-----

Asset prices follow a **multivariate geometric Brownian motion**: daily log-returns are
independent and normally distributed with a constant mean vector :math:`\mu` and
covariance matrix :math:`\Sigma`.

Calibration
   :math:`\mu` and :math:`\Sigma` are the sample mean and covariance of the **daily log
   returns** over the lookback window (overlapping history of the holdings, at least 30
   prices). They are used as daily parameters, without annualisation.

Correlated shocks
   :math:`\Sigma = LL^\top` by Cholesky decomposition (with a :math:`10^{-10}` diagonal
   jitter). If :math:`\Sigma` is not positive definite (e.g. more assets than
   observations), the fallback is an eigen-decomposition with eigenvalues clipped at
   :math:`10^{-12}`: :math:`L = V \operatorname{diag}(\sqrt{\lambda})`.

Paths
   For every simulation and every day :math:`s = 1..H`, draw :math:`z_s \sim \mathcal N(0, I)`:

   .. math::

      \ln \frac{S_{t,i}}{S_{0,i}} = \sum_{s=1}^{t} \Big[ \big(\mu_i - \tfrac12 \Sigma_{ii}\big) + (L z_s)_i \Big]

   The :math:`-\frac12\Sigma_{ii}` term is the Itô correction.

   .. note::

      :math:`\mu` is estimated on log-returns, which already include the
      :math:`-\frac12\sigma^2` drag. Subtracting it once more makes the simulated median
      drift lower than the historical one by :math:`\frac12\sigma_i^2` per day (about
      2 % per year for a 20 %-volatility asset). The projection is therefore slightly
      conservative.

Portfolio value
   .. math:: V_t = V_0 \sum_i w_i \frac{S_{t,i}}{S_{0,i}}

   The weights apply at :math:`t = 0` and then drift with prices: the simulated portfolio
   is **buy-and-hold**, not rebalanced.

Outputs
-------

* ``percentiles``: the 5th, 25th, 50th, 75th and 95th percentiles of :math:`V_t` across
  simulations, at every step (the fan chart);
* ``samples``: ``n_sample_paths`` paths chosen at random (seed + 1), for display;
* ``dates``: business days from today (Monday to Friday, exchange holidays ignored);
* ``stats``: expected and percentile final values, :math:`P(V_H > V_0)`
  (``prob_positive``), and the annualised drift :math:`252\, w^\top\mu` and volatility
  :math:`\sqrt{252\, w^\top\Sigma w}` implied by the calibration.

Reproducibility and limits
--------------------------

* The same request (same ``seed``) returns the same paths: the generator is
  :func:`numpy.random.default_rng` seeded with ``seed``.
* Paths are generated in chunks of about 4 M floats per array; the random stream is
  consumed in the same order, so the result is identical to a one-shot simulation while
  memory stays bounded (see :doc:`/guide/concurrency-and-caching`).
* :class:`~backend.api.analytics.schemas.MonteCarloRequest` limits ``horizon_days`` to
  10–2,520, ``n_simulations`` to 50–20,000 and their product to 10 M.

What the model ignores
   Fat tails, volatility clustering, regime changes and parameter uncertainty: with a
   3-year lookback, :math:`\mu` in particular is estimated with a large error. Read the
   fan as "what the last few years would imply if they repeated", not as a forecast.
