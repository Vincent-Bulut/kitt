"""Market data access: Yahoo Finance prices, quote currencies and FX conversion.

This is the only module of the analytics package doing network I/O, always through
:mod:`backend.api.yahoo_client`. Every ``download_*`` function returns a DataFrame of
closes indexed by tz-naive dates with one column per ticker; a ticker unknown to Yahoo
is either absent or an all-NaN column, so callers check both.

The variants differ in the window they fetch around the requested dates, because the
first requested date may be a weekend or holiday and the returns need an anchor price
*on or before* it:

=====================================  =========  ========================  ===============
Function                               Interval   Fetched window            Returned window
=====================================  =========  ========================  ===============
:func:`download_prices_close`          daily      start - 10 d → end + 1 d  ≤ end
:func:`download_close_multi`           daily      start - 5 d → end + 1 d   [start, end]
:func:`download_close_multi_interval`  d / w / m  start - 60 d → end + 5 d  ≤ end
:func:`download_close_daily_multi`     daily      start - 60 d → end + 5 d  ≤ end
=====================================  =========  ========================  ===============
"""

import pandas as pd

from backend.api import yahoo_client
from backend.api.analytics.schemas import VolFrequency
from backend.api.cache import TTLStore

#: Yahoo interval code per volatility frequency.
_INTERVAL_MAP = {
    "daily": "1d",
    "weekly": "1wk",
    "monthly": "1mo",
}

#: Quote currency per ticker, kept for a day (it barely ever changes).
CURRENCY_CACHE = TTLStore(ttl=86400, maxsize=5000)

#: Calendar days of each lookback period accepted by the portfolio endpoints.
#: Unknown periods fall back to 3 years (1095 days) in the services.
PERIOD_DAYS = {
    "1M": 30, "3M": 90, "6M": 180,
    "1Y": 365, "2Y": 730, "3Y": 1095,
    "5Y": 1825, "10Y": 3650,
}

def download_prices_close(
    tickers: list[str],
    start_ts: pd.Timestamp,
    end_ts: pd.Timestamp,
    auto_adjust: bool,
) -> pd.DataFrame:
    """Download daily closes for several tickers, with a 10-day buffer before ``start_ts``.

    Args:
        tickers: Yahoo symbols.
        start_ts: First requested date; prices from 10 days earlier are kept so that the
            nearest close on or before it can be found.
        end_ts: Last requested date (inclusive).
        auto_adjust: ``True`` for closes adjusted for splits and dividends (total-return
            series), ``False`` for raw closes.

    Returns:
        Closes indexed by date (≤ ``end_ts``), one column per ticker; empty if Yahoo
        returned nothing.

    Raises:
        ValueError: If the downloaded frame has no ``Close`` field.
    """
    fetch_start = (start_ts - pd.Timedelta(days=10)).date().isoformat()
    fetch_end = (end_ts + pd.Timedelta(days=1)).date().isoformat()

    df = yahoo_client.download(
        tickers=tickers,
        start=fetch_start,
        end=fetch_end,
        interval="1d",
        auto_adjust=auto_adjust,
        progress=False,
        group_by="column",
        threads=True,
    )

    if df is None or df.empty:
        return pd.DataFrame()

    # yfinance multi-tickers: colonnes MultiIndex (Field, Ticker) ou (Ticker, Field) selon versions
    # Extract "Close" robustly whatever the column layout.
    if isinstance(df.columns, pd.MultiIndex):
        # Most common case: level 0 = price field ("Close", "Open"...), level 1 = ticker
        if "Close" in df.columns.get_level_values(0):
            close = df["Close"]
        # Autre cas: niveau 1 = field
        elif "Close" in df.columns.get_level_values(1):
            close = df.xs("Close", axis=1, level=1)
        else:
            raise ValueError("Could not find 'Close' in downloaded data")
    else:
        # Un seul ticker -> colonnes simples
        if "Close" not in df.columns:
            raise ValueError("Could not find 'Close' in downloaded data")
        close = df[["Close"]]
        close.columns = [tickers[0]]

    close = close.dropna(how="all").copy()
    close.index = pd.to_datetime(close.index).tz_localize(None)

    # Trim to the requested window (keep dates <= end_ts)
    close = close.loc[:end_ts]
    return close


