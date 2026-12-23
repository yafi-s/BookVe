"""TF-IDF similarity: no model, no download, always available.

Terms are hashed to integers so that everything after the first look at a book is numpy.
"""
from __future__ import annotations

import zlib
from functools import lru_cache
from typing import Any, Dict, Sequence, Tuple

import numpy as np

from app.recommender.text import fold, plain_text, themes_of

_STOP = set(
    "a an and are as at be been but by can for from has have he her him his how in into is it its of on one or "
    "out she so than that the their them they this to two up was what when where which who whose will with".split()
)
# Weights before IDF, chosen on the development split. An author or a genre says more about what
# someone reads next than a theme does, and a word in a blurb says least.
_AUTHOR, _GENRE, _THEME, _WORD = 3.0, 2.0, 1.0, 0.5


def _terms(book: Dict[str, Any]) -> Tuple[np.ndarray, np.ndarray]:
    """Hashed terms of a book and their weights."""
    return _terms_of(
        book.get("title") or "",
        book.get("author") or "",
        book.get("description") or "",
        tuple(themes_of({"themes": book.get("themes")})),
        tuple(themes_of({"categories": book.get("categories")})),
    )


@lru_cache(maxsize=8192)  # the same books are ranked again on every request
def _terms_of(
    title: str, author: str, description: str, themes: Tuple[str, ...], genres: Tuple[str, ...]
) -> Tuple[np.ndarray, np.ndarray]:
    words = fold(f"{title} {plain_text(description)}").split()
    terms = {f"word:{w}": _WORD for w in words if w not in _STOP and len(w) > 2}
    terms.update({f"theme:{theme.lower()}": _THEME for theme in themes})
    terms.update({f"genre:{genre.lower()}": _GENRE for genre in genres})
    name = fold(author)
    if name and name != "unknown author":
        terms[f"author:{name}"] = _AUTHOR
    hashes = np.fromiter((zlib.crc32(term.encode()) for term in terms), dtype=np.int64, count=len(terms))
    return hashes, np.fromiter(terms.values(), dtype=np.float32, count=len(terms))


def similarity(shelf: Sequence[Dict[str, Any]], candidates: Sequence[Dict[str, Any]]) -> np.ndarray:
    """Cosine similarity of every shelf book (rows) to every candidate (columns)."""
    bags = [_terms(book) for book in [*shelf, *candidates]]
    if not bags:
        return np.zeros((0, 0), dtype=np.float32)
    total, split = len(bags), len(shelf)
    book = np.repeat(np.arange(total), [len(hashes) for hashes, _ in bags])
    _, term, frequency = np.unique(
        np.concatenate([hashes for hashes, _ in bags]), return_inverse=True, return_counts=True
    )
    # A term in only one book cannot match anything, so it does not count towards the length either.
    idf = np.where(frequency > 1, np.log((1 + total) / (1 + frequency)) + 1, 0)
    weight = np.concatenate([weights for _, weights in bags]) * idf[term]
    norms = np.sqrt(np.bincount(book, weight**2, minlength=total))
    weight = weight / np.where(norms > 0, norms, 1)[book]

    # Only terms on the shelf can score, which keeps the dense matrices small.
    on_shelf = book < split
    used, column = np.unique(term[on_shelf], return_inverse=True)
    left = np.zeros((split, len(used)), dtype=np.float32)
    left[book[on_shelf], column] = weight[on_shelf]
    lookup = np.full(len(frequency), -1)
    lookup[used] = np.arange(len(used))
    keep = ~on_shelf & (lookup[term] >= 0)
    right = np.zeros((len(used), total - split), dtype=np.float32)
    right[lookup[term[keep]], book[keep] - split] = weight[keep]
    return left @ right
