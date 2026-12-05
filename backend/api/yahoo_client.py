"""Thread-safe access to yfinance.

FastAPI runs the (synchronous) endpoints in a thread pool, so several requests
can call yfinance at the same time. yfinance is not thread-safe: `yf.download`
collects its results in a module-level dict (`yfinance.shared._DFS`) that every
call resets, and `Ticker.history` writes to the same dict on errors. Concurrent
calls therefore receive each other's tickers or price series, silently.

Every yfinance network call in the application must go through this module,
which serialises them behind a single lock. Results are cached upstream
(10-minute TTL), so the throughput cost is small.
"""

import threading
from typing import Any

import pandas as pd
import yfinance as yf

#: Serialises every yfinance call of the process (re-entrant for nested helpers).
_YF_LOCK = threading.RLock()

#: Timeout per HTTP call to Yahoo, in seconds. Calls are serialised, so a hanging call
#: must not hold the lock indefinitely.
TIMEOUT_SECONDS = 15


def download(**kwargs: Any) -> pd.DataFrame | None:
    """Thread-safe :func:`yfinance.download`.

    Args:
        **kwargs: Forwarded unchanged to ``yf.download`` (``tickers``, ``start``, ``end``,
            ``interval``, ``auto_adjust``, ``group_by``...). ``timeout`` defaults to
            :data:`TIMEOUT_SECONDS`.

    Returns:
        A copy of the downloaded frame, detached from yfinance's shared state, or ``None``
        if yfinance returned nothing. Unknown tickers yield all-NaN columns, not errors.
    """
    kwargs.setdefault("timeout", TIMEOUT_SECONDS)
    with _YF_LOCK:
        df = yf.download(**kwargs)
        # Detach the result from yfinance's shared state before releasing the lock
        return None if df is None else df.copy()


def history(ticker: str, **kwargs: Any) -> pd.DataFrame:
    """Thread-safe ``yf.Ticker(ticker).history(...)``.

    Args:
        ticker: Yahoo symbol, e.g. ``"SPY"`` or ``"CW8.PA"``.
        **kwargs: Forwarded to ``Ticker.history`` (``period``, ``start``, ``end``,
            ``interval``, ``auto_adjust``...). ``timeout`` defaults to :data:`TIMEOUT_SECONDS`.

    Returns:
        A copy of the OHLCV history (empty frame for an unknown ticker).
    """
    kwargs.setdefault("timeout", TIMEOUT_SECONDS)
    with _YF_LOCK:
        return yf.Ticker(ticker).history(**kwargs).copy()


def quote_currency(ticker: str) -> str | None:
    """Quote currency reported by Yahoo for ``ticker``.

    Args:
        ticker: Yahoo symbol.

    Returns:
        The ISO code as Yahoo reports it, which may be a minor unit such as ``"GBp"``
        (pence) or ``"ZAc"``; ``None`` if Yahoo does not know the ticker or the call fails.
        Callers should cache the result (see :data:`backend.api.analytics.market_data.CURRENCY_CACHE`).
    """
    with _YF_LOCK:
        try:
            return yf.Ticker(ticker).fast_info["currency"]
        except Exception:
            return None
