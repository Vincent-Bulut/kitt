"""Use cases of the analytics API.

Each ``run_*`` function validates its inputs, downloads prices through
:mod:`~backend.api.analytics.market_data`, calls the pure functions of
:mod:`~backend.api.analytics.quant` and caches the result for 10 minutes in a
memory-bounded :class:`~backend.api.cache.TTLStore`. Cache keys include every parameter
and, for lookback-based endpoints, today's date (the window ends today).

Per-ticker failures are collected in an ``errors`` dict instead of failing the whole
request; request-level problems raise :class:`ValueError`, turned into a 400 by the routes.
"""
