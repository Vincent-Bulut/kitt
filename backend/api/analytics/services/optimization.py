"""Portfolio construction: efficient frontier, Black-Litterman and random portfolio sampler."""

from typing import Any

import numpy as np
import pandas as pd

from backend.api.analytics.market_data import PERIOD_DAYS, download_close_daily_multi
from backend.api.analytics.quant.optimization import (
    avg_off_diag_correlation,
    black_litterman_posterior,
    build_portfolio_descriptor,
    diversification_ratio,
    max_sharpe_portfolio,
    min_variance_for_target,
    min_variance_portfolio,
    optimize_subset,
    optimize_with_bounds,
    portfolio_perf,
)
from backend.api.cache import TTLStore

#: Cache of :func:`run_efficient_frontier` results.
EF_CACHE = TTLStore(ttl=600, max_mb=16)

#: Cache of :func:`run_portfolio_sampler` results.
SAMPLER_CACHE = TTLStore(ttl=600, max_mb=16)

#: Cache of Black-Litterman results, filled by the route (the service itself does not cache).
BL_CACHE = TTLStore(ttl=600, max_mb=8)


def run_efficient_frontier(
    tickers: list[str],
    weights: list[float] | None,
    lookback_period: str,
    auto_adjust: bool,
    risk_free_rate: float,
    n_points: int,
) -> dict[str, Any]:
    """Long-only efficient frontier with its minimum-variance and maximum-Sharpe portfolios.

    Expected returns and covariance are annualised from daily log-returns (x 252). The
    frontier spans ``n_points`` target returns from the minimum-variance return to the
    highest single-asset return; targets the optimiser cannot reach are skipped.

    Args:
        tickers: At least 2 Yahoo symbols.
        weights: Current weights to place on the chart, or ``None``.
        lookback_period: Window ending today: ``1M``, ``3M``, ``6M``, ``1Y``, ``2Y``, ``3Y``,
            ``5Y`` or ``10Y`` (anything else means ``3Y``).
        auto_adjust: Adjusted (``True``) or raw closes.
        risk_free_rate: Annual risk-free rate (decimal), for the Sharpe ratios.
        n_points: Number of frontier points.

    Returns:
        The fields of :class:`~backend.api.analytics.schemas.EfficientFrontierResponse`.

    Raises:
        ValueError: With fewer than 2 usable tickers, too short an overlap, or if the
            minimum-variance / maximum-Sharpe optimisation fails.
    """
    if len(tickers) < 2:
        raise ValueError("At least 2 tickers are required to compute an efficient frontier")

    days = PERIOD_DAYS.get(lookback_period.upper(), 1095)
    end_ts = pd.Timestamp.now().normalize()
    start_ts = end_ts - pd.Timedelta(days=days)

    current_w_arr: np.ndarray | None = None
    if weights is not None:
        if len(weights) != len(tickers):
            raise ValueError("weights length must match tickers length")
        w = np.array(weights, dtype=float)
        if np.any(w < 0):
            raise ValueError("weights must be non-negative")
        s = w.sum()
        if s > 0:
            current_w_arr = w / s

    cache_key = (
        "ef",
        tuple(tickers),
        None if current_w_arr is None else tuple(round(float(x), 6) for x in current_w_arr.tolist()),
        lookback_period,
        auto_adjust,
        round(float(risk_free_rate), 6),
        int(n_points),
        end_ts.date().isoformat(),
    )
    cached = EF_CACHE.get(cache_key)
    if cached is not None:
        return cached

    close = download_close_daily_multi(tickers, start_ts, end_ts, auto_adjust)
    if close.empty:
        raise ValueError("No price data returned by Yahoo")

    available = [t for t in tickers if t in close.columns]
    errors: dict[str, str] = {t: "Ticker not found in downloaded data"
                              for t in tickers if t not in close.columns}
    if len(available) < 2:
        raise ValueError("Need at least 2 tickers with price data for the frontier")

    # Re-align current weights to available tickers (renormalize) if provided
    current_w_aligned: np.ndarray | None = None
    if current_w_arr is not None:
        keep_mask = np.array([t in close.columns for t in tickers])
        w_kept = current_w_arr[keep_mask]
        sk = w_kept.sum()
        current_w_aligned = (w_kept / sk) if sk > 0 else None

    prices = close[available].dropna(how="any")
    if len(prices) < 30:
        raise ValueError("Not enough overlapping price observations (need >= 30)")

    log_rets = np.log(prices / prices.shift(1)).dropna()
    if len(log_rets) < 20:
        raise ValueError("Not enough return observations to compute frontier")

    ann_factor = 252.0
    mu = log_rets.mean().to_numpy() * ann_factor                # annualized
    cov = log_rets.cov().to_numpy() * ann_factor                # annualized

    rf = float(risk_free_rate)

    # Special portfolios
    w_minvar = min_variance_portfolio(mu, cov)
    w_tangent = max_sharpe_portfolio(mu, cov, rf)

    minvar_desc = build_portfolio_descriptor(w_minvar, available, mu, cov, rf)
    tangent_desc = build_portfolio_descriptor(w_tangent, available, mu, cov, rf)

    # Frontier: span from min-var return up to max individual asset return
    r_min = minvar_desc["expected_return"]
    r_max = float(np.max(mu))
    if r_max <= r_min:
        # Edge case: nothing to span — just emit the single point
        targets = np.array([r_min])
    else:
        targets = np.linspace(r_min, r_max, int(n_points))

    frontier_points: list[dict[str, float]] = []
    for t in targets:
        w_opt = min_variance_for_target(float(t), mu, cov)
        if w_opt is None:
            continue
        ret, vol = portfolio_perf(w_opt, mu, cov)
        sharpe = ((ret - rf) / vol) if vol > 0 else 0.0
        frontier_points.append({
            "expected_return": ret,
            "volatility": vol,
            "sharpe": sharpe,
        })

    # Individual assets
    asset_points: list[dict[str, Any]] = []
    for i, t in enumerate(available):
        sigma_i = float(np.sqrt(max(cov[i, i], 0.0)))
        asset_points.append({
            "ticker": t,
            "expected_return": float(mu[i]),
            "volatility": sigma_i,
        })

    current_desc: dict[str, Any] | None = None
    if current_w_aligned is not None and current_w_aligned.size == len(available):
        current_desc = build_portfolio_descriptor(current_w_aligned, available, mu, cov, rf)

    out = {
        "tickers": available,
        "risk_free_rate": rf,
        "observations": len(log_rets),
        "start_date_used": log_rets.index[0].date().isoformat(),
        "end_date_used": log_rets.index[-1].date().isoformat(),
        "frontier": frontier_points,
        "assets": asset_points,
        "min_variance": minvar_desc,
        "max_sharpe": tangent_desc,
        "current_portfolio": current_desc,
        "errors": errors,
    }
    EF_CACHE.set(cache_key, out)
    return out


