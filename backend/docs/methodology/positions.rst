Positions and P&L
=================

``GET /portfolios/{id}/positions-view`` computes the holdings of a portfolio from its
transactions with **weighted-average-cost** (WAC) accounting.

Accounting rules
----------------

Implemented by :func:`backend.api.transactions._compute_position`. For each symbol,
transactions are replayed in (date, id) order, keeping a quantity :math:`Q`, a cost basis
:math:`C` and a realised P&L :math:`R`:

BUY of :math:`q` units at price :math:`p` with fee :math:`f`
   .. math:: C \leftarrow C + q\,p + f, \qquad Q \leftarrow Q + q

   Fees are capitalised into the cost basis.

SELL of :math:`q \le Q` units at price :math:`p` with fee :math:`f`
   .. math::

      \bar c = C / Q, \qquad
      R \leftarrow R + (p - \bar c)\,q - f, \qquad
      C \leftarrow C - \bar c\,q, \qquad
      Q \leftarrow Q - q

   A sale does not change the average cost :math:`\bar c` of the remaining units. Its fee
   reduces the realised P&L.

Over-selling
   Units sold beyond the quantity held (or with no position) are booked at a zero cost
   basis: their whole proceeds go to the realised P&L, and :math:`Q` becomes negative.
   Short positions are not otherwise modelled (no market value, no unrealised P&L).

Example
   Buy 10 @ 100 with a 5 fee, then sell 4 @ 120 with a 2 fee:

   * after the buy: :math:`C = 1005`, :math:`Q = 10`, :math:`\bar c = 100.5`;
   * the sale realises :math:`(120 - 100.5) \times 4 - 2 = 76`;
   * remaining: :math:`Q = 6`, :math:`C = 603`, :math:`\bar c = 100.5`.

Market figures
--------------

The last close of every symbol is fetched in a single Yahoo call over the last five days
(:func:`backend.api.transactions._fetch_last_prices`), so weekends and holidays still
yield a price. ``asof_used`` is the most recent close date used. For each row with
:math:`Q > 0` and a price :math:`P`:

.. list-table::
   :header-rows: 1
   :widths: 35 65

   * - Field
     - Formula
   * - ``market_value``
     - :math:`Q \cdot P`
   * - ``unrealized_pnl``
     - :math:`Q \cdot P - C`
   * - ``total_pnl``
     - realised + unrealised
   * - ``weight``
     - market value / total market value of the portfolio
   * - ``estimated_ter_cost_annual``
     - market value :math:`\times` ``assets.fees`` (TER as a decimal): what the fund
       charges per year at the current value
   * - ``contribution_to_portfolio_pnl``
     - row total P&L / portfolio total P&L

Without a price, the market fields are ``None`` and ``price_error`` explains why; the
accounting fields (quantity, cost, realised P&L, fees) are still returned. Rows are sorted
by decreasing market value.

Limitations
-----------

* **No currency conversion.** Rows are in the currency of their asset and the portfolio
  totals simply add them; totals are only meaningful for a single-currency portfolio.
* Cash, dividends received and corporate actions are not modelled: P&L comes from prices
  and recorded trades only.
* ``auto_adjust`` closes are used for the market price; for a distributing fund this is
  close to, but not exactly, the traded price on the last day.
