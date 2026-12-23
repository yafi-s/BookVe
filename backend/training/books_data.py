"""Goodbooks-10k as the other training scripts use it: readers split by role, books grouped into works.

    python -m training.books_data          # downloads the data set (75 MB) and prepares it

Readers are split, not ratings: nobody whose shelf is scored has taught any model anything.

* ``base``  38,424 readers: the neighbour tables, EASE and the transformer learn from these
* ``rank``   8,000 readers: the boosted trees learn from these
* ``val``    2,000 readers: every choice was made on these
* ``test``   4,000 readers: scored once, at the end
* ``old``    1,000 readers of the earlier evaluation in evals/, left out of everything
"""

from __future__ import annotations

import collections
import json
import os
import random
import re
import urllib.request
from functools import cached_property
from pathlib import Path
from typing import Dict, List, Tuple

import numpy as np
import pandas as pd
import scipy.sparse as sp

from app.seed import load_catalog
from training import genres

BACKEND = Path(__file__).parents[1]
WORK = Path(os.environ.get("BOOKVE_TRAINING_DIR", BACKEND / "training" / "work"))
SOURCE = "https://raw.githubusercontent.com/zygmuntz/goodbooks-10k/master/"
SEED = 20261224
READERS, BOOKS = 53_425, 10_000
LOVED = 4  # stars
MANGA_SHELVES = (
    "mangá mangas mangás shounen shōnen shonen shoujo shōjo shojo shonen-manga shoujo-manga"
).split()  # fmt: skip
# Collections would otherwise be suggested next to the books in them.
_BOX_SET = r"box(?:ed)? ?set|boxset|\bcollection\b|trilogy$|omnibus|complete (?:series|works)|, #\d+-\d+"
_SERIES = r"\(([^()]*?),?\s*#(\d+(?:\.\d+)?)[^)]*\)\s*$"
# Shelves about the reader's own bookkeeping rather than about the book.
_NOT_A_TOPIC = re.compile(
    r"read|own|favou?rit|book|kindle|library|wish|audio|series$|to-buy|tbr|default|shelf|my-|star|20\d\d|19\d\d"
    r"|finish|current|borrow|have|collection|maybe|abandon|dnf|did-not|unread|e-?book|nook|stars|general|recommend"
    r"|club|english|novels?$|^all|pages|review|bought|must|^i-|amazon|calibre|ficti?on?$"
)


class Data:
    """The prepared files, each loaded when first needed."""

    @cached_property
    def ratings(self) -> sp.csr_matrix:
        return sp.load_npz(WORK / "ratings.npz").tocsr()

    @cached_property
    def splits(self) -> dict:
        return json.loads((WORK / "splits.json").read_text())

    @cached_property
    def books(self) -> pd.DataFrame:
        return pd.read_pickle(WORK / "books.pkl")

    @cached_property
    def topics(self) -> sp.csr_matrix:
        return sp.load_npz(WORK / "topics.npz").tocsr()

    @cached_property
    def topic_names(self) -> List[str]:
        return json.loads((WORK / "topics.json").read_text())

    @cached_property
    def base(self) -> sp.csr_matrix:
        return self.ratings[np.array(self.splits["base"])]

    @cached_property
    def loved(self) -> sp.csr_matrix:
        """Base readers x books, 1 where the reader gave four or five stars."""
        return (self.base >= LOVED).astype(np.float32).tocsr()

    @cached_property
    def works(self) -> Works:
        return Works(self)

    def topic(self, *names: str) -> np.ndarray:
        columns = [i for i, name in enumerate(self.topic_names) if name in names]
        return np.asarray(self.topics[:, columns].sum(1)).ravel()


