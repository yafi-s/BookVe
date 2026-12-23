"""Links between books and series, and series.npz.

    python -m training.bridge --check     # how well one side predicts the other, for readers of both
    python -m training.bridge             # write series.npz

Goodbooks readers also rated about a hundred manga volumes. Readers who loved both are the bridge;
the series links carry it on to titles nobody on Goodreads rated, manhwa above all.
"""

from __future__ import annotations

import argparse
import re
from typing import Dict, Tuple

import numpy as np
import scipy.sparse as sp

from app.recommender.learned.library import DATA
from training.books_data import BOOKS, LOVED, MANGA_SHELVES, WORK, Data
from training.series_data import Series, squash

DISCOUNT = 1 / np.log2(np.arange(2, 8))
MANHWA_BONUS = 1.4  # by hand: no votes cover manhwa, and people who read it mostly want more of it
TOPIC_WEIGHT = 1.5  # by hand, see training/README.md
_VOLUME = re.compile(r"[,:]?\s*\(?(vol(ume)?\.?|#|book|tome)\s*\d+.*$", re.I)
# Reader shelf: the label for the same thing on the series side.
SAME_TOPIC = {
    "fantasy": "Fantasy", "magic": "Fantasy", "romance": "Romance", "horror": "Horror", "mystery": "Mystery",
    "crime": "Mystery", "detective": "Detective", "science-fiction": "Sci-Fi", "space": "Space",
    "thriller": "Suspense", "suspense": "Suspense", "psychological": "Psychological", "humor": "Comedy",
    "historical-fiction": "Historical", "sports": "Sports", "supernatural": "Supernatural",
    "paranormal": "Supernatural", "vampires": "Vampire", "adventure": "Adventure", "action": "Action",
    "drama": "Drama", "school": "School", "high-school": "School", "mythology": "Mythology",
    "time-travel": "Time Travel", "war": "Military", "music": "Music", "martial-arts": "Martial Arts",
    "survival": "Survival", "food": "Gourmet", "slice-of-life": "Slice of Life",
}  # fmt: skip


def _top(matrix: np.ndarray) -> np.ndarray:
    return matrix / np.maximum(matrix.max(1, keepdims=True), 1e-9)


