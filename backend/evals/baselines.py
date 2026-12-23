"""What the recommender is compared with."""
from __future__ import annotations

from typing import Any, Dict, List, Sequence

import numpy as np

Book = Dict[str, Any]


def random_order(rng: np.random.Generator, candidates: Sequence[Book]) -> List[Book]:
    return [candidates[i] for i in rng.permutation(len(candidates))]


def popularity(candidates: Sequence[Book]) -> List[Book]:
    return sorted(candidates, key=lambda b: b["readers"], reverse=True)


def previous_heuristic(shelf: Sequence[Book], candidates: Sequence[Book]) -> List[Book]:
    """The ranker BookVe v1 fell back to without an LLM, copied from its ``LLMService``.

    Exact-match author and category counts. The medium bonus is left out: it applied to
    every candidate, because both media were always among the reader's "top" media.
    """
    weights = {"Completed": 1.0, "Reading": 0.8, "To Read": 0.5}
    author_scores: Dict[str, float] = {}
    category_scores: Dict[str, float] = {}
    for book in shelf:
        weight = weights[book["status"]]
        author_scores[book["author"]] = author_scores.get(book["author"], 0.0) + weight
        for category in book["categories"]:
            category_scores[category] = category_scores.get(category, 0.0) + weight

    def top(scores: Dict[str, float], limit: int) -> set:
        return {k for k, _ in sorted(scores.items(), key=lambda item: item[1], reverse=True)[:limit]}

    authors, categories = top(author_scores, 5), top(category_scores, 8)

    def score(book: Book) -> float:
        return 2.0 * (book["author"] in authors) + sum(1.0 for c in book["categories"] if c in categories)

    return sorted(candidates, key=score, reverse=True)
