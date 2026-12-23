"""The learned ranker for books: three models propose, boosted trees decide.

* ``knn``: readers who loved this also loved that, for each book on the shelf.
* ``ease``: a linear model that explains each book by all the others together, so two books that
  say the same thing about a reader are not counted twice.
* ``transformer``: reads the whole shelf at once and predicts what else its owner loves.

A suggestion is a *work*: one entry per series, shown as its first volume. The training script
builds its examples with this same class, so what was measured is what runs.
"""

from __future__ import annotations

from typing import Mapping, NamedTuple, Tuple

import numpy as np

from app.recommender.learned import trees
from app.recommender.learned.transformer import reader_vector

MAX_SHELF = 20  # what the transformer was trained on
PER_MODEL = 120
FEATURES = (
    "knn", "knn_rank", "ease", "ease_rank", "transformer", "transformer_rank",
    "knn_best", "knn_second", "knn_top3", "knn_support", "ease_best", "ease_worst",
    "same_author", "popularity", "popularity_gap", "rating", "rating_gap", "liked", "disliked",
    "year", "nearest_year", "year_gap", "shelf_size", "shelf_popularity", "shelf_agreement",
)  # fmt: skip


class Candidates(NamedTuple):
    works: np.ndarray  # work numbers
    features: np.ndarray  # one row per work, columns as in FEATURES
    links: np.ndarray  # shelf books x works: how strongly readers connect the two


class BookModel:
    def __init__(self, arrays: Mapping[str, np.ndarray]) -> None:
        self.a = {name: arrays[name] for name in arrays}
        self.works = len(self.a["representative"])
        self.work_of = self.a["work_of"].astype(np.int64)
        self._items = self._unpack("items")
        self._outputs = self._unpack("outputs")
        self._net = {name[4:]: value.astype(np.float32) for name, value in self.a.items() if name.startswith("net.")}
        self._trees = {name[5:]: value for name, value in self.a.items() if name.startswith("tree.")}
        self._first = self.a["representative"].astype(np.int64)

    def _unpack(self, name: str) -> np.ndarray:
        return self.a[name].astype(np.float32) * self.a[name + "_scale"][:, None]

    def _table(self, name: str, shelf: np.ndarray) -> np.ndarray:
        """The stored links of each shelf book as one dense row."""
        dense = np.zeros((len(shelf), self.works), dtype=np.float32)
        values = self.a[name + "_value"][shelf].astype(np.float32) * self.a[name + "_scale"][shelf][:, None]
        dense[np.arange(len(shelf))[:, None], self.a[name + "_work"][shelf].astype(np.int64)] = values
        return dense

    def candidates(self, shelf: np.ndarray) -> Candidates:
        """``shelf`` holds book numbers, most recent first."""
        shelf = np.asarray(shelf, dtype=np.int64)[:MAX_SHELF]
        a, size = self.a, len(shelf)
        knn, ease = self._table("knn", shelf), self._table("ease", shelf)
        scores = {
            "knn": knn.sum(axis=0),
            "ease": ease.sum(axis=0),
            "transformer": self._outputs @ reader_vector(self._net, self._items[shelf]) + a["bias"],
        }
        closed = a["hidden"].copy()
        closed[self.work_of[shelf]] = True
        open_works = np.flatnonzero(~closed)
        proposed = []
        for score in scores.values():
            visible = score[open_works]
            proposed.append(open_works[np.argpartition(-visible, PER_MODEL)[:PER_MODEL]])
        works = np.unique(np.concatenate(proposed))

        f = {}
        for name, score in scores.items():
            visible = score[open_works]
            f[name] = (score[works] - visible.mean()) / (visible.std() + 1e-9)
            f[name + "_rank"] = np.log1p(np.argsort(np.argsort(-score[works], kind="stable"), kind="stable"))
        links, linear = knn[:, works], ease[:, works]
        ordered = -np.sort(-links, axis=0)
        f["knn_best"], f["knn_second"] = ordered[0], ordered[min(1, size - 1)]
        f["knn_top3"] = ordered[:3].mean(axis=0)
        f["knn_support"] = (links > 0).mean(axis=0)
        f["ease_best"], f["ease_worst"] = linear.max(axis=0), linear.min(axis=0)

        first = self._first[works]
        f["same_author"] = (a["author"][shelf][:, None] == a["author"][first]).sum(axis=0)
        known, mine = a["popularity"][first], a["popularity"][shelf]
        f["popularity"], f["popularity_gap"] = known, known - mine.mean()
        f["rating"], f["rating_gap"] = a["rating"][first], a["rating"][first] - a["rating"][shelf].mean()
        f["liked"], f["disliked"] = a["liked"][first], a["disliked"][first]
        year, years = a["year"][first], a["year"][shelf]
        f["year"], f["year_gap"] = year, year - np.median(years)
        f["nearest_year"] = np.abs(years[:, None] - year).min(axis=0)
        f["shelf_size"] = np.full(len(works), size)
        f["shelf_popularity"] = np.full(len(works), mine.mean())
        f["shelf_agreement"] = np.full(len(works), knn[:, self.work_of[shelf]].mean())
        rows = np.stack([np.asarray(f[name], dtype=np.float32) for name in FEATURES], axis=1)
        return Candidates(works, rows, links)

    def rank(self, shelf: np.ndarray) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
        """Works, their scores, and their links to the (at most ``MAX_SHELF``) shelf books used."""
        found = self.candidates(shelf)
        return found.works, trees.predict(self._trees, found.features), found.links
