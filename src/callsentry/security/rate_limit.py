"""Thread-safe / async-safe token bucket rate limiter."""

import threading
import time
from dataclasses import dataclass
from typing import Dict, Tuple


@dataclass
class _Bucket:
    tokens: float
    last_refill: float


class TokenBucketRateLimiter:
    """In-memory per-key token bucket rate limiter with automatic stale eviction."""

    def __init__(self, requests_per_minute: int, burst: int) -> None:
        self.rate_per_sec = max(requests_per_minute, 1) / 60.0
        self.capacity = float(max(burst, 1))
        self._buckets: Dict[str, _Bucket] = {}
        self._lock = threading.Lock()

    def allow(self, key: str, cost: float = 1.0) -> Tuple[bool, float]:
        """Consume `cost` tokens for `key`. Returns (allowed, retry_after_seconds)."""
        now = time.monotonic()
        with self._lock:
            if len(self._buckets) > 10000:
                cutoff = now - 300.0
                stale = [k for k, b in self._buckets.items() if b.last_refill < cutoff]
                for k in stale[:2000]:
                    del self._buckets[k]

            bucket = self._buckets.get(key)
            if bucket is None:
                bucket = _Bucket(tokens=self.capacity, last_refill=now)
                self._buckets[key] = bucket
            else:
                elapsed = max(0.0, now - bucket.last_refill)
                bucket.tokens = min(self.capacity, bucket.tokens + elapsed * self.rate_per_sec)
                bucket.last_refill = now

            if bucket.tokens >= cost:
                bucket.tokens -= cost
                return True, 0.0

            deficit = cost - bucket.tokens
            retry_after = deficit / self.rate_per_sec
            return False, round(retry_after, 3)
