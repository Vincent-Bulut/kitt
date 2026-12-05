"""Ordinary least squares regression against a benchmark."""

import numpy as np

#: Periods per year of each regression frequency.
REGRESSION_ANNUALIZATION = {"daily": 252.0, "weekly": 52.0}
#: Window of the rolling beta / R², in periods.
REGRESSION_ROLLING_WINDOW = {"daily": 63, "weekly": 26}  # ~ one quarter / half a year


def ols_simple(x: np.ndarray, y: np.ndarray) -> dict[str, float]:
    r"""Simple OLS regression :math:`y = \alpha + \beta x + \varepsilon` with classical standard errors.

    .. math::

        \hat\beta = \frac{S_{xy}}{S_{xx}}, \quad \hat\alpha = \bar y - \hat\beta \bar x, \quad
        R^2 = 1 - \frac{SSE}{S_{yy}}

        s^2 = \frac{SSE}{n-2}, \quad
        se(\hat\beta) = \sqrt{\frac{s^2}{S_{xx}}}, \quad
        se(\hat\alpha) = \sqrt{s^2\left(\frac{1}{n} + \frac{\bar x^2}{S_{xx}}\right)}

    Args:
        x: Regressor (benchmark returns).
        y: Response (portfolio or asset returns), same length.

    Returns:
        A dict with ``alpha``, ``beta``, ``r_squared``, ``adj_r_squared``, ``se_alpha``,
        ``se_beta``, ``resid_std`` (:math:`s`) and ``dof`` (:math:`n-2`). ``alpha`` is per
        period (not annualised).

    Raises:
        ValueError: If ``x`` has zero variance.
    """
    n = len(x)
    x_mean, y_mean = float(np.mean(x)), float(np.mean(y))
    sxx = float(np.sum((x - x_mean) ** 2))
    syy = float(np.sum((y - y_mean) ** 2))
    if sxx <= 0:
        raise ValueError("Benchmark returns have zero variance")

    beta = float(np.sum((x - x_mean) * (y - y_mean)) / sxx)
    alpha = y_mean - beta * x_mean
    resid = y - alpha - beta * x
    sse = float(np.sum(resid ** 2))

    r2 = 1.0 - sse / syy if syy > 0 else 0.0
    dof = n - 2
    sigma2 = sse / dof if dof > 0 else 0.0
    se_beta = float(np.sqrt(sigma2 / sxx))
    se_alpha = float(np.sqrt(sigma2 * (1.0 / n + x_mean ** 2 / sxx)))

    return {
        "alpha": alpha,
        "beta": beta,
        "r_squared": r2,
        "adj_r_squared": 1.0 - (1.0 - r2) * (n - 1) / dof if dof > 0 else r2,
        "se_alpha": se_alpha,
        "se_beta": se_beta,
        "resid_std": float(np.sqrt(sigma2)),
        "dof": dof,
    }
