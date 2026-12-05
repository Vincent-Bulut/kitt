Methodology
===========

How every figure returned by the API is computed. Each page states the formulas, the
conventions (which prices, which returns, which window) and links to the functions that
implement them.

.. toctree::
   :maxdepth: 2

   conventions
   positions
   performance
   var-es
   monte-carlo
   portfolio-diagnostics
   pca
   regression
   optimization

Notation
--------

.. list-table::
   :widths: 20 80

   * - :math:`P_t`
     - close price at date :math:`t` (adjusted for splits and dividends when
       ``auto_adjust`` is true)
   * - :math:`r_t`
     - return over one period: arithmetic :math:`P_t/P_{t-1}-1` or log :math:`\ln(P_t/P_{t-1})`
   * - :math:`w`
     - portfolio weights, :math:`w_i \ge 0`, :math:`\sum_i w_i = 1`
   * - :math:`\mu,\ \Sigma`
     - mean vector and covariance matrix of the asset returns
   * - :math:`\sigma_p`
     - portfolio volatility :math:`\sqrt{w^\top \Sigma w}`
   * - :math:`\alpha`
     - confidence level of a VaR / ES (0.95, 0.99...) — or the regression intercept,
       depending on the page
   * - :math:`\Phi,\ \varphi`
     - standard normal CDF and density; :math:`z_{q} = \Phi^{-1}(q)`
   * - :math:`r_f`
     - annual risk-free rate (decimal)
