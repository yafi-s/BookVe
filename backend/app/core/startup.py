"""Start-up that can be tried again.

A container that cannot reach its database should stop, and be restarted. On Vercel there is nothing to
restart it and nobody watching, so there the app stays up, says what is wrong, and tries again.
"""
from __future__ import annotations

import asyncio
import logging
import time
from typing import Awaitable, Callable, Optional

from fastapi import Request
from fastapi.responses import JSONResponse
from pymongo.errors import OperationFailure, PyMongoError

from app.config import LOCAL_MONGODB, settings

logger = logging.getLogger(__name__)

RETRY_AFTER_SEC = 15


def explain(exc: PyMongoError) -> str:
    """What to do about it. Never the message of the error itself, which can hold the address."""
    if isinstance(exc, OperationFailure):
        return "The database refused the connection. Check the user and password in MONGODB_URI."
    return (
        f"The database did not answer ({type(exc).__name__}). In Atlas, Network Access has to allow 0.0.0.0/0, "
        "because Vercel has no fixed addresses, and the cluster must not be paused."
    )


class Startup:
    def __init__(self) -> None:
        self.problem: Optional[str] = None
        self._start: Optional[Callable[[], Awaitable[None]]] = None
        self._tried = 0.0
        self._lock = asyncio.Lock()

    async def run(self, start: Callable[[], Awaitable[None]]) -> None:
        self._start = start
        await self._attempt()

    async def retry(self) -> Optional[str]:
        """The problem, if there still is one."""
        if self.problem:
            async with self._lock:
                if self.problem and time.monotonic() - self._tried >= RETRY_AFTER_SEC:
                    await self._attempt()
        return self.problem

    async def _attempt(self) -> None:
        self._tried = time.monotonic()
        if settings.MONGODB_URL == LOCAL_MONGODB:
            self.problem = "MONGODB_URI is not set. Connect the database to this Vercel project, then redeploy it."
        else:
            try:
                await self._start()  # type: ignore[misc]
                self.problem = None
            except PyMongoError as exc:
                self.problem = explain(exc)
        if self.problem:
            logger.error("Not started: %s", self.problem)


startup = Startup()


async def require_start(request: Request, call_next):
    if request.url.path.startswith(settings.API_V1_STR) and (problem := await startup.retry()):
        return JSONResponse({"detail": problem}, 503, {"Retry-After": str(RETRY_AFTER_SEC)})
    return await call_next(request)