def download_close_multi(
    tickers: list[str],
    start_ts: pd.Timestamp,
    end_ts: pd.Timestamp,
    auto_adjust: bool,
) -> pd.DataFrame:
    """Download daily closes for several tickers, trimmed to ``[start_ts, end_ts]``.

    Used by the drawdown analysis, which starts exactly at the first available close of
    the window.

    Args:
        tickers: Yahoo symbols.
        start_ts: First date kept (inclusive).
        end_ts: Last date kept (inclusive).
        auto_adjust: Adjusted (``True``) or raw closes.

    Returns:
        Closes indexed by date, one column per ticker; empty if Yahoo returned nothing.

    Raises:
        ValueError: If the downloaded frame has no ``Close`` field.
    """
    df = yahoo_client.download(
        tickers=tickers,
        start=(start_ts - pd.Timedelta(days=5)).date().isoformat(),
        end=(end_ts + pd.Timedelta(days=1)).date().isoformat(),
        interval="1d",
        auto_adjust=auto_adjust,
        progress=False,
        threads=True,
        group_by="column",
    )
    if df is None or df.empty:
        return pd.DataFrame()

    if isinstance(df.columns, pd.MultiIndex):
        if "Close" in df.columns.get_level_values(0):
            close = df["Close"]
        elif "Close" in df.columns.get_level_values(1):
            close = df.xs("Close", axis=1, level=1)
        else:
            raise ValueError("Could not find 'Close' in yfinance download")
    else:
        if "Close" not in df.columns:
            raise ValueError("Could not find 'Close' in yfinance download")
        close = df[["Close"]]
        close.columns = [tickers[0]]

    close = close.dropna(how="all").copy()
    close.index = pd.to_datetime(close.index).tz_localize(None)
    return close.loc[start_ts:end_ts]


def download_close_multi_interval(
    tickers: list[str],
    start_ts: pd.Timestamp,
    end_ts: pd.Timestamp,
    auto_adjust: bool,
    frequency: VolFrequency,
) -> pd.DataFrame:
    """Download daily, weekly or monthly closes with a 60-day buffer before ``start_ts``.

    The result is deliberately *not* trimmed to ``start_ts``: the anchor price is the last
    close on or before the start date, which for a weekend, a holiday or a weekly / monthly
    bar lies before it.

    Args:
        tickers: Yahoo symbols.
        start_ts: First requested date.
        end_ts: Last requested date (inclusive).
        auto_adjust: Adjusted (``True``) or raw closes.
        frequency: ``"daily"``, ``"weekly"`` or ``"monthly"`` bars.

    Returns:
        Closes indexed by bar date (≤ ``end_ts``), one column per ticker.

    Raises:
        ValueError: If the downloaded frame has no ``Close`` field.
    """
    interval = _INTERVAL_MAP[frequency]

    # buffer before start is key (weekly/monthly anchors + non-trading days)
    fetch_start = (start_ts - pd.Timedelta(days=60)).date().isoformat()
    fetch_end = (end_ts + pd.Timedelta(days=5)).date().isoformat()

    df = yahoo_client.download(
        tickers=tickers,
        start=fetch_start,
        end=fetch_end,
        interval=interval,
        auto_adjust=auto_adjust,
        progress=False,
        threads=True,
        group_by="column",
    )

    if df is None or df.empty:
        return pd.DataFrame()

    # Extract Close robustly (MultiIndex or single)
    if isinstance(df.columns, pd.MultiIndex):
        if "Close" in df.columns.get_level_values(0):
            close = df["Close"]
        elif "Close" in df.columns.get_level_values(1):
            close = df.xs("Close", axis=1, level=1)
        else:
            raise ValueError("Could not find 'Close' in yfinance download")
    else:
        if "Close" not in df.columns:
            raise ValueError("Could not find 'Close' in yfinance download")
        close = df[["Close"]]
        close.columns = [tickers[0]]

    close = close.dropna(how="all").copy()
    close.index = pd.to_datetime(close.index).tz_localize(None)

    close = close.loc[:end_ts]
    return close


