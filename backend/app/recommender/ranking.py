"""Ranking, diversity and explanations. Pure functions over dicts and arrays: no I/O.

A book is scored by how unusually close it is to the shelf, compared with the rest of the
pool, plus a small prior for how widely liked it is. The constants below were chosen on
the development split of the offline evaluation (see evals/README.md).
"""
from __future__ import annotations

import math
from collections import Counter
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Sequence

import numpy as np

from app.recommender.text import fold, themes_of, work_key

Book = Dict[str, Any]

STATUS_WEIGHT = {"Completed": 1.0, "Reading": 0.8, "To Read": 0.5}
SEMANTIC_WEIGHT = 0.5  # the rest goes to lexical similarity
PRIOR_WEIGHT = 0.5
DIVERSITY = 0.3
MAX_PER_AUTHOR = 2
RERANK_POOL = 60


@dataclass
class Pick:
    book: Book
    because_of: List[Book] = field(default_factory=list)
    shared_themes: List[str] = field(default_factory=list)
    why: str = ""


def eligible(shelf: Sequence[Book], candidates: Sequence[Book]) -> List[Book]:
    """Drop owned works in any edition, repeated editions, and the wrong medium."""
    owned_ids = {book["_id"] for book in shelf}
    owned_works = {work_key(book) for book in shelf}
    media = {bool(book.get("is_webnovel")) for book in shelf}

    best: Dict[tuple, Book] = {}
    for book in candidates:
        key = work_key(book)
        if not key[0] or book["_id"] in owned_ids or key in owned_works:
            continue
        if len(media) == 1 and bool(book.get("is_webnovel")) not in media:
            continue
        if key not in best or _richness(book) > _richness(best[key]):
            best[key] = book
    return list(best.values())


def _richness(book: Book) -> tuple:
    return (len(themes_of(book)) > 0, bool(book.get("description")), bool(book.get("cover_image_url")))


def standardize(matrix: np.ndarray) -> np.ndarray:
    """Per shelf book, how many deviations above that book's own average each candidate is.

    Raw similarities are not comparable between shelf books: a generic blurb is fairly
    close to everything. Missing values (no embedding yet) become 0, "no evidence".
    """
    known = ~np.isnan(matrix)
    count = np.maximum(known.sum(axis=1, keepdims=True), 1)
    filled = np.where(known, matrix, 0.0)
    mean = filled.sum(axis=1, keepdims=True) / count
    deviation = np.where(known, matrix - mean, 0.0)
    std = np.sqrt((deviation**2).sum(axis=1, keepdims=True) / count)
    return deviation / np.where(std < 1e-6, 1.0, std)


def blend(lexical: np.ndarray, semantic: Optional[np.ndarray]) -> np.ndarray:
    if semantic is None:
        return standardize(lexical)
    return SEMANTIC_WEIGHT * standardize(semantic) + (1 - SEMANTIC_WEIGHT) * standardize(lexical)


def _prior(candidates: Sequence[Book]) -> np.ndarray:
    """Log reader count, standardized. Books with no count sit at the average."""
    logs = np.array([math.log1p(b["readers"]) if b.get("readers") is not None else np.nan for b in candidates])
    return standardize(logs[None, :])[0]


def score(
    shelf: Sequence[Book], candidates: Sequence[Book], evidence: np.ndarray, prior_weight: float = PRIOR_WEIGHT
) -> np.ndarray:
    weights = np.array([STATUS_WEIGHT.get(book.get("status", ""), 0.5) for book in shelf])
    relevance = standardize((weights @ evidence / weights.sum())[None, :])[0]
    return relevance + prior_weight * _prior(candidates)


def diversify(
    candidates: Sequence[Book],
    scores: np.ndarray,
    pairwise: Callable[[List[int]], np.ndarray],
    limit: int,
    diversity: float = DIVERSITY,
) -> List[int]:
    """Maximal marginal relevance over the best few candidates, with an author cap."""
    pool = np.argsort(-scores, kind="stable")[:RERANK_POOL].tolist()
    if not pool:
        return []
    top, low = scores[pool[0]], scores[pool[-1]]
    relevance = (scores[pool] - low) / ((top - low) or 1.0)
    between = pairwise(pool)
    chosen: List[int] = []
    authors: Counter = Counter()
    closest = np.zeros(len(pool))
    while len(chosen) < min(limit, len(pool)):
        value = (1 - diversity) * relevance - diversity * closest
        for i in np.argsort(-value, kind="stable"):
            author = fold(candidates[pool[i]].get("author") or "")
            if i not in chosen and (authors[author] < MAX_PER_AUTHOR or not author):
                break
        else:
            break
        chosen.append(int(i))
        authors[author] += 1
        closest = np.maximum(closest, between[:, i])
    return [pool[i] for i in chosen]


def explain(book: Book, column: np.ndarray, shelf: Sequence[Book]) -> Pick:
    """Say why from evidence only: the closest shelf books and the themes they share."""
    weights = np.array([STATUS_WEIGHT.get(b.get("status", ""), 0.5) for b in shelf])
    strength = weights * column
    order = np.argsort(-strength, kind="stable")[:3].tolist()
    mine = {theme.lower() for theme in themes_of(book)}
    author = fold(book.get("author") or "")

    def common(other: Book) -> List[str]:
        return [theme for theme in themes_of(other) if theme.lower() in mine]

    def same_author(other: Book) -> bool:
        return bool(author) and author != "unknown author" and fold(other.get("author") or "") == author

    # Prefer a neighbour the reader can recognise the link to over a marginally closer one.
    first = next((i for i in order if common(shelf[i]) or same_author(shelf[i])), order[0])
    anchor = shelf[first]
    shared = common(anchor)[:4]
    because = [anchor]
    for i in order:
        overlap = {theme.lower() for theme in common(shelf[i])} & {theme.lower() for theme in shared}
        if i != first and overlap and strength[i] >= 0.6 * strength[first] > 0:
            because.append(shelf[i])
            break

    where = ", which you finished" if anchor.get("status") == "Completed" else " on your shelf"
    if same_author(anchor):
        why = f"By {book['author']}, who also wrote {anchor['title']}{where}."
        if shared:
            why += f" They share {_join(shared[:3])}."
    elif shared:
        why = f"Shares {_join(shared[:3])} with {anchor['title']}{where}."
    else:
        why = f"The closest book to it on your shelf is {anchor['title']}, going by description."
    if len(because) > 1:
        why += f" It is also close to {because[1]['title']}."
    return Pick(book=book, because_of=because, shared_themes=shared, why=why)


def _join(items: Sequence[str]) -> str:
    words = [item.lower() if item in _GENRES else item for item in items]
    if len(words) < 2:
        return "".join(words)
    return f"{', '.join(words[:-1])} and {words[-1]}"


# Shelf names are capitalized as labels but not mid-sentence. Anything else (Japan, World War II)
# is left as the catalogue spells it.
_GENRES = {
    "Adventure", "Biography", "Business", "Children's", "Classics", "Contemporary", "Drama", "Economics", "Fantasy",
    "Graphic Novels", "Historical Fiction", "History", "Horror", "Humor", "Literary Fiction", "Memoir", "Mystery",
    "Philosophy", "Poetry", "Psychology", "Romance", "Science", "Science Fiction", "Self-Help", "Short Stories",
    "Sports", "Thriller", "Travel", "True Crime", "Young Adult",
}
