"""In-memory sliding-window login rate limiter.

Limitations (documented for single-node modular monolith):
- State is stored per Python process using a threading lock and bounded deques;
  it is NOT shared across multiple Uvicorn worker processes or container replicas.
- Keyed by (client_ip, normalized_username) and client_ip. Behind a reverse proxy,
  client_ip resolves from the immediate peer unless trusted proxy headers are configured.
"""

import math
import threading
import time
from collections import defaultdict, deque


class LoginRateLimiter:
    """Thread-safe bounded sliding-window rate limiter for login attempts."""

    def __init__(
        self,
        *,
        max_attempts: int = 5,
        window_seconds: int = 60,
        max_tracked_keys: int = 10_000,
    ) -> None:
        self.max_attempts = max_attempts
        self.window_seconds = window_seconds
        self.max_tracked_keys = max_tracked_keys
        self._lock = threading.Lock()
        self._attempts: dict[str, deque[float]] = defaultdict(deque)

    def _prune(self, key: str, now: float) -> deque[float]:
        bucket = self._attempts[key]
        cutoff = now - self.window_seconds
        while bucket and bucket[0] <= cutoff:
            bucket.popleft()
        return bucket

    def _evict_stale_if_needed(self, now: float, *, incoming_slots: int = 2) -> None:
        max_existing = max(0, self.max_tracked_keys - incoming_slots)
        if len(self._attempts) <= max_existing:
            return
        cutoff = now - self.window_seconds
        stale_keys = [
            k for k, bucket in self._attempts.items() if not bucket or bucket[-1] <= cutoff
        ]
        for k in stale_keys:
            self._attempts.pop(k, None)

        while len(self._attempts) > max_existing:
            oldest_key = next(iter(self._attempts))
            self._attempts.pop(oldest_key, None)

    def check_and_record_attempt(self, *, client_ip: str, username: str) -> tuple[bool, int]:
        """Check whether login attempt is allowed and record timestamp.

        Returns (allowed, retry_after_seconds).
        """
        now = time.monotonic()
        keys = (
            f"ip:{client_ip}",
            f"user_ip:{client_ip}:{username.strip().lower()}",
        )

        with self._lock:
            self._evict_stale_if_needed(now)
            for key in keys:
                bucket = self._prune(key, now)
                if len(bucket) >= self.max_attempts:
                    oldest = bucket[0]
                    retry_after = max(1, math.ceil(self.window_seconds - (now - oldest)))
                    return False, retry_after

            for key in keys:
                self._attempts[key].append(now)

        return True, 0

    def reset_for_pair(self, *, client_ip: str, username: str) -> None:
        """Clear failed-attempt counter for a specific (ip, username) upon successful login."""
        user_key = f"user_ip:{client_ip}:{username.strip().lower()}"
        with self._lock:
            self._attempts.pop(user_key, None)
