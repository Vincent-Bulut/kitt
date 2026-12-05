"""Small helpers shared by the analytics routes and services."""

import pandas as pd


def convert_to_timestamp(dte_ref):
    """Normalise a date-like value to a midnight :class:`pandas.Timestamp`.

    Args:
        dte_ref: Anything :class:`pandas.Timestamp` accepts (``"2024-01-31"``,
            :class:`datetime.date`, :class:`datetime.datetime`...), or ``None``.

    Returns:
        The timestamp truncated to midnight (time component dropped), or ``None``
        when ``dte_ref`` is ``None``.

    Example:
        >>> convert_to_timestamp("2024-01-31T15:42")
        Timestamp('2024-01-31 00:00:00')
    """
    if dte_ref is None:
        return None
    return pd.Timestamp(dte_ref).normalize()
