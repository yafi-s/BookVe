"""A limit on how fast one address may call the API.

Counts are kept in memory, per process. That is not exact when several run at once, but it costs no
database call, and what it guards against is one caller using up the Google Books quota or the database.
"""
from __future__ import annotations

import math
import time
from collections import OrderedDict
from typing import Optional, Tuple

from fastapi import Request
from fastapi.responses import JSONResponse

from app.config import settings

WINDOW = 60.0
ADDRESSES = 10_000  # remembered at most, so that many callers cannot fill the memory


class Limiter:
    def __init__(self) -> None:
        self._seen: OrderedDict[Tuple[str, str], Tuple[float, int]] = OrderedDict()

    def wait(self, kind: str, address: str, allowed: int) -> Optional[int]:
        """Count one call. Returns the seconds to wait if it is one too many."""
        now, key = time.monotonic(), (kind, address)
        started, count = self._seen.pop(key, (now, 0))
        if now - started >= WINDOW:
            started, count = now, 0
        self._seen[key] = (started, count + 1)
        if len(self._seen) > ADDRESSES:
            self._seen.popitem(last=False)
        return math.ceil(started + WINDOW - now) if count >= allowed else None

    def clear(self) -> None:
        self._seen.clear()


limiter = Limiter()


def address_of(request: Request) -> str:
    # Anyone can send this header, so it is only believed where the platform overwrites it.
    if settings.SERVERLESS and (forwarded := request.headers.get("x-forwarded-for")):
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


async def rate_limit(request: Request, call_next):
    path = request.url.path
    if path.startswith(settings.API_V1_STR):
        address = address_of(request)
        wait = limiter.wait("all", address, settings.RATE_LIMIT_PER_MINUTE)
        if wait is None and path.startswith(f"{settings.API_V1_STR}/books/search"):
            wait = limiter.wait("search", address, settings.RATE_LIMIT_SEARCH_PER_MINUTE)
        if wait is not None:
            return JSONResponse(
                {"detail": f"Too many requests. Try again in {wait} seconds."}, 429, {"Retry-After": str(wait)}
            )
    return await call_next(request)
