import threading
import time
from collections import deque
from abc import ABC, abstractmethod
from fastapi import HTTPException, status
from app.core.config import settings


class BaseRateLimiter(ABC):
    @abstractmethod
    def is_rate_limited(self, key: str, limit: int, window_seconds: int) -> tuple[bool, int]:
        """
        Check if an operation for key exceeds limit in window_seconds.
        Returns (is_limited: bool, retry_after_seconds: int).
        """
        pass

    @abstractmethod
    def reset(self, key: str | None = None) -> None:
        """Clear rate limit counters (useful for tests)."""
        pass


class InMemorySlidingWindowRateLimiter(BaseRateLimiter):
    """
    Thread-safe in-memory sliding-window log rate limiter.
    Maintains exact timestamps of requests within the sliding window.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._history: dict[str, deque[float]] = {}

    def is_rate_limited(self, key: str, limit: int, window_seconds: int) -> tuple[bool, int]:
        now = time.monotonic()
        window_start = now - window_seconds

        with self._lock:
            if key not in self._history:
                self._history[key] = deque()

            queue = self._history[key]

            # Evict timestamps older than the sliding window
            while queue and queue[0] <= window_start:
                queue.popleft()

            # Check if limit exceeded
            if len(queue) >= limit:
                # Retry after time needed for the oldest entry to expire
                oldest = queue[0]
                retry_after = max(1, int(oldest + window_seconds - now))
                return True, retry_after

            # Record current attempt
            queue.append(now)
            return False, 0

    def reset(self, key: str | None = None) -> None:
        with self._lock:
            if key is not None:
                self._history.pop(key, None)
            else:
                self._history.clear()


# Default singleton instance
limiter: BaseRateLimiter = InMemorySlidingWindowRateLimiter()


def check_rate_limit(
    key: str,
    limit: int,
    window_seconds: int,
    error_message: str = "Too many requests. Please try again later.",
) -> None:
    """Enforce rate limit. Raises HTTP 429 if limit is exceeded."""
    if not settings.RATE_LIMIT_ENABLED:
        return

    is_limited, retry_after = limiter.is_rate_limited(key, limit, window_seconds)
    if is_limited:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=error_message,
            headers={"Retry-After": str(retry_after)},
        )
