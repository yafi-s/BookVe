"""The learned recommender: picks titles for a shelf from the trained models, with the links behind each pick."""

from __future__ import annotations

import hashlib
import json
import logging
from typing import Any, Dict, List, NamedTuple, Optional, Sequence

import numpy as np

from app.recommender.learned.books import BookModel
from app.recommender.learned.library import DATA, Library, Place, load_entries
from app.recommender.learned.series import SeriesModel

logger = logging.getLogger(__name__)


class Suggestion(NamedTuple):
    id: str
    rows: List[int]  # shelf rows that were scored
    links: np.ndarray  # strength of the link from each of those rows
    reader_share: Optional[int]  # % of readers who loved the strongest of those books and also this one


class Engine:
    def __init__(self) -> None:
        self.ready = False

    def load(self) -> bool:
        """Read the trained files. A file that does not match its checksum is not used."""
        try:
            expected = json.loads((DATA / "checksums.json").read_text())
            for name, digest in expected.items():
                if hashlib.sha256((DATA / name).read_bytes()).hexdigest() != digest:
                    raise ValueError(f"{name} does not match its checksum")
            self.library = Library(load_entries())
            with np.load(DATA / "books.npz") as arrays:
                self.books = BookModel(arrays)
                self.shares = arrays["knn_share"]
            with np.load(DATA / "series.npz") as arrays:
                self.series = SeriesModel(arrays, self.books.works)
            self.ready = True
        except (OSError, ValueError, KeyError) as exc:
            logger.warning("Learned recommender unavailable: %s", exc)
            self.ready = False
        return self.ready

    def place(self, book: Dict[str, Any]) -> Optional[Place]:
        return self.library.place(book) if self.ready else None

    def suggest(
        self, places: Sequence[Optional[Place]], weights: np.ndarray, want_series: bool, depth: int
    ) -> List[Suggestion]:
        """Best first: ``depth`` books, or series if ``want_series``.

        From the shelf's titles of that kind if there are any, otherwise across: books for a shelf
        of manga, manga for a shelf of books.
        """
        same = [i for i, place in enumerate(places) if place and place.is_series == want_series]
        rows = same or [i for i, place in enumerate(places) if place]
        if not rows:
            return []
        numbers = np.array([places[i].number for i in rows])  # type: ignore[union-attr]
        if same and not want_series:
            return self._books(rows, numbers, weights[rows], depth)
        if same:
            score, links = self.series.like(numbers, weights[rows])
        elif want_series:
            score, links = self.series.for_books(self.books.work_of[numbers], weights[rows])
        else:
            score, links = self.series.books_for(numbers, weights[rows])
        found = []
        for number in np.argsort(-score, kind="stable"):
            if score[number] <= 0 or len(found) == depth:
                break
            title = number if want_series else self.books.a["representative"][number]
            if int(title) in self.library.ids[want_series]:
                found.append(Suggestion(self.library.ids[want_series][int(title)], rows, links[:, number], None))
        return found

    def _books(self, rows: List[int], numbers: np.ndarray, weights: np.ndarray, depth: int) -> List[Suggestion]:
        found = []
        for choice in self.books.choose(numbers, weights, depth):
            title = int(self.books.a["representative"][choice.work])
            if title not in self.library.ids[False]:
                continue
            closest = choice.rows[int(np.argmax(choice.links))]
            share = self._share(int(numbers[closest]), choice.work)
            found.append(
                Suggestion(self.library.ids[False][title], [rows[i] for i in choice.rows], choice.links, share)
            )
        return found

    def share(self, loved: Dict[str, Any], suggested: Dict[str, Any]) -> Optional[int]:
        """Percent of the readers who loved one book who also loved the other."""
        one, other = self.place(loved), self.place(suggested)
        if one is None or other is None or one.is_series or other.is_series:
            return None
        return self._share(one.number, int(self.books.work_of[other.number]))

    def _share(self, book: int, work: int) -> Optional[int]:
        at = np.flatnonzero(self.books.a["knn_work"][book] == work)
        return int(self.shares[book, at[0]]) or None if len(at) else None


engine = Engine()
