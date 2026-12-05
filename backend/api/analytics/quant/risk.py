"""Value-at-Risk and Expected Shortfall estimators (pure functions).

All estimators take a return series and a confidence level ``alpha`` (e.g. 0.99) and
return the loss as a **positive** fraction of the position (0.023 = a 2.3 % loss). The
horizon is the one of the returns (one day for daily returns). Each estimator returns
0.0 when there are too few observations instead of raising. See
:doc:`/methodology/var-es` for the formulas.
"""

from typing import Any

import numpy as np
import pandas as pd
from scipy.stats import norm


def as_return_series(returns: pd.Series) -> pd.Series:
    """Coerce to numeric and drop NaN and ±inf values.

    Args:
        returns: Returns, possibly with gaps or non-numeric values.

    Returns:
        The clean float series (same index, invalid points removed).
    """
    r = pd.to_numeric(returns, errors="coerce").dropna()
    r = r.replace([np.inf, -np.inf], np.nan).dropna()
    return r

def var_historical(returns: pd.Series, alpha: float) -> float:
    r"""Historical VaR: minus the empirical :math:`(1-\alpha)` quantile of the returns.

    .. math:: \mathrm{VaR}_\alpha = -q_{1-\alpha}(r)

    The quantile is linearly interpolated (NumPy default).

    Args:
        returns: Return series.
        alpha: Confidence level, e.g. 0.95.

    Returns:
        The VaR as a positive loss; 0.0 for an empty series.
    """
    r = as_return_series(returns).to_numpy()
    if r.size == 0:
        return 0.0
    q = np.quantile(r, 1 - alpha)   # left tail threshold in return space
    return float(-q)                # loss positive

def es_historical(returns: pd.Series, alpha: float) -> float:
    r"""Historical Expected Shortfall: average loss on the days at or beyond the historical VaR.

    .. math:: \mathrm{ES}_\alpha = -\mathbb{E}\left[r \mid r \le q_{1-\alpha}(r)\right]

    Args:
        returns: Return series.
        alpha: Confidence level.

    Returns:
        The ES as a positive loss; 0.0 for an empty series.
    """
    r = as_return_series(returns).to_numpy()
    if r.size == 0:
        return 0.0
    q = np.quantile(r, 1 - alpha)
    tail = r[r <= q]
    return float(-np.mean(tail)) if tail.size else 0.0

def var_gaussian(returns: pd.Series, alpha: float) -> float:
    r"""Parametric (Gaussian) VaR from the sample mean and standard deviation.

    .. math:: \mathrm{VaR}_\alpha = -(\mu + \sigma\, z_{1-\alpha})

    where :math:`z_{1-\alpha} = \Phi^{-1}(1-\alpha) < 0`.

    Args:
        returns: Return series.
        alpha: Confidence level.

    Returns:
        The VaR as a positive loss; 0.0 with fewer than 2 points or zero volatility.
    """
    r = as_return_series(returns)
    if r.empty or len(r) < 2:
        return 0.0
    mu = float(r.mean())
    sigma = float(r.std(ddof=1))
    if sigma == 0:
        return 0.0
    z_left = float(norm.ppf(1 - alpha))  # negative
    var_return = mu + sigma * z_left
    return float(-var_return)

def es_gaussian(returns: pd.Series, alpha: float) -> float:
    r"""Parametric (Gaussian) Expected Shortfall.

    .. math:: \mathrm{ES}_\alpha = -\mu + \sigma \frac{\varphi(z_{1-\alpha})}{1-\alpha}

    where :math:`\varphi` is the standard normal density.

    Args:
        returns: Return series.
        alpha: Confidence level.

    Returns:
        The ES as a positive loss; 0.0 with fewer than 2 points or zero volatility.
    """
    r = as_return_series(returns)
    if r.empty or len(r) < 2:
        return 0.0
    mu = float(r.mean())
    sigma = float(r.std(ddof=1))
    if sigma == 0:
        return 0.0
    z_left = float(norm.ppf(1 - alpha))
    phi = float(norm.pdf(z_left))
    es_return = mu - sigma * (phi / (1 - alpha))  # left-tail ES in return space
    return float(-es_return)

