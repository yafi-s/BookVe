"""Fakes for everything outside the process except MongoDB.

They replace the HTTP transport, so the real client code (URLs, headers, status handling,
parsing) runs in every test.
"""
from __future__ import annotations

import asyncio
import json
import zlib
from typing import Any, Callable, Dict, List, Optional

import httpx
import numpy as np


def google_volume(
    isbn: Optional[str],
    title: str,
    author: str = "Some Author",
    pages: int = 300,
    categories: Optional[List[str]] = None,
    cover: bool = True,
    volume_id: str = "vol",
    description: str = "A book.",
) -> Dict[str, Any]:
    info: Dict[str, Any] = {
        "title": title,
        "authors": [author],
        "pageCount": pages,
        "categories": categories or [],
        "description": description,
        "publishedDate": "1965-08-01",
    }
    if isbn:
        info["industryIdentifiers"] = [{"type": "ISBN_13", "identifier": isbn}]
    if cover:
        info["imageLinks"] = {"thumbnail": f"http://covers.test/{isbn or volume_id}.jpg"}
    return {"id": volume_id, "volumeInfo": info}


def anilist_novel(novel_id: int, title: str, author: str = "Mangaka", chapters: int = 100) -> Dict[str, Any]:
    return {
        "id": novel_id,
        "title": {"english": title, "romaji": None, "native": None},
        "coverImage": {"large": f"https://covers.test/anilist_{novel_id}.jpg"},
        "description": "A light novel.",
        "chapters": chapters,
        "volumes": None,
        "status": "FINISHED",
        "startDate": {"year": 2015, "month": 4, "day": 1},
        "staff": {"edges": [{"role": "Story", "node": {"name": {"full": author}}}]},
        "genres": ["Fantasy"],
        "averageScore": 81,
        "countryOfOrigin": "JP",
    }


class FakeUpstream:
    """Google Books, AniList and the LLM providers.

    A reply is a payload, an Exception to raise, an int status, or a callable given the query.
    """

    def __init__(self) -> None:
        self.calls: List[Dict[str, Any]] = []
        self.delay = 0.0
        self.google: Any = []
        self.anilist: Any = []
        self.llm: Any = 503

    def count(self, *kinds: str) -> int:
        return sum(1 for call in self.calls if call["kind"] in kinds)

    async def handle(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content) if request.content else {}
        host, path = request.url.host, request.url.path
        wrap: Callable[[Any], Any]
        if host == "www.googleapis.com":
            kind, reply = "google", self.google
            by_id = path.removeprefix("/books/v1/volumes").strip("/")
            query: Any = by_id or request.url.params["q"]
            wrap = (lambda v: v[0]) if by_id else (lambda v: {"items": v} if v else {"totalItems": 0})
        elif host == "graphql.anilist.co":
            kind, reply, query = "anilist", self.anilist, body["variables"]["search"]
            wrap = lambda v: {"data": {"Page": {"media": v}}}  # noqa: E731
        elif host == "api.openai.com":
            kind, reply, query = "openai", self.llm, body["messages"][-1]["content"]
            wrap = lambda v: {"choices": [{"message": {"content": v}}]}  # noqa: E731
        elif host == "generativelanguage.googleapis.com":
            kind, reply, query = "gemini", self.llm, body["contents"][0]["parts"][0]["text"]
            wrap = lambda v: {"candidates": [{"content": {"parts": [{"text": v}]}}]}  # noqa: E731
        elif host == "ollama.test":
            kind, reply, query = "ollama", self.llm, body["messages"][-1]["content"]
            wrap = lambda v: {"message": {"content": v}}  # noqa: E731
        else:
            raise AssertionError(f"a test tried to reach {host}")

        self.calls.append({"kind": kind, "query": query, "url": str(request.url), "headers": dict(request.headers)})
        if self.delay:
            await asyncio.sleep(self.delay)
        if callable(reply):
            reply = reply(query)
        if isinstance(reply, Exception):
            raise reply
        if isinstance(reply, int):
            return httpx.Response(reply, json={"error": "fake outage"}, request=request)
        return httpx.Response(200, json=wrap(reply), request=request)


class FakeEmbedder:
    """Deterministic bag-of-words vectors with the same interface as the real model."""

    version = "fake@1"

    def __init__(self) -> None:
        self.ready = True
        self.texts: List[str] = []
        self.error: Optional[Exception] = None

    def load(self) -> bool:
        return self.ready

    def embed(self, texts) -> np.ndarray:
        if self.error:
            raise self.error
        self.texts.extend(texts)
        matrix = np.zeros((len(texts), 384), dtype=np.float32)
        for row, text in enumerate(texts):
            for word in text.lower().split():
                matrix[row, zlib.crc32(word.strip(".,").encode()) % 384] += 1
        return matrix / np.linalg.norm(matrix, axis=1, keepdims=True)
