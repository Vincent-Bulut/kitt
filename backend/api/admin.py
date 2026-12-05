"""Portfolio CRUD endpoints (``/admin``)."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from backend.api import model, schema
from backend.api.database import CONCURRENT_CHANGE_DETAIL, commit_or_conflict, get_db

router = APIRouter(prefix="/admin", tags=["ADMIN"])


def _get_portfolio_or_404(db: Session, portfolio_id: int) -> model.Portfolio:
    """Load a portfolio by id or raise a 404."""
    portfolio = db.get(model.Portfolio, portfolio_id)
    if portfolio is None:
        raise HTTPException(status_code=404, detail="Portfolio not found.")
    return portfolio


def _check_version(portfolio: model.Portfolio, expected: int | None) -> None:
    """Raise a 409 if the client's ``expected`` version is not the stored one (``None``: no check)."""
    if expected is not None and portfolio.version != expected:
        raise HTTPException(status_code=409, detail=CONCURRENT_CHANGE_DETAIL)


@router.post("/portfolio", response_model=schema.PortfolioRead, status_code=201)
def create_portfolio(portfolio: schema.Portfolio, db: Session = Depends(get_db)):
    """Create a portfolio. Its name must be unique (409 otherwise)."""
    new_portfolio = model.Portfolio(**portfolio.model_dump())
    db.add(new_portfolio)
    commit_or_conflict(db)
    db.refresh(new_portfolio)
    return new_portfolio


@router.put("/portfolio/{portfolio_id}", response_model=schema.PortfolioRead)
def update_portfolio(portfolio_id: int, updated_portfolio: schema.PortfolioUpdate, db: Session = Depends(get_db)):
    """Replace every field of a portfolio (full update, not a patch).

    ``version`` must be the one returned when the portfolio was read: if another request
    changed the portfolio since, the update is refused with a 409 instead of overwriting
    that change (optimistic locking). The response carries the new version.
    """
    portfolio = _get_portfolio_or_404(db, portfolio_id)
    _check_version(portfolio, updated_portfolio.version)
    for field, value in updated_portfolio.model_dump(exclude={"version"}).items():
        setattr(portfolio, field, value)
    commit_or_conflict(db)  # the UPDATE also checks the version, against changes made since our read
    db.refresh(portfolio)
    return portfolio


@router.delete("/portfolio/{portfolio_id}")
def delete_portfolio(
    portfolio_id: int,
    version: Annotated[
        int | None, Query(description="Delete only if the portfolio is still at this version (409 otherwise).")
    ] = None,
    db: Session = Depends(get_db),
):
    """Delete a portfolio together with its transactions and positions.

    Pass ``version`` to make sure the portfolio has not been changed since it was read.
    """
    portfolio = _get_portfolio_or_404(db, portfolio_id)
    _check_version(portfolio, version)
    db.delete(portfolio)
    commit_or_conflict(db)
    return {"message": "Portfolio deleted"}


@router.get("/portfolio/{portfolio_id}", response_model=schema.PortfolioRead)
def get_portfolio(portfolio_id: int, db: Session = Depends(get_db)):
    """Return one portfolio."""
    return _get_portfolio_or_404(db, portfolio_id)


@router.get("/portfolios", response_model=list[schema.PortfolioRead])
def get_all_portfolios(db: Session = Depends(get_db)):
    """List every portfolio, ordered by id."""
    return db.query(model.Portfolio).order_by(model.Portfolio.id).all()
