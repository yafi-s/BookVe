"""Optional reranking by an LLM.

The model sees books the local ranker already picked and may only reorder them. Its answer
is a list of ids, checked against that set, so it cannot introduce a book or any prose.
Every failure returns None and the caller keeps the local order.
"""
from __future__ import annotations

import asyncio
import json
import logging
import time
from typing import Any, Awaitable, Callable, Dict, List, Optional, Sequence

from app.config import settings
from app.core.http import get_client

logger = logging.getLogger(__name__)

COOLDOWN_SEC = 300

SYSTEM = (
    "You order book recommendations for one reader. You get the reader's shelf and a list of candidates, as JSON "
    "data. Rank the candidates from best to worst fit for this reader, valuing variety among the first six. "
    'Reply with JSON only: {"ids": [candidate ids, best first]}. Use only ids from the list.'
)
SCHEMA = {
    "type": "object",
    "properties": {"ids": {"type": "array", "items": {"type": "string"}}},
    "required": ["ids"],
    "additionalProperties": False,
}


async def _openai(prompt: str) -> str:
    response = await get_client().post(
        "https://api.openai.com/v1/chat/completions",
        headers={"Authorization": f"Bearer {settings.OPENAI_API_KEY}"},
        json={
            "model": settings.OPENAI_MODEL,
            "messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": prompt}],
            "response_format": {"type": "json_object"},
        },
    )
    response.raise_for_status()
    return response.json()["choices"][0]["message"]["content"]


async def _gemini(prompt: str) -> str:
    model = settings.GEMINI_MODEL.removeprefix("models/")
    response = await get_client().post(
        f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
        headers={"x-goog-api-key": settings.GEMINI_API_KEY or ""},
        json={
            "systemInstruction": {"parts": [{"text": SYSTEM}]},
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {"responseMimeType": "application/json"},
        },
    )
    response.raise_for_status()
    return response.json()["candidates"][0]["content"]["parts"][0]["text"]


async def _ollama(prompt: str) -> str:
    response = await get_client().post(
        f"{settings.OLLAMA_BASE_URL}/api/chat",
        json={
            "model": settings.OLLAMA_MODEL,
            "messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": prompt}],
            "format": SCHEMA,
            "stream": False,
        },
    )
    response.raise_for_status()
    return response.json()["message"]["content"]


async def _anthropic(prompt: str) -> str:
    from anthropic import AsyncAnthropic  # optional: requirements-anthropic.txt

    async with AsyncAnthropic(
        api_key=settings.ANTHROPIC_API_KEY, timeout=settings.LLM_TIMEOUT_SEC, max_retries=0
    ) as client:
        response = await client.messages.create(
            model=settings.ANTHROPIC_MODEL,
            max_tokens=2048,
            system=SYSTEM,
            messages=[{"role": "user", "content": prompt}],
            output_config={"effort": "low", "format": {"type": "json_schema", "schema": SCHEMA}},
        )
    if response.stop_reason != "end_turn":
        raise ValueError(f"no usable output: {response.stop_reason}")
    return next(block.text for block in reversed(response.content) if block.type == "text")


def _provider() -> Optional[Callable[[str], Awaitable[str]]]:
    name = settings.LLM_PROVIDER.lower().strip()
    if name == "openai" and settings.OPENAI_API_KEY:
        return _openai
    if name == "gemini" and settings.GEMINI_API_KEY:
        return _gemini
    if name == "anthropic" and settings.ANTHROPIC_API_KEY:
        return _anthropic
    if name == "ollama":
        return _ollama
    return None


class Reranker:
    def __init__(self) -> None:
        self._down_until = 0.0

    @property
    def enabled(self) -> bool:
        return _provider() is not None and time.monotonic() >= self._down_until

    async def order(self, shelf: Sequence[Dict[str, Any]], books: Sequence[Dict[str, Any]]) -> Optional[List[str]]:
        """Ids of ``books`` in the model's order (ids it left out follow), or None on any failure."""
        call = _provider()
        if call is None or not self.enabled:
            return None
        prompt = json.dumps(
            {
                "shelf": [
                    {"title": b.get("title"), "author": b.get("author"), "status": b.get("status")} for b in shelf[:30]
                ],
                "candidates": [
                    {
                        "id": b["_id"],
                        "title": b.get("title"),
                        "author": b.get("author"),
                        "genres": (b.get("categories") or [])[:5],
                        "description": (b.get("description") or "")[:240],
                    }
                    for b in books
                ],
            },
            ensure_ascii=False,
        )
        try:
            reply = await asyncio.wait_for(call(prompt), timeout=settings.LLM_TIMEOUT_SEC)
            known = [b["_id"] for b in books]
            ids = [i for i in dict.fromkeys(json.loads(reply)["ids"]) if i in known]
            if not ids:
                raise ValueError("no known ids in the reply")
            return ids + [i for i in known if i not in ids]
        except Exception as exc:
            # A dead key or provider must not cost every later request a timeout.
            self._down_until = time.monotonic() + COOLDOWN_SEC
            logger.warning("LLM rerank skipped for %ss: %s: %s", COOLDOWN_SEC, type(exc).__name__, exc)
            return None


reranker = Reranker()
