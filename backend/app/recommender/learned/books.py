"""The learned ranker for books: three models propose, boosted trees decide.

* ``knn``: readers who loved this also loved that, for each book on the shelf.
* ``ease``: a linear model that explains each book by all the others together, so two books that
  say the same thing about a reader are not counted twice.
* ``transformer``: reads the whole shelf at once and predicts what else its owner loves.

A suggestion is a *work*: one entry per series, shown as its first volume. The training script
builds its examples with this same class, so what was measured is what runs.
"""

from __future__ import annotations

from typing import List, Mapping, NamedTuple, Optional, Tuple

import numpy as np

from app.recommender.learned import trees
from app.recommender.learned.transformer import reader_vector
from app.recommender.ranking import MAX_PER_AUTHOR, group_alike

MAX_SHELF = 20  # what the transformer was trained on
PER_MODEL = 120
# Chosen on the validation readers (training/README.md). What everybody has read is always a safe guess and
# seldom news, so fame counts against a work: this much per unit of log(readers who loved it).
FAME = 0.3
SAME_TASTE = 0.1  # shelf books whose learned vectors correlate at least this much are one taste
MAX_TASTES = 6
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


class Choice(NamedTuple):
    work: int
    rows: List[int]  # the shelf books of the taste it was picked for
    links: np.ndarray  # and how strongly readers connect each of them to it


class BookModel:
    def __init__(self, arrays: Mapping[str, np.ndarray]) -> None:
        self.a = {name: arrays[name] for name in arrays}
        self.works = len(self.a["representative"])
        self.work_of = self.a["work_of"].astype(np.int64)
        self._items = self._unpack("items")
        self._average = self._items.mean(axis=0)
        self._outputs = self._unpack("outputs")
        self._net = {name[4:]: value.astype(np.float32) for name, value in self.a.items() if name.startswith("net.")}
        packed = {name[5:]: value for name, value in self.a.items() if name.startswith("tree.")}
        self._forest = trees.Forest(packed) if packed else None  # none while they are being trained
        self._first = self.a["representative"].astype(np.int64)

    def _unpack(self, name: str) -> np.ndarray:
        return self.a[name].astype(np.float32) * self.a[name + "_scale"][:, None]

    def _table(self, name: str, shelf: np.ndarray) -> np.ndarray:
        """The stored links of each shelf book as one dense row."""
        dense = np.zeros((len(shelf), self.works), dtype=np.float32)
        values = self.a[name + "_value"][shelf].astype(np.float32) * self.a[name + "_scale"][shelf][:, None]
        dense[np.arange(len(shelf))[:, None], self.a[name + "_work"][shelf].astype(np.int64)] = values
        return dense

    def candidates(self, shelf: np.ndarray, only: Optional[np.ndarray] = None) -> Candidates:
        """``shelf`` holds book numbers, most recent first. ``only`` marks the works to choose from."""
        shelf = np.asarray(shelf, dtype=np.int64)[:MAX_SHELF]
        a, size = self.a, len(shelf)
        knn, ease = self._table("knn", shelf), self._table("ease", shelf)
        scores = {
            "knn": knn.sum(axis=0),
            "ease": ease.sum(axis=0),
            "transformer": self._outputs @ reader_vector(self._net, self._items[shelf]) + a["bias"],
        }
        closed = a["hidden"].copy() if only is None else a["hidden"] | ~only
        closed[self.work_of[shelf]] = True
        open_works = np.flatnonzero(~closed)
        proposed = []
        for score in scores.values():
            visible = score[open_works]
            # Stable, so that equal scores always give the same candidates.
            proposed.append(open_works[np.argsort(-visible, kind="stable")[:PER_MODEL]])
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

    def rate(self, features: np.ndarray) -> np.ndarray:
        """How well each candidate suits the shelf, as the trees see it."""
        if self._forest is None:
            raise ValueError("this file has no trees")
        return self._forest.predict(features)

    def scores(self, shelf: np.ndarray, only: Optional[np.ndarray] = None) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
        """Works, how well each suits the shelf as the trees see it, and their links to the shelf."""
        found = self.candidates(shelf, only)
        return found.works, self.rate(found.features), found.links

    def choose(
        self, shelf: np.ndarray, weights: np.ndarray, count: int, only: Optional[np.ndarray] = None
    ) -> List[Choice]:
        """The works to show, best first.

        Each place goes to the taste furthest below its share of the shelf, then to the best work for that taste:
        half by how it suits the taste alone, half by how it suits the whole shelf.
        """
        shelf, weights = np.asarray(shelf, dtype=np.int64)[:MAX_SHELF], np.asarray(weights)[:MAX_SHELF]
        groups = group_alike(self.tastes(shelf), weights, SAME_TASTE)[:MAX_TASTES]
        works, whole, links = self.standard(shelf, only)
        waiting = []
        if len(groups) == 1:
            order = np.argsort(-whole, kind="stable")
            waiting.append([Choice(int(works[i]), groups[0], links[:, i]) for i in order])
        else:
            closed = set(self.work_of[shelf].tolist())
            suits = dict(zip(works.tolist(), whole.tolist(), strict=True))
            least = float(whole.min())
            for rows in groups:
                near, own, links = self.standard(shelf[rows], only)
                value = np.array(
                    [(suits.get(work, least) + mine) / 2 for work, mine in zip(near.tolist(), own, strict=True)]
                )
                order = np.argsort(-value, kind="stable")
                waiting.append([Choice(int(near[i]), rows, links[:, i]) for i in order if int(near[i]) not in closed])
        return self._share_out(waiting, [float(weights[rows].sum()) for rows in groups], count)

    def tastes(self, shelf: np.ndarray) -> np.ndarray:
        """A vector per book. Books that correlate appeal to the same readers, however famous either is."""
        return self._items[shelf] - self._average

    def standard(
        self, shelf: np.ndarray, only: Optional[np.ndarray] = None
    ) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
        """Like ``scores``, less what fame alone explains, in standard deviations."""
        works, score, links = self.scores(shelf, only)
        score = score - FAME * self.a["popularity"][self._first[works]]
        return works, (score - score.mean()) / (score.std() + 1e-9), links

    def _share_out(self, waiting: List[List[Choice]], shares: List[float], count: int) -> List[Choice]:
        chosen: List[Choice] = []
        taken, seats, by_author = set(), [0] * len(waiting), {}
        queues = [iter(choices) for choices in waiting]
        open_groups = set(range(len(queues)))
        while len(chosen) < count and open_groups:
            group = max(sorted(open_groups), key=lambda g: shares[g] / (2 * seats[g] + 1))
            choice = next(queues[group], None)
            if choice is None:
                open_groups.discard(group)
                continue
            author = int(self.a["author"][self._first[choice.work]])
            if choice.work in taken or by_author.get(author, 0) >= MAX_PER_AUTHOR:
                continue
            taken.add(choice.work)
            by_author[author] = by_author.get(author, 0) + 1
            seats[group] += 1
            chosen.append(choice)
        return chosen
