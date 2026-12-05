Performance, volatility and drawdowns
=====================================

Per-ticker metrics of :mod:`backend.api.analytics.services.performance`. Each ticker is
computed independently; failures are reported per ticker in ``errors``.

Performance table
-----------------

``/analytics/yahoo/perf`` — :func:`~backend.api.analytics.services.performance.yahoo_perf_asof`.

Ten years of daily closes are downloaded. The reference close :math:`P_T` is the last
close on or before ``asof`` (the latest close if omitted). For each period, the base
close :math:`P_B` is the last close on or before the target date:

.. list-table::
   :header-rows: 1

   * - Period
     - 1D
     - 1W
     - 1M
     - YTD
     - 1Y
     - 3Y
     - 5Y
   * - Target date
     - :math:`T` − 1 d
     - :math:`T` − 7 d
     - :math:`T` − 30 d
     - 1 Jan of :math:`T`'s year
     - :math:`T` − 365 d
     - :math:`T` − 1095 d
     - :math:`T` − 1825 d

.. math:: \text{perf} = \left(\frac{P_T}{P_B} - 1\right) \times 100 \quad\text{(percent)}

A period longer than the available history returns ``None``. Note that YTD uses the last
close on or before 1 January, i.e. the previous year's last close.

Arithmetic return
-----------------

``/analytics/yahoo/arithmetic-return`` — :func:`~backend.api.analytics.services.performance.yahoo_arithmetic_return`.

.. math:: \left(\frac{P_{end}}{P_{start}} - 1\right) \times 100

with both prices anchored on the nearest close on or before the requested dates.

Cumulative returns
------------------

``/analytics/yahoo/cumulative-returns`` —
:func:`~backend.api.analytics.quant.returns.cumulative_returns_series_from_prices`.

.. math:: R_t = \frac{P_t}{P_{t_0}} - 1, \qquad t_0 \le t \le \text{end}

where :math:`t_0` is the last close on or before ``start_date``. The path starts at 0 and
is returned as decimals. All tickers are downloaded in one call.

Volatility
----------

``/analytics/yahoo/annualized-volatility`` —
:func:`~backend.api.analytics.quant.returns.compute_vols`.

Prices are sampled at the requested ``frequency`` (daily, weekly or monthly Yahoo bars).
Both ends are anchored on the nearest bar on or before the requested dates; returns are
computed inside the window (log by default) and

.. math::

   \sigma_{period} = \sqrt{\frac{1}{n-1}\sum_{t=1}^{n} (r_t - \bar r)^2}, \qquad
   \sigma_{ann} = \sigma_{period}\,\sqrt{N}, \quad N \in \{252, 52, 12\}

At least 3 prices are required. ``volatility_period`` is the non-annualised figure.

Drawdowns
---------

``/analytics/yahoo/drawdowns`` — :mod:`backend.api.analytics.quant.drawdown`.

Prices are taken from the first close on or after ``start_date`` (at least 5 prices).

Drawdown series (:func:`~backend.api.analytics.quant.drawdown.drawdown_series`)
   .. math:: M_t = \max_{s \le t} P_s, \qquad DD_t = \frac{P_t}{M_t} - 1 \le 0

Maximum drawdown path (:func:`~backend.api.analytics.quant.drawdown.max_drawdown_path`)
   * **trough**: the date of :math:`\min_t DD_t`; ``max_drawdown`` is that minimum;
   * **peak**: the date of the highest price before the trough;
   * **recovery**: the first date after the trough with :math:`P_t \ge P_{peak}`, or
     ``None`` if the price has not recovered by the end of the window.

Episodes (:func:`~backend.api.analytics.quant.drawdown.drawdown_metrics_and_episodes`)
   An episode is a maximal run of consecutive observations with :math:`DD_t < 0`.

   * ``start_date`` / ``end_date``: first and last underwater observation (``end_date``
     is ``None`` if the episode is still open at the end of the window);
   * ``trough_date`` and ``max_drawdown``: the deepest point of the episode;
   * ``duration_days``: number of underwater observations (trading days).

Metrics
   ``max_drawdown`` and ``current_drawdown`` (:math:`DD` on the last day), number of
   episodes, average and maximum episode length in trading days, and
   ``worst_episode_trough`` (equal to ``max_drawdown`` when there is at least one episode).

``include_series=true`` also returns the daily price / running max / drawdown series.

All metrics in one call
-----------------------

``POST /analytics/yahoo/all-metrics`` runs the performance table, volatility (arithmetic
returns), drawdowns (series included), per-ticker VaR / ES (arithmetic) and cumulative
returns over the window ``[asof − period, asof]`` (``asof`` defaults to today; ``period``
uses the lookback days of :doc:`conventions`).
