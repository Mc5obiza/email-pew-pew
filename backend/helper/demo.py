"""Rules for the public demo: Gmail is off and AI use is limited.

Set DEMO_MODE=true on a public deployment. Without it, nothing here restricts the app.
"""

import os
import threading
import time
from collections import deque
from typing import Deque, Tuple

from fastapi import HTTPException, Request


HOUR = 60 * 60
DAY = 24 * HOUR
MAX_BULK_ROWS = 10


def is_demo() -> bool:
    return os.getenv("DEMO_MODE", "").strip().lower() == "true"


def require_gmail_enabled() -> None:
    if is_demo():
        raise HTTPException(status_code=403, detail="Gmail is switched off in this demo.")


def _visitor(request: Request) -> str:
    """Identify a visitor by address.

    Behind a proxy every request comes from the proxy, so CLIENT_IP_HEADER names the
    header it sets. Never use X-Forwarded-For here: visitors can put any address in it.
    """
    header = os.getenv("CLIENT_IP_HEADER", "").strip()
    address = request.headers.get(header) if header else None
    return address or (request.client.host if request.client else "unknown")


class AiQuota:
    """Count AI actions per visitor and in total. One action is one draft or one check."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._used: Deque[Tuple[float, str, int]] = deque()

    def charge(self, request: Request, actions: int = 1) -> None:
        if not is_demo() or actions < 1:
            return
        per_visitor = int(os.getenv("DEMO_ACTIONS_PER_HOUR", "30"))
        per_day = int(os.getenv("DEMO_ACTIONS_PER_DAY", "300"))
        visitor = _visitor(request)
        now = time.monotonic()
        with self._lock:
            while self._used and now - self._used[0][0] >= DAY:
                self._used.popleft()
            total = sum(count for _, _, count in self._used)
            recent = sum(
                count
                for used_at, who, count in self._used
                if who == visitor and now - used_at < HOUR
            )
            if total + actions > per_day:
                raise HTTPException(
                    status_code=429,
                    detail="The demo has reached its daily AI limit. Try again tomorrow.",
                )
            if recent + actions > per_visitor:
                raise HTTPException(
                    status_code=429,
                    detail="You have reached the demo's hourly AI limit. Try again later.",
                )
            self._used.append((now, visitor, actions))


quota = AiQuota()