def download_close_daily_multi(
    tickers: list[str],
    start_ts: pd.Timestamp,
    end_ts: pd.Timestamp,
    auto_adjust: bool,
) -> pd.DataFrame:
    """Download daily closes with a 60-day buffer before ``start_ts`` (not trimmed to it).

    The workhorse of the risk and portfolio services, and of the FX download in
    :func:`convert_close_to_base`.

    Args:
        tickers: Yahoo symbols (FX pairs such as ``"USDEUR=X"`` included).
        start_ts: First requested date.
        end_ts: Last requested date (inclusive).
        auto_adjust: Adjusted (``True``) or raw closes.

    Returns:
        Closes indexed by date (≤ ``end_ts``), one column per ticker.

    Raises:
        ValueError: If the downloaded frame has no ``Close`` field.
    """
    fetch_start = (start_ts - pd.Timedelta(days=60)).date().isoformat()
    fetch_end = (end_ts + pd.Timedelta(days=5)).date().isoformat()

    df = yahoo_client.download(
        tickers=tickers,
        start=fetch_start,
        end=fetch_end,
        interval="1d",
        auto_adjust=auto_adjust,
        progress=False,
        threads=True,
        group_by="column",
    )

    if df is None or df.empty:
        return pd.DataFrame()

    if isinstance(df.columns, pd.MultiIndex):
        if "Close" in df.columns.get_level_values(0):
            close = df["Close"]
        elif "Close" in df.columns.get_level_values(1):
            close = df.xs("Close", axis=1, level=1)
        else:
            raise ValueError("Could not find 'Close' in yfinance download")
    else:
        if "Close" not in df.columns:
            raise ValueError("Could not find 'Close' in yfinance download")
        close = df[["Close"]]
        close.columns = [tickers[0]]

    close = close.dropna(how="all").copy()
    close.index = pd.to_datetime(close.index).tz_localize(None)

    return close.loc[:end_ts]


#: Minor units used by Yahoo for some listings (LSE in pence, JSE in cents...), mapped
#: to (ISO currency, scale to the major unit).
_MINOR_CURRENCY_UNITS = {"GBp": ("GBP", 0.01), "GBX": ("GBP", 0.01), "ZAc": ("ZAR", 0.01), "ILA": ("ILS", 0.01)}


def _ticker_currency(ticker: str) -> str | None:
    """Quote currency of ``ticker`` (may be a minor unit such as ``'GBp'``), cached for a day."""
    cached = CURRENCY_CACHE.get(ticker)
    if cached is not None:
        return cached
    currency = yahoo_client.quote_currency(ticker)
    if currency:
        CURRENCY_CACHE.set(ticker, currency)
    return currency


def convert_close_to_base(
    close: pd.DataFrame,
    base_currency: str,
    start_ts: pd.Timestamp,
    end_ts: pd.Timestamp,
) -> tuple[pd.DataFrame, dict[str, str], list[str]]:
    """Express every price series of ``close`` in ``base_currency``.

    Minor units are first scaled to their major currency (GBp → GBP x 0.01). Each foreign
    currency ``CCY`` is then converted with the Yahoo pair ``CCY{base}=X`` (units of
    ``base_currency`` per 1 ``CCY``), forward-filled onto the price dates so that FX
    holidays do not create gaps.

    Degrades gracefully: a ticker whose currency is unknown is assumed to be in
    ``base_currency``, and one whose FX pair is missing is left in its own currency; both
    cases add a warning.

    Args:
        close: Closes, one column per ticker.
        base_currency: ISO code of the target currency, e.g. ``"EUR"``.
        start_ts: Start of the window (for the FX download).
        end_ts: End of the window (for the FX download).

    Returns:
        ``(converted, currencies, warnings)``: the converted closes (same shape as
        ``close``), the quote currency of each ticker as reported by Yahoo, and
        human-readable warnings.
    """
    currencies: dict[str, str] = {}
    warnings: list[str] = []
    factors: dict[str, tuple[str, float]] = {}

    for ticker in close.columns:
        quote = _ticker_currency(ticker)
        if not quote:
            warnings.append(f"Currency of {ticker} unknown on Yahoo — assumed {base_currency}")
            quote = base_currency
        currencies[ticker] = quote
        factors[ticker] = _MINOR_CURRENCY_UNITS.get(quote, (quote.upper(), 1.0))

    foreign = sorted({ccy for ccy, _ in factors.values() if ccy != base_currency})
    fx = pd.DataFrame()
    if foreign:
        fx_tickers = [f"{ccy}{base_currency}=X" for ccy in foreign]
        fx = download_close_daily_multi(fx_tickers, start_ts, end_ts, auto_adjust=False)
        fx = fx.reindex(close.index.union(fx.index)).sort_index().ffill().reindex(close.index)

    converted = close.copy()
    for ticker, (ccy, scale) in factors.items():
        series = close[ticker] * scale
        if ccy != base_currency:
            pair = f"{ccy}{base_currency}=X"
            if pair not in fx.columns or fx[pair].dropna().empty:
                warnings.append(f"No {pair} rate on Yahoo — {ticker} left in {ccy}")
            else:
                series = series * fx[pair]
        converted[ticker] = series

    return converted, currencies, warnings
