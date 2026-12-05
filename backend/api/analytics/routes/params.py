"""Shared parsing / validation of query-string parameters for the GET endpoints."""

from fastapi import HTTPException


def parse_tickers(raw: str, max_tickers: int) -> list[str]:
    """Split a comma-separated ticker list, rejecting empty or oversized inputs.

    Blanks are stripped and duplicates removed, first occurrence order kept.

    Args:
        raw: Query-string value, e.g. ``"SPY, AAPL,SPY"``.
        max_tickers: Largest accepted number of distinct tickers.

    Returns:
        The tickers, e.g. ``["SPY", "AAPL"]``.

    Raises:
        fastapi.HTTPException: 422 if the list is empty or longer than ``max_tickers``.
    """
    tickers = list(dict.fromkeys(t.strip() for t in raw.split(",") if t.strip()))
    if not tickers:
        raise HTTPException(status_code=422, detail="tickers is required")
    if len(tickers) > max_tickers:
        raise HTTPException(status_code=422, detail=f"At most {max_tickers} tickers per request (got {len(tickers)})")
    return tickers


def check_date_range(start_date: str, end_date: str) -> None:
    """Reject a window whose start is after its end (422).

    Args:
        start_date: Date already normalised by :data:`~backend.api.analytics.schemas.IsoDate`.
        end_date: Same.
    """
    if start_date > end_date:  # ISO-formatted (IsoDate) strings compare chronologically
        raise HTTPException(status_code=422, detail="start_date must be on or before end_date")


def parse_confidence_levels(raw: str, max_levels: int = 10) -> list[float]:
    """Parse ``'0.95,0.99'`` into a list of confidence levels.

    Args:
        raw: Comma-separated numbers.
        max_levels: Largest accepted number of levels.

    Returns:
        The levels as floats, in input order.

    Raises:
        fastapi.HTTPException: 422 if a value is not a number, is not strictly between
            0 and 1, or if there are no / too many values.
    """
    try:
        levels = [float(x) for x in (p.strip() for p in raw.split(",")) if x]
    except ValueError:
        raise HTTPException(status_code=422, detail="confidence_levels must be comma-separated numbers, e.g. 0.95,0.99") from None
    if not levels or len(levels) > max_levels or not all(0 < c < 1 for c in levels):
        raise HTTPException(
            status_code=422, detail=f"confidence_levels must contain 1 to {max_levels} values strictly between 0 and 1"
        )
    return levels