def var_cornish_fisher(returns: pd.Series, alpha: float) -> float:
    r"""Cornish-Fisher VaR: the Gaussian VaR with a quantile corrected for skewness and kurtosis.

    .. math::

        z_{CF} = z + \frac{(z^2-1)S}{6} + \frac{(z^3-3z)K}{24} - \frac{(2z^3-5z)S^2}{36}

        \mathrm{VaR}_\alpha = -(\mu + \sigma\, z_{CF})

    with :math:`z = \Phi^{-1}(1-\alpha)`, :math:`S` the sample skewness and :math:`K` the
    sample *excess* kurtosis (pandas conventions). Fat left tails (:math:`S<0`, :math:`K>0`)
    increase the VaR.

    Args:
        returns: Return series.
        alpha: Confidence level.

    Returns:
        The VaR as a positive loss; 0.0 with fewer than 5 points or zero volatility.
    """
    r = as_return_series(returns)
    if r.empty or len(r) < 5:
        return 0.0

    mu = float(r.mean())
    sigma = float(r.std(ddof=1))
    if sigma == 0:
        return 0.0

    # sample skewness and excess kurtosis
    s = float(r.skew())
    k_excess = float(r.kurtosis())  # pandas = excess kurtosis by default

    z = float(norm.ppf(1 - alpha))  # negative (left tail)
    z2 = z * z
    z3 = z2 * z

    # Cornish-Fisher expansion
    z_cf = (
        z
        + (1/6) * (z2 - 1) * s
        + (1/24) * (z3 - 3*z) * k_excess
        - (1/36) * (2*z3 - 5*z) * (s**2)
    )

    var_return = mu + sigma * z_cf
    return float(-var_return)

def es_cf_empirical_tail(returns: pd.Series, alpha: float) -> float:
    """Expected Shortfall beyond the Cornish-Fisher VaR, averaged on the observed returns.

    The threshold is :func:`var_cornish_fisher`; the ES is minus the mean of the realised
    returns at or below it. A pragmatic estimator (there is no closed form for the
    Cornish-Fisher ES): it is 0.0 if no realised return reaches the threshold.

    Args:
        returns: Return series.
        alpha: Confidence level.

    Returns:
        The ES as a positive loss.
    """
    r = as_return_series(returns).to_numpy()
    if r.size == 0:
        return 0.0

    var_cf_loss = var_cornish_fisher(pd.Series(r), alpha)  # positive loss
    threshold_return = -var_cf_loss                         # return threshold (negative)

    tail = r[r <= threshold_return]
    return float(-np.mean(tail)) if tail.size else 0.0

def es_summary(returns: pd.Series, confidence_levels: list[float]) -> list[dict[str, Any]]:
    """Compute the six VaR / ES estimators for each confidence level.

    Args:
        returns: Return series.
        confidence_levels: Levels such as ``[0.95, 0.99]``.

    Returns:
        One dict per level, with keys ``confidence_level``, ``var_historical``,
        ``es_historical``, ``var_gaussian``, ``es_gaussian``, ``var_cornish_fisher`` and
        ``es_cf_empirical_tail`` (the fields of
        :class:`~backend.api.analytics.schemas.VaREsPoint`).
    """
    out = []
    for alpha in confidence_levels:
        out.append({
            "confidence_level": float(alpha),
            "var_historical": var_historical(returns, alpha),
            "es_historical": es_historical(returns, alpha),
            "var_gaussian": var_gaussian(returns, alpha),
            "es_gaussian": es_gaussian(returns, alpha),
            "var_cornish_fisher": var_cornish_fisher(returns, alpha),
            "es_cf_empirical_tail": es_cf_empirical_tail(returns, alpha),
        })
    return out


def overlapping_horizon_returns(rets: np.ndarray, horizon: int) -> np.ndarray:
    r"""Compound daily simple returns over rolling, overlapping windows of ``horizon`` days.

    .. math:: R^{(h)}_{t,i} = \prod_{s=t-h+1}^{t} (1 + r_{s,i}) - 1

    computed from cumulative products. Weights are held fixed over each window, so the
    portfolio horizon return stays exactly :math:`\sum_i w_i R^{(h)}_{t,i}` — which keeps
    the VaR / ES decompositions additive.

    Args:
        rets: Daily simple returns, shape ``(n, k)``.
        horizon: Window length in days; 1 returns ``rets`` unchanged.

    Returns:
        Horizon returns, shape ``(n - horizon + 1, k)``; row ``j`` ends on day ``j + horizon - 1``.
    """
    if horizon <= 1:
        return rets
    growth = np.cumprod(1.0 + rets, axis=0)
    growth = np.vstack([np.ones((1, rets.shape[1])), growth])
    return growth[horizon:] / growth[:-horizon] - 1.0
