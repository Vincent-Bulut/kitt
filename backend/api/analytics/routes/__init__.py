"""HTTP layer: thin FastAPI routers delegating to the services.

The three routers are aggregated under ``/analytics`` in :mod:`backend.api.analytics`.
Service :class:`ValueError` exceptions become 400 responses with their message (they are
business errors raised on purpose, safe to show).
"""
