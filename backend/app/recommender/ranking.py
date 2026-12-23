"""Ranking, diversity and explanations. Pure functions over dicts and arrays: no I/O.

A book is scored by how unusually close it is to the shelf, compared with the rest of the
pool, plus a small prior for how widely liked it is. The constants below were chosen on
the development split of the offline evaluation (see evals/README.md).
"""
from __future__ import annotations

import math
from collections import Counter
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

import numpy as np

from app.recommender.text import fold, themes_of, work_key

Book = Dict[str, Any]

STATUS_WEIGHT = {"Completed": 1.0, "Reading": 0.8, "To Read": 0.5}
SEMANTIC_WEIGHT = 0.5  # the rest goes to lexical similarity
PRIOR_WEIGHT = 0.5
DIVERSITY = 0.3
MAX_PER_AUTHOR = 2
RERANK_POOL = 60
# Two shelf books are one taste when they rank the candidates alike: this correlation or more.
SAME_TASTE = 0.2
TASTE_FOCUS = 0.5  # weight of a slot's own taste against the whole shelf
SPECIFIC_BONUS = 1.0  # in deviations, shared among the books of a taste


@dataclass
class Pick:
    book: Book
    because_of: List[Book] = field(default_factory=list)
    shared_themes: List[str] = field(default_factory=list)
    why: str = ""


def eligible(shelf: Sequence[Book], candidates: Sequence[Book], any_medium: bool = False) -> List[Book]:
    """Drop owned works in any edition, repeated editions, and (unless ``any_medium``) the wrong medium."""
    owned_ids = {book["_id"] for book in shelf}
    owned_works = {work_key(book) for book in shelf}
    owned_titles = {fold(book.get("title") or "") for book in shelf}
    media = {bool(book.get("is_webnovel")) for book in shelf}

    best: Dict[tuple, Book] = {}
    for book in candidates:
        key = work_key(book)
        if not key[0] or book["_id"] in owned_ids or key in owned_works:
            continue
        title, colon, _ = (book.get("title") or "").partition(":")
        if colon and fold(title) in owned_titles:
            continue  # "The Hobbit: Graphic Novel" says little to someone who has The Hobbit
        if not any_medium and len(media) == 1 and bool(book.get("is_webnovel")) not in media:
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


def _weights(shelf: Sequence[Book]) -> np.ndarray:
    return np.array([STATUS_WEIGHT.get(book.get("status", ""), 0.5) for book in shelf])


def _prior(candidates: Sequence[Book]) -> np.ndarray:
    """Log reader count, standardized. Books with no count sit at the average."""
    logs = np.array([math.log1p(b["readers"]) if b.get("readers") is not None else np.nan for b in candidates])
    return standardize(logs[None, :])[0]


def score(
    shelf: Sequence[Book], candidates: Sequence[Book], evidence: np.ndarray, prior_weight: float = PRIOR_WEIGHT
) -> np.ndarray:
    weights = _weights(shelf)
    relevance = standardize((weights @ evidence / weights.sum())[None, :])[0]
    return relevance + prior_weight * _prior(candidates)


def tastes(shelf: Sequence[Book], evidence: np.ndarray) -> List[List[int]]:
    """Group shelf books that point at the same candidates. Rows of the shelf, heaviest group first.

    Average-linkage clustering on the correlation between rows of evidence, so it needs no
    extra model call and no number of groups. A shelf with one taste gives one group.
    """
    return group_alike(evidence, _weights(shelf), SAME_TASTE)


def group_alike(evidence: np.ndarray, weights: np.ndarray, same: float) -> List[List[int]]:
    """Rows whose average correlation is ``same`` or more, heaviest group first."""
    centred = evidence - evidence.mean(axis=1, keepdims=True)
    norms = np.linalg.norm(centred, axis=1, keepdims=True)
    unit = centred / np.where(norms > 0, norms, 1.0)
    groups = [[i] for i in range(len(evidence))]
    between = unit @ unit.T
    np.fill_diagonal(between, -np.inf)
    while len(groups) > 1:
        i, j = sorted(np.unravel_index(int(np.argmax(between)), between.shape))
        if between[i, j] < same:
            break
        merged = (len(groups[i]) * between[i] + len(groups[j]) * between[j]) / (len(groups[i]) + len(groups[j]))
        between[i], between[:, i] = merged, merged
        between[i, i] = -np.inf
        between = np.delete(np.delete(between, j, axis=0), j, axis=1)
        groups[i] += groups.pop(j)
    return sorted((sorted(g) for g in groups), key=lambda g: -weights[g].sum())


