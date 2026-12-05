PCA risk decomposition
======================

``POST /analytics/yahoo/pca-risk`` —
:func:`~backend.api.analytics.services.portfolio.run_pca_risk`, helpers in
:mod:`backend.api.analytics.quant.pca`.

Principal component analysis finds the independent directions along which the assets
move together. The endpoint goes one step further than a plain PCA: it measures how much
of **your portfolio's** variance each direction carries, which depends on the weights.

Exact variance decomposition
----------------------------

Let :math:`\Sigma` be the annualised covariance matrix of daily returns (:math:`\times
252`, log returns by default) and :math:`\Sigma = V \Lambda V^\top` its
eigen-decomposition (:math:`V` orthonormal, eigenvalues :math:`\lambda_1 \ge \lambda_2 \ge
\dots \ge 0`). With :math:`y = V^\top w` the coordinates of the portfolio in the eigenbasis:

.. math::

   \sigma_p^2 = w^\top \Sigma w = y^\top \Lambda y = \sum_i \lambda_i\, y_i^2

Every term is non-negative, so :math:`\lambda_i y_i^2` is *the* contribution of component
:math:`i` to the portfolio variance. A large eigenvalue only matters if the portfolio is
exposed to that direction (:math:`y_i \ne 0`).

Correlation mode
   With ``matrix_type="correlation"`` the matrix diagonalised is
   :math:`R = D^{-1}\Sigma D^{-1}` (:math:`D` = diagonal of volatilities). Since
   :math:`\Sigma = DRD`, the identity stays exact with vol-scaled weights
   :math:`\tilde w = Dw`: :math:`\sigma_p^2 = \tilde w^\top R \tilde w = \sum_i \lambda_i
   (v_i^\top \tilde w)^2`. Correlation mode stops high-volatility assets from dominating
   the first components.

Sign convention
   Eigenvectors are defined up to their sign.
   :func:`~backend.api.analytics.quant.pca.pc_sign_normalized` orients each one so that
   its loadings sum to a positive number (or, for a balanced spread, so that its largest
   loading is positive); "all loadings positive" then reads as a common market move.
   The exposure :math:`y_i` flips sign with the vector.

Per component
-------------

.. list-table::
   :header-rows: 1
   :widths: 35 65

   * - Field
     - Definition
   * - ``eigenvalue``, ``factor_volatility``
     - :math:`\lambda_i`, :math:`\sqrt{\lambda_i}` (annualised)
   * - ``explained_variance_ratio``
     - :math:`\lambda_i / \operatorname{tr}(\Sigma)`: weight in the *market*
   * - ``portfolio_exposure``
     - :math:`y_i = v_i^\top w` (or :math:`v_i^\top \tilde w`)
   * - ``variance_contribution``
     - :math:`\lambda_i y_i^2`
   * - ``variance_contribution_pct``
     - :math:`\lambda_i y_i^2 / \sigma_p^2`: weight in *your* portfolio
   * - ``risk_contribution``
     - :math:`\lambda_i y_i^2 / \sigma_p` (volatility units; sums to :math:`\sigma_p`)
   * - ``loadings``, ``top_positive``, ``top_negative``
     - the eigenvector and its largest loadings on each side
   * - ``interpretation``
     - plain-English reading (:func:`~backend.api.analytics.quant.pca.pc_interpretation`)

A component with a high ``explained_variance_ratio`` but a low
``variance_contribution_pct`` is a market risk the weights already net out.

Per asset
---------

The classic Euler risk attribution, as a cross-check (always on :math:`\Sigma`):

.. math::

   \text{MCTR}_i = \frac{(\Sigma w)_i}{\sigma_p}, \qquad
   \text{CTR}_i = w_i\, \text{MCTR}_i, \qquad \sum_i \text{CTR}_i = \sigma_p

plus the asset's PC1 loading, its **PC1 communality** :math:`\lambda_1 v_{1i}^2 /
\Sigma_{ii}` (share of its own variance explained by PC1; 1 is the denominator in
correlation mode) and the component carrying most of its variance
(:math:`\arg\max_k \lambda_k v_{ki}^2`).

Portfolio statistics
--------------------

.. list-table::
   :header-rows: 1
   :widths: 35 65

   * - Field
     - Definition
   * - ``n_components_for_80_matrix`` / ``_90_matrix``
     - components needed to explain 80 % / 90 % of the matrix variance
   * - ``n_components_for_90_portfolio_risk``
     - components needed to reach 90 % of the portfolio variance
   * - ``effective_number_of_bets``
     - :math:`\exp\left(-\sum_i p_i \ln p_i\right)` with :math:`p_i` =
       ``variance_contribution_pct`` (Meucci): 1 if a single component drives all the risk,
       :math:`n` if risk is spread evenly
   * - ``diversification_ratio``
     - :math:`\sum_i w_i \sigma_i / \sigma_p`
   * - ``condition_number``
     - :math:`\lambda_{max} / \lambda_{min}` over positive eigenvalues; a very large value
       flags nearly redundant assets

Warnings and limits
-------------------

* With fewer observations than assets the covariance matrix is singular: the smallest
  eigenvalues are noise (a warning is returned). Use a longer lookback.
* Slightly negative eigenvalues (floating-point noise) are clipped to 0 with a warning.
* At least 30 overlapping prices and 20 returns are required.
