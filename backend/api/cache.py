"""Thread-safe in-memory TTL cache, bounded by entry count or by estimated memory.

`cachetools.TTLCache` is not thread-safe, and the `if key in cache: return
cache[key]` idiom is a check-then-act race (the entry can expire between the
two calls and raise KeyError). `TTLStore` exposes atomic `get` / `set` guarded
by a lock instead.

Analytics results range from 1 KB to several MB, so a bound on the number of
entries says nothing about memory: caches holding such results are bounded in
megabytes (`max_mb`). The size of an entry is estimated from its pickled size;
measured on real results, the in-memory size of these dict/list/float payloads
is ~4-5x the pickle, hence RAM_PER_PICKLED_BYTE.
"""

import logging
import pickle
import threading
from collections.abc import Hashable
from typing import Any

from cachetools import TTLCache

log = logging.getLogger(__name__)

#: Ratio between the in-memory size of a cached result and its pickled size (measured).
RAM_PER_PICKLED_BYTE = 5


def estimated_size(value: Any) -> int:
    """Estimate the memory footprint of ``value`` in bytes.

    Args:
        value: Any picklable object (typically a dict/list/float analytics result or a
            small DataFrame).

    Returns:
        ``len(pickle.dumps(value)) * RAM_PER_PICKLED_BYTE``. Cheap and good enough to bound
        a cache: it is not an exact ``sys.getsizeof`` of the object graph.
    """
    return len(pickle.dumps(value, protocol=pickle.HIGHEST_PROTOCOL)) * RAM_PER_PICKLED_BYTE


class TTLStore:
    """Thread-safe TTL cache with atomic :meth:`get` / :meth:`set`.

    Exactly one bound must be given:

    * ``maxsize`` caps the number of entries (for small, uniform values such as the
      quote currency of a ticker);
    * ``max_mb`` caps the *estimated* memory, each entry weighing
      :func:`estimated_size` bytes (for analytics results, whose size varies from 1 KB to
      several MB).

    When the bound is reached the least recently used entries are evicted; entries also
    expire ``ttl`` seconds after insertion.

    Args:
        ttl: Time to live of an entry, in seconds.
        maxsize: Maximum number of entries.
        max_mb: Maximum estimated memory, in megabytes.

    Raises:
        ValueError: If both or neither of ``maxsize`` and ``max_mb`` are given.

    Example:
        >>> store = TTLStore(ttl=600, max_mb=8)
        >>> store.set(("perf", "SPY"), {"1Y": 0.12})
        >>> store.get(("perf", "SPY"))
        {'1Y': 0.12}
        >>> store.get("missing") is None
        True
    """

    def __init__(self, ttl: float, maxsize: int | None = None, max_mb: float | None = None) -> None:
        if (maxsize is None) == (max_mb is None):
            raise ValueError("pass exactly one of maxsize (entries) or max_mb (estimated memory)")
        if max_mb is not None:
            self._cache: TTLCache = TTLCache(maxsize=int(max_mb * 1_000_000), ttl=ttl, getsizeof=estimated_size)
        else:
            self._cache = TTLCache(maxsize=maxsize, ttl=ttl)
        self._lock = threading.Lock()

    def get(self, key: Hashable, default: Any = None) -> Any:
        """Return the cached value for ``key``, or ``default`` if absent or expired.

        A single locked lookup: unlike ``if key in cache: return cache[key]``, it cannot
        raise :class:`KeyError` when the entry expires between the two steps.
        """
        with self._lock:
            return self._cache.get(key, default)

    def set(self, key: Hashable, value: Any) -> None:
        """Store ``value`` under ``key``, evicting older entries if needed.

        A value larger than the whole budget of a memory-bounded store is not cached (an
        INFO log is emitted) and no exception is raised: the caller still serves it.
        """
        with self._lock:
            try:
                self._cache[key] = value
            except ValueError:  # a single value larger than the whole budget: serve it, don't cache it
                log.info("result not cached: larger than the cache budget")

    @property
    def currsize(self) -> int:
        """Number of entries, or estimated bytes for a memory-bounded store."""
        with self._lock:
            return int(self._cache.currsize)

    def __len__(self) -> int:
        """Number of live entries."""
        with self._lock:
            return len(self._cache)

    def clear(self) -> None:
        """Remove every entry (used by the tests to isolate cases)."""
        with self._lock:
            self._cache.clear()