class Works:
    """A series counts as one suggestion, shown as its first volume."""

    def __init__(self, data: Data) -> None:
        books = data.books
        boxed = books.title.str.contains(_BOX_SET, case=False).values
        boxed = boxed | (books.series.notna().values & books.number.isna().values)
        manga = data.topic(*MANGA_SHELVES) > 0.3  # the series models have those
        self.hidden_books = books.hidden.values | boxed | manga

        series = books.series.where(books.number > 0)
        number = books.number.fillna(-1).values.astype(np.float32)
        groups: Dict[object, int] = {}
        first: List[int] = []
        self.work_of = np.empty(BOOKS, dtype=int)
        for book in range(BOOKS):
            key = (series[book], books.author[book]) if isinstance(series[book], str) else book
            if key not in groups:
                groups[key] = len(first)
                first.append(book)
            work = self.work_of[book] = groups[key]
            shown = first[work]
            if not self.hidden_books[book] and (self.hidden_books[shown] or 0 < number[book] < number[shown]):
                first[work] = book
        self.first = np.array(first)
        self.count = len(first)
        self.hidden = self.hidden_books[self.first]
        self._order = np.argsort(self.work_of, kind="stable")
        self._starts = np.searchsorted(self.work_of[self._order], np.arange(self.count))
        self.membership = sp.csr_matrix(
            (np.ones(BOOKS, np.float32), (np.arange(BOOKS), self.work_of)), shape=(BOOKS, self.count)
        )
        self.popularity = np.asarray(((data.loved @ self.membership) > 0).sum(0)).ravel()

    def best_volume(self, by_book: np.ndarray) -> np.ndarray:
        """Scores per book to scores per work: the strongest volume speaks for its series."""
        return np.maximum.reduceat(by_book[:, self._order], self._starts, axis=1)

    def answers(self, data: Data, split: str) -> Tuple[np.ndarray, np.ndarray]:
        """(works on the shelf, works held out), each readers x works."""
        shelves = data.splits[split]
        shown = np.zeros((len(shelves), self.count), dtype=bool)
        for row, (_, shelf) in enumerate(shelves):
            shown[row, self.work_of[shelf]] = True
        loved = (data.ratings[[reader for reader, _ in shelves]] >= LOVED).astype(np.float32)
        held_out = (loved @ self.membership).toarray() > 0
        return shown, held_out & ~shown & ~self.hidden


def _download(name: str) -> pd.DataFrame:
    path = WORK / name
    if not path.exists():
        urllib.request.urlretrieve(SOURCE + name, path)
    return pd.read_csv(path)


def _describe(books: pd.DataFrame, shelves: Dict[int, Dict[str, int]]) -> pd.DataFrame:
    parts = books.title.str.extract(_SERIES)
    on = [shelves[book] for book in books.goodreads_book_id]
    named = [genres.labels(shelf) for shelf in on]
    fixture = json.loads((BACKEND / "evals" / "fixtures" / "goodbooks_seed.json").read_text())["goodbooks_ids"]
    checked = {fixture[book["id"]] - 1 for book in load_catalog()}  # the starter books were chosen by hand
    foreign = ~books.language_code.fillna("eng").str.startswith("en")
    unfit = np.array([genres.is_explicit(shelf) or not found[0] for shelf, found in zip(on, named, strict=True)])
    return pd.DataFrame({
        "title": books.title.str.replace(r"\s*\([^()]*\)\s*$", "", regex=True),
        "authors": books.authors,
        "author": books.authors.str.split(",").str[0].str.strip().str.lower(),
        "series": parts[0].str.lower().str.strip(),
        "number": pd.to_numeric(parts[1]),
        "year": books.original_publication_year,
        "rating": books.average_rating,
        "isbn": books.isbn,
        "genres": [found[0] for found in named],
        "themes": [found[1] for found in named],
        "hidden": (unfit | foreign.values) & ~np.isin(np.arange(BOOKS), list(checked)),
    })  # fmt: skip


