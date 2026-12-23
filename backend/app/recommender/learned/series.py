"""Manga, manhwa, manhua and light novels, and the links between them and books.

The pair model in training/series_ranker.py is slow to run for every pair but its answer does not
depend on the reader, so what ships is each title's strongest links.
"""

from __future__ import annotations

from typing import Mapping, Tuple

import numpy as np


class LinkTable:
    """A sparse matrix with the same number of entries in every row, stored in eight bits."""

    def __init__(self, arrays: Mapping[str, np.ndarray], name: str, columns: int) -> None:
        self._column = arrays[name + "_column"].astype(np.int64)
        self._value = arrays[name + "_value"]
        self._scale = arrays[name + "_scale"]
        self._columns = columns

    def rows(self, rows: np.ndarray) -> np.ndarray:
        dense = np.zeros((len(rows), self._columns), dtype=np.float32)
        dense[np.arange(len(rows))[:, None], self._column[rows]] = self._value[rows] * self._scale[rows][:, None]
        return dense


class SeriesModel:
    def __init__(self, arrays: Mapping[str, np.ndarray], works: int) -> None:
        self.family = arrays["family"]
        size = len(self.family)
        self._to_series = LinkTable(arrays, "series", size)
        self._to_books = LinkTable(arrays, "books", works)
        self._from_books = LinkTable(arrays, "from_books", size)

    def like(self, shelf: np.ndarray, weights: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
        """Score of every series for these series, and the links the score is made of."""
        links = self._to_series.rows(shelf)
        links[:, np.isin(self.family, self.family[shelf])] = 0  # a spin-off is not a discovery
        return weights @ links, links

    def for_books(self, works: np.ndarray, weights: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
        """Series for a shelf of books."""
        links = self._from_books.rows(works)
        return weights @ links, links

    def books_for(self, shelf: np.ndarray, weights: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
        """Books (as work numbers) for a shelf of series."""
        links = self._to_books.rows(shelf)
        return weights @ links, links