def choose(
    shelf: Sequence[Book],
    candidates: Sequence[Book],
    evidence: np.ndarray,
    pairwise: Callable[[List[int]], np.ndarray],
    limit: int,
    split_tastes: bool = True,
) -> List[Tuple[int, List[int]]]:
    """Pick candidates one at a time. Returns each with the shelf rows of the taste it is for.

    Every slot first goes to the taste furthest below its share of the shelf (Sainte-Lague
    seats, as in the PM-2 diversification algorithm), then to the best book for that taste.
    "Best" is maximal marginal relevance with an author cap. With one taste that is all
    there is to it (``split_tastes=False`` forces that, for the evaluation).
    """
    if not candidates or limit < 1:
        return []
    groups = tastes(shelf, evidence)[:limit] if split_tastes else [list(range(len(shelf)))]
    share = np.array([_weights([shelf[i] for i in g]).sum() for g in groups])
    overall = score(shelf, candidates, evidence)
    affinity = np.array([score([shelf[i] for i in g], candidates, evidence[g]) for g in groups])
    values = TASTE_FOCUS * affinity + (1 - TASTE_FOCUS) * overall
    if len(groups) > 1:
        # Several books agreeing on a candidate is evidence in itself. A taste of one book has a
        # single link to go by, so how narrow that link is matters most there.
        size = np.array([[len(g)] for g in groups])
        values += SPECIFIC_BONUS * _specific(shelf, candidates, groups) / size

    depth = max(2 * limit, math.ceil(RERANK_POOL / len(groups)))
    tops = [np.argsort(-row, kind="stable")[:depth] for row in values]
    pool = list(dict.fromkeys(int(i) for top in tops for i in top))
    relevance = np.full((len(groups), len(pool)), -np.inf)
    where = {candidate: column for column, candidate in enumerate(pool)}
    for row, top in enumerate(tops):
        best, worst = values[row, top[0]], values[row, top[-1]]
        relevance[row, [where[int(i)] for i in top]] = (values[row, top] - worst) / ((best - worst) or 1.0)

    between = pairwise(pool)
    names = [fold(candidates[i].get("author") or "") for i in pool]
    authors: Counter = Counter()
    closest = np.zeros(len(pool))
    seats = np.zeros(len(groups))
    chosen: List[Tuple[int, List[int]]] = []
    open_columns = np.ones(len(pool), dtype=bool)
    while len(chosen) < limit:
        allowed = open_columns & np.array([not n or authors[n] < MAX_PER_AUTHOR for n in names])
        value = np.where(allowed, (1 - DIVERSITY) * relevance - DIVERSITY * closest, -np.inf)
        possible = value.max(axis=1) > -np.inf
        if not possible.any():
            break
        group = int(np.argmax(np.where(possible, share / (2 * seats + 1), -1)))
        column = int(np.argmax(value[group]))
        chosen.append((pool[column], groups[group]))
        seats[group] += 1
        open_columns[column] = False
        authors[names[column]] += 1
        closest = np.maximum(closest, between[:, column])
    return chosen


def _specific(shelf: Sequence[Book], candidates: Sequence[Book], groups: Sequence[Sequence[int]]) -> np.ndarray:
    """1 where a candidate shares a genre and also a theme or author with one book of the group.

    A genre alone ("romance"), or a theme alone across genres ("political intrigue"), is a loose link.
    """

    def parts(book: Book) -> Tuple[set, set]:
        genres = {genre.lower() for genre in themes_of({"categories": book.get("categories")})}
        narrow = {theme.lower() for theme in themes_of({"themes": book.get("themes")})} - genres
        author = fold(book.get("author") or "")
        return genres, narrow | ({f"by {author}"} if author and author != "unknown author" else set())

    mine, theirs = [parts(book) for book in shelf], [parts(book) for book in candidates]
    return np.array(
        [[float(any(g & mine[i][0] and n & mine[i][1] for i in group)) for g, n in theirs] for group in groups]
    )


def share_out(parts: Sequence[Tuple[float, Sequence[Pick]]], limit: int) -> List[Pick]:
    """Merge ranked lists, giving each its share of the places (Sainte-Lague), with the author cap over all."""
    waiting = [list(picks) for _, picks in parts]
    seats = [0] * len(parts)
    authors: Counter = Counter()
    works: set = set()
    chosen: List[Pick] = []
    while len(chosen) < limit and any(waiting):
        part = max(
            (i for i, picks in enumerate(waiting) if picks), key=lambda i: (parts[i][0] / (2 * seats[i] + 1), -i)
        )
        pick = waiting[part].pop(0)
        author, work = fold(pick.book.get("author") or ""), work_key(pick.book)
        if work in works or (author and author != "unknown author" and authors[author] >= MAX_PER_AUTHOR):
            continue
        works.add(work)
        authors[author] += 1
        seats[part] += 1
        chosen.append(pick)
    return chosen


def from_readers(book: Book, anchor: Book, percent: int) -> Pick:
    """A pick made from what other readers loved, with the share of them that loved both."""
    mine = {theme.lower() for theme in themes_of(book)}
    shared = [theme for theme in themes_of(anchor) if theme.lower() in mine][:4]
    why = f"{percent}% of readers who loved {anchor['title']} loved this too."
    if shared:
        why += f" They share {_join(shared[:3])}."
    return Pick(book=book, because_of=[anchor], shared_themes=shared, why=why)


def explain(book: Book, column: np.ndarray, shelf: Sequence[Book], basis: str = ", going by description") -> Pick:
    """Say why from evidence only: the closest shelf books and the themes they share.

    ``basis`` is what "closest" rests on, for when there is nothing better to say.
    """
    strength = _weights(shelf) * column
    order = np.argsort(-strength, kind="stable")[:3].tolist()
    mine = {theme.lower() for theme in themes_of(book)}
    author = fold(book.get("author") or "")

    def common(other: Book) -> List[str]:
        return [theme for theme in themes_of(other) if theme.lower() in mine]

    def same_author(other: Book) -> bool:
        return bool(author) and author != "unknown author" and fold(other.get("author") or "") == author

    # Prefer a neighbour with a link the reader can recognise, and a specific one over a shared genre.
    genres = {genre.lower() for genre in themes_of({"categories": book.get("categories")})}
    near = [i for i in order if strength[i] >= 0.5 * strength[order[0]]]
    first = next(
        (i for i in near if same_author(shelf[i]) or any(theme.lower() not in genres for theme in common(shelf[i]))),
        next((i for i in order if common(shelf[i])), order[0]),
    )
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
        why = f"The closest match on your shelf is {anchor['title']}{basis}."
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
    "Action", "Art", "Boys Love", "Comedy", "Crime", "Essays", "Food", "Girls Love", "Gourmet", "Historical", "Music",
    "Nature", "Paranormal", "Politics", "Psychological", "Religion", "School", "Slice of Life", "Supernatural",
}