def run_black_litterman(
    tickers: list[str],
    prior_weights: list[float] | None,
    views: list[Any],
    lookback_period: str,
    auto_adjust: bool,
    risk_free_rate: float,
    risk_aversion: float,
    tau: float,
    max_weight: float,
    min_weight: float,
) -> dict[str, Any]:
    """Black-Litterman posterior returns and the portfolios optimised on them.

    Builds the pick matrix :math:`P`, view vector :math:`Q` and confidences from
    ``views`` (views on tickers without data are skipped with a warning), computes the
    implied and posterior returns
    (:func:`~backend.api.analytics.quant.optimization.black_litterman_posterior`) and
    optimises a bounded max-Sharpe and a minimum-variance portfolio on the posterior.
    See :doc:`/methodology/optimization`.

    Args:
        tickers: At least 2 Yahoo symbols.
        prior_weights: Market / equilibrium weights, or ``None`` for equal weights.
        views: :class:`~backend.api.analytics.schemas.BLView` objects.
        lookback_period: Window ending today: ``1M``, ``3M``, ``6M``, ``1Y``, ``2Y``, ``3Y``,
            ``5Y`` or ``10Y`` (anything else means ``3Y``).
        auto_adjust: Adjusted (``True``) or raw closes.
        risk_free_rate: Annual risk-free rate.
        risk_aversion: :math:`\\delta` of the reverse optimisation.
        tau: :math:`\\tau`, uncertainty of the prior.
        max_weight: Upper bound per asset.
        min_weight: Lower bound per asset.

    Returns:
        The fields of :class:`~backend.api.analytics.schemas.BlackLittermanResponse`.

    Raises:
        ValueError: On invalid prior weights or insufficient data.
    """
    if len(tickers) < 2:
        raise ValueError("At least 2 tickers are required for the Black-Litterman model")

    days = PERIOD_DAYS.get(lookback_period.upper(), 1095)
    end_ts = pd.Timestamp.now().normalize()
    start_ts = end_ts - pd.Timedelta(days=days)

    # Normalize prior (market) weights aligned to the input ticker order.
    prior_arr: np.ndarray | None = None
    if prior_weights is not None:
        if len(prior_weights) != len(tickers):
            raise ValueError("prior_weights length must match tickers length")
        pw = np.array(prior_weights, dtype=float)
        if np.any(pw < 0):
            raise ValueError("prior_weights must be non-negative")
        s = pw.sum()
        if s > 0:
            prior_arr = pw / s

    close = download_close_daily_multi(tickers, start_ts, end_ts, auto_adjust)
    if close.empty:
        raise ValueError("No price data returned by Yahoo")

    available = [t for t in tickers if t in close.columns]
    errors: dict[str, str] = {t: "Ticker not found in downloaded data"
                              for t in tickers if t not in close.columns}
    if len(available) < 2:
        raise ValueError("Need at least 2 tickers with price data for Black-Litterman")

    # Re-align prior weights to available tickers (renormalize); default equal weights.
    if prior_arr is not None:
        keep_mask = np.array([t in close.columns for t in tickers])
        w_kept = prior_arr[keep_mask]
        sk = w_kept.sum()
        w_mkt = (w_kept / sk) if sk > 0 else np.full(len(available), 1.0 / len(available))
    else:
        w_mkt = np.full(len(available), 1.0 / len(available))

    prices = close[available].dropna(how="any")
    if len(prices) < 30:
        raise ValueError("Not enough overlapping price observations (need >= 30)")

    log_rets = np.log(prices / prices.shift(1)).dropna()
    if len(log_rets) < 20:
        raise ValueError("Not enough return observations for Black-Litterman")

    ann_factor = 252.0
    cov = log_rets.cov().to_numpy() * ann_factor                # annualized
    rf = float(risk_free_rate)

    idx = {t: i for i, t in enumerate(available)}

    # Build the picking matrix P and view vector Q from the user's views.
    rows: list[np.ndarray] = []
    q_vals: list[float] = []
    conf_vals: list[float] = []
    warnings: list[str] = []
    for v in views:
        vtype = getattr(v, "view_type", "absolute")
        asset = getattr(v, "asset", None)
        if asset not in idx:
            warnings.append(f"View skipped: '{asset}' has no price data")
            continue
        row = np.zeros(len(available))
        if vtype == "relative":
            other = getattr(v, "asset_other", None)
            if other not in idx:
                warnings.append(f"Relative view skipped: '{other}' has no price data")
                continue
            if other == asset:
                warnings.append(f"Relative view skipped: '{asset}' compared with itself")
                continue
            row[idx[asset]] = 1.0
            row[idx[other]] = -1.0
        else:
            row[idx[asset]] = 1.0
        rows.append(row)
        q_vals.append(float(v.value))
        conf_vals.append(float(getattr(v, "confidence", 0.5)))

    if rows:
        P = np.vstack(rows)
        Q = np.array(q_vals, dtype=float)
        confidences = np.array(conf_vals, dtype=float)
    else:
        P = None
        Q = None
        confidences = None

    implied, posterior = black_litterman_posterior(
        cov=cov, w_mkt=w_mkt, rf=rf, risk_aversion=float(risk_aversion),
        tau=float(tau), P=P, Q=Q, confidences=confidences,
    )

    n = len(available)

    # Optimal (max-Sharpe on posterior returns) with min/max weight bounds.
    def neg_sharpe(w):
        ret = float(np.dot(w, posterior))
        var = float(w @ cov @ w)
        vol = float(np.sqrt(max(var, 1e-18)))
        return -(ret - rf) / vol if vol > 0 else 0.0

    w_opt = optimize_with_bounds(neg_sharpe, n, max_weight, min_weight)
    if w_opt is None:
        warnings.append("Max-Sharpe optimization did not converge; using equal weights")
        w_opt = np.full(n, 1.0 / n)

    w_minvar = optimize_with_bounds(lambda w: float(w @ cov @ w), n, max_weight, min_weight)
    if w_minvar is None:
        w_minvar = np.full(n, 1.0 / n)

    optimal_desc = build_portfolio_descriptor(w_opt, available, posterior, cov, rf)
    minvar_desc = build_portfolio_descriptor(w_minvar, available, posterior, cov, rf)

    asset_points: list[dict[str, Any]] = []
    for i, t in enumerate(available):
        asset_points.append({
            "ticker": t,
            "prior_return": float(implied[i]),
            "posterior_return": float(posterior[i]),
            "volatility": float(np.sqrt(max(cov[i, i], 0.0))),
            "prior_weight": float(w_mkt[i]),
            "optimal_weight": float(w_opt[i]),
        })

    out = {
        "tickers": available,
        "risk_free_rate": rf,
        "risk_aversion": float(risk_aversion),
        "tau": float(tau),
        "observations": len(log_rets),
        "start_date_used": log_rets.index[0].date().isoformat(),
        "end_date_used": log_rets.index[-1].date().isoformat(),
        "assets": asset_points,
        "prior_weights": {available[i]: float(w_mkt[i]) for i in range(n)},
        "implied_returns": {available[i]: float(implied[i]) for i in range(n)},
        "posterior_returns": {available[i]: float(posterior[i]) for i in range(n)},
        "optimal": optimal_desc,
        "min_variance": minvar_desc,
        "n_views_applied": 0 if P is None else int(P.shape[0]),
        "warnings": warnings,
        "errors": errors,
    }
    return out


