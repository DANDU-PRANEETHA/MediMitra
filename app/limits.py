"""Tiny in-memory rate limiter (per client IP and bucket). Protects the paid voice/AI APIs on a public link.

It is per process: enough for one server or a demo tunnel. Behind several instances use a shared store.
"""
import time
from collections import defaultdict, deque

# bucket -> (max requests, window seconds)
LIMITS: dict[str, tuple[int, int]] = {
    "turn": (60, 600),
    "session": (30, 600),
    "doctors": (40, 600),
    "summary": (20, 600),
    "tts": (20, 600),
    "recovery": (10, 3600),
    "locate": (30, 600),  # each call may hit OpenStreetMap / Google geocoding
    "consent": (20, 600),  # each new browser identity writes one row
    "recover": (5, 600),  # slows guessing; codes carry ~103 bits so guessing is infeasible anyway
}


class RateLimiter:
    def __init__(self, limits: dict[str, tuple[int, int]] | None = None) -> None:
        self.limits = limits or LIMITS
        self.hits: dict[tuple[str, str], deque[float]] = defaultdict(deque)

    def allow(self, bucket: str, client: str) -> bool:
        if bucket not in self.limits:
            return True
        cap, window = self.limits[bucket]
        q = self.hits[(bucket, client)]
        t = time.monotonic()
        while q and t - q[0] > window:
            q.popleft()
        if len(q) >= cap:
            return False
        q.append(t)
        if len(self.hits) > 10000:  # keep memory bounded
            self.hits = defaultdict(deque, {k: v for k, v in self.hits.items() if v})
        return True
