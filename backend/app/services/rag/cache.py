"""Small in-process TTL cache. Single-process only; swap for Redis when we run several workers."""
import time
from collections import OrderedDict
from typing import Any


class TTLCache:
    def __init__(self, max_items: int = 2000, ttl: float = 3600):
        self.max_items, self.ttl = max_items, ttl
        self._d: OrderedDict[str, tuple[float, Any]] = OrderedDict()

    def get(self, key: str):
        item = self._d.get(key)
        if not item:
            return None
        if item[0] < time.monotonic():
            del self._d[key]
            return None
        self._d.move_to_end(key)
        return item[1]

    def set(self, key: str, value: Any) -> None:
        self._d[key] = (time.monotonic() + self.ttl, value)
        self._d.move_to_end(key)
        while len(self._d) > self.max_items:
            self._d.popitem(last=False)

    def clear(self) -> None:
        self._d.clear()


query_embedding_cache = TTLCache(max_items=5000, ttl=24 * 3600)
retrieval_cache = TTLCache(max_items=2000, ttl=600)
