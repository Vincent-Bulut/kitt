"""Price lookups, cumulative returns and volatility (pure functions)."""

from typing import Any

import numpy as np
import pandas as pd

from backend.api.analytics.schemas import ReturnMode, VolFrequency

#: Periods per year used to annualise a volatility.
_ANNUALIZATION = {
    "daily": 252.0,
    "weekly": 52.0,
    "monthly": 12.0,
}


def nearest_prev_price(series: pd.Series, target: pd.Timestamp) -> tuple[float | None, pd.Timestamp | None]:
    """Find the last available price on or before ``target``.

    This "nearest previous close" rule anchors every window of the analytics: a start or
    end date falling on a weekend or holiday uses the previous trading day.

    Args:
        series: Prices indexed by a sorted DatetimeIndex.
        target: Requested date.

    Returns:
        ``(price, date)`` of that observation, or ``(None, None)`` if there is no price
        on or before ``target``.
    """
    s = series.loc[:target].dropna()
    if s.empty:
        return None, None
    v = s.iloc[-1]
    price = float(v.item()) if hasattr(v, "item") else float(v)
    return price, s.index[-1]


def cumulative_returns_series_from_prices(
    prices: pd.Series,
    start_ts: pd.Timestamp,
    end_ts: pd.Timestamp
) -> tuple[pd.Timestamp, float, pd.Series]:
    r"""Cumulative return path from the nearest close on or before ``start_ts``.

    .. math:: R_t = \frac{P_t}{P_{t_0}} - 1

    where :math:`t_0` is the last trading day on or before ``start_ts``.

    Args:
        prices: Close prices indexed by date.
        start_ts: Requested start date.
        end_ts: Requested end date (inclusive).

    Returns:
        ``(start_used, base_price, cum)``: the anchor date :math:`t_0`, the anchor price
        :math:`P_{t_0}` and the cumulative returns from :math:`t_0` to ``end_ts`` as decimals
        (``0.10`` = +10 %), starting at 0.

    Raises:
        ValueError: If there is no price on or before ``start_ts``.
    """
    s = prices.dropna().copy()
    s.index = pd.to_datetime(s.index).tz_localize(None)
    s = s.loc[:end_ts]

    base_price, start_used = nearest_prev_price(s, start_ts)
    if base_price is None:
        raise ValueError(f"No price data on or before {start_ts.date()}")

    # Keep data from start_used onwards
    s2 = s.loc[start_used:]
    if s2.empty:
        raise ValueError("No prices after start_date_used")

    cum = (s2 / base_price) - 1.0
    return start_used, float(base_price), cum


def compute_vols(
    prices: pd.Series,
    start_ts: pd.Timestamp,
    end_ts: pd.Timestamp,
    frequency: VolFrequency,
    return_mode: ReturnMode,
) -> dict[str, Any]:
    r"""Volatility of a price series over a window, per period and annualised.

    Both ends of the window are anchored on the nearest close on or before the requested
    dates. Returns are computed inside that window, either log
    (:math:`r_t = \ln P_t - \ln P_{t-1}`) or arithmetic (:math:`r_t = P_t / P_{t-1} - 1`), and

    .. math::

        \sigma_{period} = \operatorname{std}(r), \qquad
        \sigma_{ann} = \sigma_{period} \sqrt{N}

    with the sample standard deviation (``ddof=1``) and :math:`N` = 252, 52 or 12 for
    daily, weekly or monthly prices.

    Args:
        prices: Closes sampled at ``frequency``.
        start_ts: Requested start date.
        end_ts: Requested end date.
        frequency: Sampling frequency of ``prices``.
        return_mode: ``"log"`` or ``"arith"``.

    Returns:
        A dict with ``start_used``, ``end_used`` (timestamps), ``observations`` (number of
        returns), ``volatility_period`` and ``annualized_volatility`` (decimals).

    Raises:
        ValueError: If an anchor is missing or the window holds fewer than 3 prices.
    """
    s = prices.dropna().copy()
    s.index = pd.to_datetime(s.index).tz_localize(None)

    # anchor dates (nearest <= requested)
    _, start_used = nearest_prev_price(s, start_ts)
    if start_used is None:
        raise ValueError(f"No price data on or before {start_ts.date()}")

    _, end_used = nearest_prev_price(s, end_ts)
    if end_used is None:
        raise ValueError(f"No price data on or before {end_ts.date()}")

    window = s.loc[start_used:end_used].dropna()
    if len(window) < 3:
        raise ValueError("Not enough price points in window")

    if return_mode == "log":
        rets = np.log(window).diff().dropna()
    else:
        rets = window.pct_change().dropna()

    n = int(rets.shape[0])
    if n < 2:
        raise ValueError("Not enough returns to compute volatility")

    vol_period = float(rets.std(ddof=1))
    ann_factor = float(_ANNUALIZATION[frequency])
    vol_ann = float(vol_period * np.sqrt(ann_factor))

    return {
        "start_used": start_used,
        "end_used": end_used,
        "observations": n,
        "volatility_period": vol_period,
        "annualized_volatility": vol_ann,
    }
