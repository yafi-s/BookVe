"""Embeddings stored next to the books, so each text is embedded once and not once per request."""
from __future__ import annotations

import asyncio
import hashlib
from functools import lru_cache
from typing import Any, Dict, List, Sequence, Tuple

import numpy as np
from bson.binary import Binary
from pymongo import UpdateOne

from app.recommender.embedder import DIMENSIONS, embedder
from app.recommender.text import document


@lru_cache(maxsize=8192)
def _key(text: str) -> str:
    """Changes when the model or the book's text does, which makes a stored vector stale."""
    return hashlib.sha256(f"{embedder.version}\n{text}".encode()).hexdigest()[:32]


def _texts_and_keys(books: Sequence[Dict[str, Any]]) -> Tuple[List[str], List[str]]:
    texts = [document(book) for book in books]
    return texts, [_key(text) for text in texts]


async def vectors_for(db, books: Sequence[Dict[str, Any]], budget: int) -> np.ndarray:
    """One row per book. At most ``budget`` new texts are embedded; the rest are NaN this time."""
    texts, keys = await asyncio.to_thread(_texts_and_keys, books)
    stored = {
        row["_id"]: row
        async for row in db.book_vectors.find({"_id": {"$in": [book["_id"] for book in books]}})
    }
    matrix = np.full((len(books), DIMENSIONS), np.nan, dtype=np.float32)
    missing: List[int] = []
    for i, book in enumerate(books):
        row = stored.get(book["_id"])
        if row and row["key"] == keys[i]:
            matrix[i] = np.frombuffer(row["vector"], dtype="<f4")
        else:
            missing.append(i)

    missing = missing[:budget]
    if missing:
        fresh = await asyncio.to_thread(embedder.embed, [texts[i] for i in missing])
        matrix[missing] = fresh
        await db.book_vectors.bulk_write(
            [
                UpdateOne(
                    {"_id": books[i]["_id"]},
                    {"$set": {"key": keys[i], "vector": Binary(vector.astype("<f4").tobytes())}},
                    upsert=True,
                )
                for i, vector in zip(missing, fresh, strict=True)
            ],
            ordered=False,
        )
    return matrix