def _topics(books: pd.DataFrame, counts: pd.DataFrame) -> Tuple[sp.csr_matrix, List[str]]:
    """How readers shelve each book, as unit vectors in which rare shelves weigh more."""
    name = counts.shelf.str.lower().fillna("")
    counts = counts.assign(shelf=name)[~name.str.contains(_NOT_A_TOPIC) & name.str.contains("[a-z]")]
    spread = counts.groupby("shelf").goodreads_book_id.nunique()
    names = list(spread[(spread >= 15) & (spread <= 4000)].index)
    counts = counts[counts.shelf.isin(names)]
    row = {book: i for i, book in enumerate(books.goodreads_book_id)}
    column = {shelf: i for i, shelf in enumerate(names)}
    place = (counts.goodreads_book_id.map(row).values, counts.shelf.map(column).values)
    topics = sp.csr_matrix((np.log1p(counts["count"].values), place), shape=(BOOKS, len(names)))
    topics = topics.multiply(np.log(BOOKS / np.asarray((topics > 0).sum(0)).ravel())).tocsr()
    length = np.sqrt(np.asarray(topics.multiply(topics).sum(1)).ravel())
    return (sp.diags(1 / np.maximum(length, 1e-9)) @ topics).tocsr(), names


def _split(ratings: pd.DataFrame, matrix: sp.csr_matrix) -> dict:
    rng = np.random.default_rng(SEED)
    fixture = json.loads((BACKEND / "evals" / "fixtures" / "goodbooks_seed.json").read_text())["goodbooks_ids"]
    seed_of = {book: seed for seed, book in fixture.items()}
    loved = ratings[ratings.rating >= LOVED]
    seeds_loved = loved[loved.book_id.isin(list(seed_of))].groupby("user_id").book_id.nunique()
    old = set(random.Random(20261223).sample(sorted(seeds_loved.index[seeds_loved >= 12]), 1000))

    many = loved.groupby("user_id").size()
    pool = np.array([reader for reader in many.index[many >= 12] if reader not in old])
    rng.shuffle(pool)
    roles = {"test": (pool[:4000], 2), "val": (pool[4000:6000], 1), "rank": (pool[6000:14000], 3)}
    held = old.union(*(readers.tolist() for readers, _ in roles.values()))
    splits: Dict[str, list] = {"base": [int(r) for r in ratings.user_id.unique() if r not in held]}
    for role, (readers, seed) in roles.items():
        rng = np.random.default_rng(seed)
        splits[role] = []
        for reader in readers:
            row = matrix[reader]
            books = row.indices[row.data >= LOVED].copy()
            rng.shuffle(books)
            size = min(int(rng.integers(3, 21)), len(books) - 5)
            splits[role].append((int(reader), books[:size].tolist()))
    splits["old"] = [int(reader) for reader in old]
    return splits


def main() -> None:
    WORK.mkdir(parents=True, exist_ok=True)
    ratings = _download("ratings.csv").drop_duplicates(["user_id", "book_id"], keep="last")
    books = _download("books.csv").sort_values("book_id").reset_index(drop=True)
    counts = _download("book_tags.csv")
    counts = counts[(counts["count"] > 0) & counts.goodreads_book_id.isin(books.goodreads_book_id)]
    counts = counts.assign(shelf=counts.tag_id.map(_download("tags.csv").set_index("tag_id").tag_name))

    shelves: Dict[int, Dict[str, int]] = collections.defaultdict(dict)
    for book, shelf, count in zip(counts.goodreads_book_id, counts.shelf, counts["count"], strict=True):
        shelves[book][shelf] = count
    _describe(books, shelves).to_pickle(WORK / "books.pkl")
    topics, names = _topics(books, counts)
    sp.save_npz(WORK / "topics.npz", topics)
    (WORK / "topics.json").write_text(json.dumps(names))

    matrix = sp.csr_matrix(
        (ratings.rating.values.astype(np.int8), (ratings.user_id.values, ratings.book_id.values - 1)),
        shape=(READERS, BOOKS),
    )
    sp.save_npz(WORK / "ratings.npz", matrix)
    splits = _split(ratings, matrix)
    (WORK / "splits.json").write_text(json.dumps(splits))
    print({role: len(readers) for role, readers in splits.items()})


if __name__ == "__main__":
    main()