class Bridge:
    def __init__(self) -> None:
        self.data, self.series = Data(), Series()
        self.volumes = self._matched_volumes()
        self.rated = np.unique(list(self.volumes.values()))
        links = np.load(WORK / "series_links.npz")
        self.index, self.value = links["index"], links["value"]
        self.readers = self._shared_readers()
        self.reach = self._reach()
        self.topics = self._topics()

    def _matched_volumes(self) -> Dict[int, int]:
        """Goodbooks manga volume -> series, by title and a shared author name."""
        table, books = self.series.table, self.data.books
        by_title: Dict[str, int] = {}
        for row, names in enumerate(zip(table.title, table.title_english, table.aliases, strict=True)):
            for name in dict.fromkeys([names[0], names[1], *names[2]]):
                if isinstance(name, str) and len(squash(name)) > 2:
                    by_title.setdefault(squash(name), row)

        def names_in(text: str) -> set:
            return {squash(word) for word in re.findall(r"\w+", text) if len(word) > 2}

        found = {}
        for book in np.flatnonzero(self.data.topic(*MANGA_SHELVES) > 0.05):
            title = str(books.title[book])
            bare = _VOLUME.sub("", title)
            for name in (title, bare, bare.split(":")[0], str(books.series[book])):
                row = by_title.get(squash(name)) if len(squash(name)) > 2 else None
                if row is not None and names_in(str(books.authors[book])) & names_in(" ".join(table.authors[row])):
                    found[int(book)] = row
                    break
        return found

    def _shared_readers(self) -> np.ndarray:
        """Works x rated series: cosine over the base readers who loved each."""
        works, loved = self.data.works, self.data.loved
        column = {row: i for i, row in enumerate(self.rated)}
        at = (list(self.volumes), [column[row] for row in self.volumes.values()])
        volumes = sp.csr_matrix((np.ones(len(self.volumes), np.float32), at), shape=(BOOKS, len(self.rated)))
        by_series = ((loved @ volumes) > 0).astype(np.float32)
        by_work = ((loved @ works.membership) > 0).astype(np.float32)
        both = np.asarray((by_work.T @ by_series).todense())
        count = [np.asarray(side.sum(0)).ravel() for side in (by_work, by_series)]
        both = both / (np.sqrt(np.outer(*count)) + 10)
        both[works.hidden] = 0
        return both

    def _reach(self) -> np.ndarray:
        """Series x rated series: 1.5 for itself, and shares of its links to the others."""
        size = len(self.series)
        reach = np.zeros((size, size), np.float32)
        reach[np.arange(size)[:, None], self.index] = self.value
        reach = reach[:, self.rated]
        reach /= np.maximum(np.sort(reach, 1)[:, -5:].sum(1, keepdims=True), 0.5)
        reach[self.rated, np.arange(len(self.rated))] = 1.5
        return reach

    def _topics(self) -> np.ndarray:
        """Works x series: agreement of reader shelves with series labels."""
        column = self.series.label_column
        topics = np.zeros((self.data.works.count, len(column)), np.float32)
        shelves = {name: i for i, name in enumerate(self.data.topic_names)}
        first = self.data.topics[self.data.works.first]
        for shelf, label in SAME_TOPIC.items():
            if shelf in shelves and label in column:
                topics[:, column[label]] += first[:, shelves[shelf]].toarray()[:, 0]
        topics /= np.maximum(np.linalg.norm(topics, axis=1, keepdims=True), 1e-9)
        return topics @ self.series.labels.toarray().T

    def series_for_books(self) -> np.ndarray:
        found = self.readers @ self.reach.T
        found = found / found.max()
        topics = 0.02 * _top(self.topics)
        linked = np.where(found > 0, found + topics, 0)
        # Books that share no readers with any manga go by topic, the better known series first.
        alone = ~(found > 0).any(axis=1)
        reach = self.series.numbers["reach"]
        linked[alone] = topics[alone] * reach / reach.max()
        return linked

    def books_for_series(self) -> np.ndarray:
        works = self.data.works
        shown = ~works.hidden
        by_readers = _top((self.readers @ self.reach.T).T * shown)
        known = np.minimum(1, np.log1p(works.popularity) / 9)
        return (by_readers + TOPIC_WEIGHT * _top(self.topics.T * shown) * known).astype(np.float32) * shown

    def check(self) -> None:
        """Readers of both who taught none of this: one half of their shelf has to find the other."""
        data, works = self.data, self.data.works
        column = {row: i for i, row in enumerate(self.rated)}
        people = []
        for reader, _ in data.splits["val"] + data.splits["rank"]:
            row = data.ratings[reader]
            loved = row.indices[row.data >= LOVED]
            manga = np.unique([column[self.volumes[book]] for book in loved if book in self.volumes])
            prose = np.unique(works.work_of[[book for book in loved if book not in self.volumes]].astype(int))
            prose = prose[~works.hidden[prose]]
            if len(manga) and len(prose) >= 5:
                people.append((prose, manga))
        print(f"{len(people)} readers, {len(self.rated)} rated series")

        def score(rank, answer: int) -> Tuple[float, float]:
            hits = [np.isin(rank(person[1 - answer])[:6], person[answer]) for person in people]
            ideal = [DISCOUNT[: len(person[answer])].sum() for person in people]
            return np.mean([h.any() for h in hits]), np.mean(
                [(h * DISCOUNT).sum() / i for h, i in zip(hits, ideal, strict=True)]
            )

        rated = self.readers
        back = self.books_for_series()[self.rated]
        best = np.argsort(-np.where(works.hidden, 0, works.popularity))
        known = np.argsort(-self._series_readers())
        for name, rank, answer in (
            ("books to series, most read", lambda _: known, 1),
            ("books to series, bridge", lambda shelf: np.argsort(-rated[shelf].sum(0)), 1),
            ("series to books, most read", lambda _: best, 0),
            ("series to books, bridge", lambda shelf: np.argsort(-back[shelf].sum(0)), 0),
        ):
            print(f"{name:28s} hit@6 {score(rank, answer)[0]:.3f}  ndcg@6 {score(rank, answer)[1]:.3f}")

    def _series_readers(self) -> np.ndarray:
        count = np.asarray(self.data.loved.sum(0)).ravel()
        total = np.zeros(len(self.rated))
        column = {row: i for i, row in enumerate(self.rated)}
        for book, row in self.volumes.items():
            total[column[row]] = max(total[column[row]], count[book])
        return total


def table(name: str, links: np.ndarray, size: int) -> Dict[str, np.ndarray]:
    top = np.argpartition(-links, size, axis=1)[:, :size]
    value = np.maximum(np.take_along_axis(links, top, 1), 0)
    scale = np.maximum(value.max(1), 1e-9) / 255
    return {
        f"{name}_column": top.astype(np.uint16),
        f"{name}_value": np.round(value / scale[:, None]).astype(np.uint8),
        f"{name}_scale": scale.astype(np.float32),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    bridge = Bridge()
    if parser.parse_args().check:
        bridge.check()
        return
    size = len(bridge.series)
    links = np.zeros((size, size), np.float32)
    links[np.arange(size)[:, None], bridge.index] = np.maximum(bridge.value, 0)
    manhwa = bridge.series.table.type.isin(["Manhwa", "Manhua"]).values
    links[np.ix_(manhwa, manhwa)] *= MANHWA_BONUS
    DATA.mkdir(exist_ok=True)
    np.savez_compressed(
        DATA / "series.npz",
        **table("series", links, 50),
        **table("from_books", bridge.series_for_books(), 40),
        **table("books", bridge.books_for_series(), 40),
        family=bridge.series.family.astype(np.int32),
    )
    print(f"series.npz {(DATA / 'series.npz').stat().st_size / 1e6:.1f} MB")


if __name__ == "__main__":
    main()