def run_portfolio_sampler(
    tickers: list[str],
    portfolio_size: int,
    n_simulations: int,
    top_k: int,
    lookback_period: str,
    auto_adjust: bool,
    risk_free_rate: float,
    diversification_weight: float,
    max_weight: float,
    min_weight: float,
    optimization: str,
    seed: int,
    min_history_coverage: float = 0.8,
    excluded: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Draw random portfolios from the universe and rank them.

    Each draw picks ``portfolio_size`` distinct tickers (never the same combination
    twice), weights them (bounded max-Sharpe or equal weights) on their common daily
    log-returns, and scores them::

        composite_score = sharpe + diversification_weight * ln(diversification_ratio)

    where ``diversification_ratio = sum(w_i * sigma_i) / sigma_p`` uses the portfolio's
    actual weights (``ln(DR) = 0`` for a single asset or perfectly correlated assets).

    Data-quality rules: a ticker needs at least ``max(60, min_history_coverage x
    business days of the window)`` observations, otherwise it is excluded with its reason;
    a drawn portfolio whose *common* history is shorter is counted as failed.

    Args:
        tickers: The universe (duplicates and excluded tickers are dropped).
        portfolio_size: Number of assets per portfolio.
        n_simulations: Number of portfolios to evaluate (at most ``5 x n_simulations`` draws).
        top_k: Number of portfolios returned in each ranking.
        lookback_period: Window ending today: ``1M``, ``3M``, ``6M``, ``1Y``, ``2Y``, ``3Y``,
            ``5Y`` or ``10Y`` (anything else means ``3Y``).
        auto_adjust: Adjusted (``True``) or raw closes.
        risk_free_rate: Annual risk-free rate.
        diversification_weight: :math:`\\lambda`, weight of ``ln(DR)`` in the score.
        max_weight: Upper bound per asset.
        min_weight: Lower bound per asset.
        optimization: ``"max_sharpe"`` or ``"equal_weight"``.
        seed: Random seed (same request, same draws).
        min_history_coverage: Required share of the window's business days.
        excluded: Tickers left out by the caller (e.g. leveraged / inverse ETFs) with a reason.

    Returns:
        The fields of :class:`~backend.api.analytics.schemas.PortfolioSamplerResponse`.

    Raises:
        ValueError: If fewer than ``portfolio_size`` tickers are usable or no portfolio
            could be evaluated.
    """
    excluded = dict(excluded or {})
    # de-dup tickers while preserving order, without the excluded ones
    seen: set = set()
    uniq_tickers: list[str] = []
    for t in tickers:
        if t and t not in seen and t not in excluded:
            seen.add(t)
            uniq_tickers.append(t)

    if len(uniq_tickers) < portfolio_size:
        raise ValueError(
            f"Need at least {portfolio_size} unique tickers in the universe (got {len(uniq_tickers)})"
        )

    days = PERIOD_DAYS.get(lookback_period.upper(), 1095)
    end_ts = pd.Timestamp.now().normalize()
    start_ts = end_ts - pd.Timedelta(days=days)

    cache_key = (
        "sampler",
        tuple(uniq_tickers),
        int(portfolio_size),
        int(n_simulations),
        int(top_k),
        lookback_period,
        auto_adjust,
        round(float(risk_free_rate), 6),
        round(float(diversification_weight), 6),
        round(float(max_weight), 6),
        round(float(min_weight), 6),
        optimization,
        int(seed),
        round(float(min_history_coverage), 4),
        end_ts.date().isoformat(),
    )
    cached = SAMPLER_CACHE.get(cache_key)
    if cached is not None:
        return cached

    close = download_close_daily_multi(uniq_tickers, start_ts, end_ts, auto_adjust)
    if close.empty:
        raise ValueError("No price data returned by Yahoo")

    available = [t for t in uniq_tickers if t in close.columns]
    errors: dict[str, str] = {
        t: "Ticker not found in downloaded data"
        for t in uniq_tickers if t not in close.columns
    }
    if len(available) < portfolio_size:
        raise ValueError(
            f"Only {len(available)} tickers have price data, need at least {portfolio_size}"
        )

    # Statistics must be estimated on (most of) the requested window, not annualised from the few
    # months a recently listed ETF has traded: require min_history_coverage of its business days.
    window_days = len(pd.bdate_range(start_ts + pd.Timedelta(days=1), end_ts))
    min_obs = max(60, int(np.ceil(min_history_coverage * window_days)))

    raw = close[available]
    obs_per_ticker = {t: int(raw[t].dropna().shape[0]) for t in available}
    valid_tickers = [t for t in available if obs_per_ticker[t] >= min_obs]
    for t in available:
        if obs_per_ticker[t] < min_obs:
            excluded[t] = (
                f"History too short: {obs_per_ticker[t]} days, {min_obs} required "
                f"({min_history_coverage:.0%} of the {lookback_period} window)"
            )
    if len(valid_tickers) < portfolio_size:
        raise ValueError(
            f"Only {len(valid_tickers)} tickers have at least {min_obs} daily observations "
            f"({min_history_coverage:.0%} of the {lookback_period} window), need {portfolio_size}"
        )

    # Precompute log-returns for the full universe (per-ticker NaNs preserved)
    prices_full = close[valid_tickers]
    log_rets_full = np.log(prices_full / prices_full.shift(1))

    ann_factor = 252.0
    rng = np.random.default_rng(seed)
    n_universe = len(valid_tickers)

    drawn_combos: set = set()
    cloud: list[dict[str, float]] = []
    portfolios: list[dict[str, Any]] = []
    n_failed = 0

    # Hard ceiling on draws to avoid infinite loops if dedup keeps colliding
    max_attempts = max(n_simulations * 5, 100)
    attempts = 0

    while len(cloud) + n_failed < n_simulations and attempts < max_attempts:
        attempts += 1
        idx = rng.choice(n_universe, size=portfolio_size, replace=False)
        idx_key = frozenset(int(i) for i in idx)
        if idx_key in drawn_combos:
            continue
        drawn_combos.add(idx_key)

        sub_tickers = [valid_tickers[i] for i in idx]
        sub_rets = log_rets_full[sub_tickers].dropna(how="any")
        # Common dates can still be fewer than each asset's own (different exchange holidays)
        if len(sub_rets) < min_obs:
            n_failed += 1
            continue

        mu_sub = sub_rets.mean().to_numpy() * ann_factor
        cov_sub = sub_rets.cov().to_numpy() * ann_factor

        w = optimize_subset(mu_sub, cov_sub, float(risk_free_rate), optimization, float(max_weight), float(min_weight))
        if w is None:
            n_failed += 1
            continue

        ret = float(np.dot(w, mu_sub))
        var = float(w @ cov_sub @ w)
        vol = float(np.sqrt(max(var, 0.0)))
        sharpe = ((ret - float(risk_free_rate)) / vol) if vol > 0 else 0.0

        corr_mat = sub_rets.corr().to_numpy()
        avg_corr = avg_off_diag_correlation(corr_mat)
        div_ratio = diversification_ratio(w, cov_sub)

        composite = float(sharpe + float(diversification_weight) * np.log(div_ratio))

        cloud.append({
            "volatility": vol,
            "expected_return": ret,
            "sharpe": sharpe,
            "avg_correlation": avg_corr,
            "diversification_ratio": div_ratio,
            "composite_score": composite,
            "tickers": sub_tickers,
            "weights": [float(x) for x in w.tolist()],
        })
        portfolios.append({
            "tickers": sub_tickers,
            "weights": [float(x) for x in w.tolist()],
            "expected_return": ret,
            "volatility": vol,
            "sharpe": sharpe,
            "avg_correlation": avg_corr,
            "diversification_ratio": div_ratio,
            "composite_score": composite,
            "observations": len(sub_rets),
            "start_date_used": sub_rets.index[0].date().isoformat(),
        })

    if not portfolios:
        raise ValueError("No valid portfolio could be evaluated")

    top_composite = sorted(portfolios, key=lambda p: p["composite_score"], reverse=True)[:top_k]
    top_sharpe = sorted(portfolios, key=lambda p: p["sharpe"], reverse=True)[:top_k]

    out = {
        "universe": valid_tickers,
        "portfolio_size": int(portfolio_size),
        "n_simulations_requested": int(n_simulations),
        "n_simulations_evaluated": len(portfolios),
        "n_simulations_failed": int(n_failed),
        "observations": int(log_rets_full.dropna(how="any").shape[0]),
        "start_date_used": prices_full.dropna(how="all").index[0].date().isoformat(),
        "end_date_used": prices_full.dropna(how="all").index[-1].date().isoformat(),
        "risk_free_rate": float(risk_free_rate),
        "diversification_weight": float(diversification_weight),
        "optimization": optimization,
        "min_history_coverage": float(min_history_coverage),
        "min_observations": int(min_obs),
        "excluded": excluded,
        "top_by_composite": top_composite,
        "top_by_sharpe": top_sharpe,
        "cloud": cloud,
        "errors": errors,
    }
    SAMPLER_CACHE.set(cache_key, out)
    return out
