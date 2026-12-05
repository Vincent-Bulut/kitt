"""Portfolio diagnostics and construction endpoints."""

import pandas as pd
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from backend.api import model
from backend.api.analytics.instruments import is_leveraged_or_inverse
from backend.api.analytics.schemas import (
    BlackLittermanRequest,
    BlackLittermanResponse,
    CorrelationRequest,
    CorrelationResponse,
    EfficientFrontierRequest,
    EfficientFrontierResponse,
    PCARiskRequest,
    PCARiskResponse,
    PortfolioHealthRequest,
    PortfolioHealthResponse,
    PortfolioRegressionRequest,
    PortfolioRegressionResponse,
    PortfolioSamplerRequest,
    PortfolioSamplerResponse,
)
from backend.api.analytics.services.optimization import (
    BL_CACHE,
    run_black_litterman,
    run_efficient_frontier,
    run_portfolio_sampler,
)
from backend.api.analytics.services.portfolio import (
    run_correlation,
    run_pca_risk,
    run_portfolio_health,
    run_portfolio_regression,
)
from backend.api.database import get_db

router = APIRouter()


@router.post("/yahoo/correlation", response_model=CorrelationResponse)
def yahoo_correlation_post(req: CorrelationRequest):
    """Correlation matrix of daily returns and diversification statistics."""
    try:
        return run_correlation(
            tickers=req.tickers,
            weights=req.weights,
            lookback_period=req.lookback_period,
            auto_adjust=req.auto_adjust,
            return_mode=req.return_mode,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@router.post("/yahoo/portfolio-health", response_model=PortfolioHealthResponse)
def yahoo_portfolio_health_post(req: PortfolioHealthRequest):
    """Return, volatility, Sharpe, Sortino, Calmar, drawdown and daily statistics of a fixed-weight portfolio."""
    try:
        return run_portfolio_health(
            tickers=req.tickers,
            weights=req.weights,
            lookback_period=req.lookback_period,
            auto_adjust=req.auto_adjust,
            risk_free_rate=req.risk_free_rate,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@router.post("/yahoo/efficient-frontier", response_model=EfficientFrontierResponse)
def yahoo_efficient_frontier_post(req: EfficientFrontierRequest):
    """Long-only efficient frontier, minimum-variance and maximum-Sharpe portfolios, and the current portfolio if weights are given."""
    try:
        return run_efficient_frontier(
            tickers=req.tickers,
            weights=req.weights,
            lookback_period=req.lookback_period,
            auto_adjust=req.auto_adjust,
            risk_free_rate=req.risk_free_rate,
            n_points=req.n_points,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@router.post("/yahoo/black-litterman", response_model=BlackLittermanResponse)
def yahoo_black_litterman_post(req: BlackLittermanRequest):
    """Black-Litterman posterior returns from investor views, and the portfolios optimised on them.

    Results are cached for 10 minutes on the full request and the current date.
    """
    cache_key = (
        "bl",
        tuple(req.tickers),
        None if req.prior_weights is None else tuple(round(float(x), 6) for x in req.prior_weights),
        tuple((v.view_type, v.asset, v.asset_other, round(v.value, 6), round(v.confidence, 4)) for v in req.views),
        req.lookback_period,
        req.auto_adjust,
        round(float(req.risk_free_rate), 6),
        round(float(req.risk_aversion), 4),
        round(float(req.tau), 6),
        round(float(req.max_weight), 4),
        round(float(req.min_weight), 4),
        pd.Timestamp.now().normalize().date().isoformat(),
    )
    cached = BL_CACHE.get(cache_key)
    if cached is not None:
        return cached
    try:
        out = run_black_litterman(
            tickers=req.tickers,
            prior_weights=req.prior_weights,
            views=req.views,
            lookback_period=req.lookback_period,
            auto_adjust=req.auto_adjust,
            risk_free_rate=req.risk_free_rate,
            risk_aversion=req.risk_aversion,
            tau=req.tau,
            max_weight=req.max_weight,
            min_weight=req.min_weight,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    BL_CACHE.set(cache_key, out)
    return out


@router.post("/yahoo/portfolio-sampler", response_model=PortfolioSamplerResponse)
def yahoo_portfolio_sampler_post(req: PortfolioSamplerRequest, db: Session = Depends(get_db)):
    """Draw random portfolios from a universe and rank them on Sharpe and on Sharpe + diversification.

    Leveraged and inverse ETFs (detected from their names in the referential) are
    excluded unless ``exclude_leveraged`` is false.
    """
    excluded: dict[str, str] = {}
    if req.exclude_leveraged:
        names = dict(db.query(model.Assets.symbol, model.Assets.name).filter(model.Assets.symbol.in_(req.tickers)))
        excluded = {t: "Leveraged or inverse product" for t in req.tickers if is_leveraged_or_inverse(names.get(t))}
    try:
        return run_portfolio_sampler(
            tickers=req.tickers,
            portfolio_size=req.portfolio_size,
            n_simulations=req.n_simulations,
            top_k=req.top_k,
            lookback_period=req.lookback_period,
            auto_adjust=req.auto_adjust,
            risk_free_rate=req.risk_free_rate,
            diversification_weight=req.diversification_weight,
            max_weight=req.max_weight,
            min_weight=req.min_weight,
            optimization=req.optimization,
            seed=req.seed,
            min_history_coverage=req.min_history_coverage,
            excluded=excluded,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@router.post("/yahoo/pca-risk", response_model=PCARiskResponse)
def yahoo_pca_risk_post(req: PCARiskRequest):
    """PCA risk decomposition: how much of the portfolio variance each principal component carries, and per-asset risk contributions."""
    try:
        return run_pca_risk(
            tickers=req.tickers,
            weights=req.weights,
            lookback_period=req.lookback_period,
            auto_adjust=req.auto_adjust,
            return_mode=req.return_mode,
            matrix_type=req.matrix_type,
            n_components=req.n_components,
            top_loadings=req.top_loadings,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@router.post("/yahoo/portfolio-regression", response_model=PortfolioRegressionResponse)
def yahoo_portfolio_regression_post(req: PortfolioRegressionRequest):
    """Regression of a portfolio on a benchmark in a common currency: beta, alpha, R², tracking error and rolling fit."""
    try:
        return run_portfolio_regression(
            tickers=req.tickers,
            weights=req.weights,
            benchmark=req.benchmark,
            lookback_period=req.lookback_period,
            auto_adjust=req.auto_adjust,
            frequency=req.frequency,
            base_currency=req.base_currency,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
