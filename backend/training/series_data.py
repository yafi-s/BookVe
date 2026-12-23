"""Manga, manhwa, manhua and light novels, and which of them readers recommend to each other.

    python -m training.series_data          # downloads both sets (110 MB), embeds the synopses

* Titles, genres, themes and synopses: LeData/media-metadata-jikan-manga (CC0).
* Votes: ayan4m1/myanimelist-recommendations (MIT), "120 people say Samurai Champloo is similar to
  Cowboy Bebop". They are about anime; most anime adapt a series, so a vote between two shows is
  moved to the two works they come from, matched by title.

The synopses are only read to make features. They are not stored in the app.
"""

from __future__ import annotations

import collections
import json
import re
import unicodedata
import urllib.request
from functools import cached_property
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import numpy as np
import pandas as pd
import scipy.sparse as sp

from training.books_data import WORK

HUB = "https://huggingface.co/datasets/"
METADATA = HUB + "LeData/media-metadata-jikan-manga/resolve/main/"
VOTES = HUB + "ayan4m1/myanimelist-recommendations/resolve/main/shows.json"
SEED = 20261225

EXPLICIT = {"Hentai", "Erotica", "Ecchi", "Magical Sex Shift"}
_EXPLICIT_TEXT = (
    r"\b(?:loli|shota|incest|rape[ds]?|raping|sex slave|sexual(?:ly)? (?:abuse|assault)|prostitut\w*|aphrodisiac"
    r"|porn\w*|smut|sex friend|sexual relationship|have sex|having sex|erotic)\b"
)
# "Attack on Titan Season 3 Part 2" is still Attack on Titan.
_SEASON = re.compile(
    r"(\s*[:\-]?\s*(\d+(st|nd|rd|th) season|season \d+|(the )?final season|part \d+|movie.*|specials?|ova|\(tv\)"
    r"|\(\d{4}\)|second season|ii+|2|3))+\s*$",
    re.I,
)
_CREDIT = re.compile(r"\(Source.*?\)|\[Written.*?\]")


def squash(text: Optional[str]) -> str:
    return re.sub(r"[\W_]+", "", unicodedata.normalize("NFKD", text or "").lower())


def _list(value) -> List[str]:
    return [] if value is None else [str(item) for item in value]


def _family(title: str) -> str:
    """The first words of a title, shared by a series and its spin-offs."""
    plain = unicodedata.normalize("NFKD", title).lower()
    return " ".join(re.findall(r"\w+", re.split(r"[:\-–~(]| the | gaiden| side", plain)[0])[:3])


def _unit_rows(rows: List[List[str]]) -> Tuple[sp.csr_matrix, Dict[str, int]]:
    """Labels as unit vectors in which rare labels weigh more."""
    matrix, column = _flags(rows)
    matrix = (matrix @ sp.diags(np.log((len(rows) + 1) / (np.asarray(matrix.sum(0)).ravel() + 1)))).tocsr()
    length = np.sqrt(np.asarray(matrix.multiply(matrix).sum(1)).ravel())
    return (sp.diags(1 / np.maximum(length, 1e-9)) @ matrix).tocsr().astype(np.float32), column


def _flags(rows: List[List[str]]) -> Tuple[sp.csr_matrix, Dict[str, int]]:
    column: Dict[str, int] = {}
    pairs = [
        (i, column.setdefault(label, len(column))) for i, labels in enumerate(rows) for label in dict.fromkeys(labels)
    ]
    at = tuple(np.array(pairs).T)
    return sp.csr_matrix((np.ones(len(pairs), np.float32), at), shape=(len(rows), len(column))), column


class Series:
    """The titles, most read first, with everything the models look at."""

    @cached_property
    def table(self) -> pd.DataFrame:
        table = pd.read_parquet(WORK / "manga.parquet")
        table = table[(table.members >= 700) & (table.type != "Doujinshi") & table.approved].drop_duplicates("mal_id")
        labels = [set(_list(a)) | set(_list(b)) for a, b in zip(table.genres, table.themes, strict=True)]
        fit = np.array([bool(found) and not found & EXPLICIT for found in labels])
        fit &= ~table.synopsis.fillna("").str.contains(_EXPLICIT_TEXT, case=False).values & table.score.notna().values
        table = table[fit].sort_values("members", ascending=False)
        # Manhwa and manhua have fewer readers there, so they are let in earlier.
        table = table[(table.members >= 1500) | table.type.isin(["Manhwa", "Manhua"])].reset_index(drop=True)
        for name in ("genres", "themes", "authors", "serializations", "aliases"):
            table[name] = [_list(value) for value in table[name]]
        table["demographic"] = [(_list(value) + [""])[0] for value in table.demographics]
        return table

    def __len__(self) -> int:
        return len(self.table)

    @cached_property
    def _labels(self) -> Tuple[sp.csr_matrix, Dict[str, int]]:
        t = self.table
        return _unit_rows(
            [a + b + [d] if d else a + b for a, b, d in zip(t.genres, t.themes, t.demographic, strict=True)]
        )

    @property
    def labels(self) -> sp.csr_matrix:
        return self._labels[0]

    @property
    def label_column(self) -> Dict[str, int]:
        return self._labels[1]

    @cached_property
    def authors(self) -> sp.csr_matrix:
        return _flags(self.table.authors.tolist())[0]

    @cached_property
    def magazines(self) -> sp.csr_matrix:
        return _flags(self.table.serializations.tolist())[0]

    @cached_property
    def numbers(self) -> Dict[str, np.ndarray]:
        t = self.table
        return {name: np.asarray(value, dtype=np.float32) for name, value in {
            "year": pd.to_numeric(t.published_from.str[:4], errors="coerce").fillna(2012),
            "reach": np.log1p(t.members),
            "score": t.score,
            "length": np.log1p(t.chapters.fillna(0)),
            "prose": t.type.isin(["Light Novel", "Novel"]),
        }.items()}  # fmt: skip

    @cached_property
    def family(self) -> np.ndarray:
        return pd.factorize(np.array([_family(title) for title in self.table.title], dtype=object))[0]

    @cached_property
    def text(self) -> np.ndarray:
        """Embeddings of the labels and synopsis."""
        return np.load(WORK / "series_text.npy")

    @cached_property
    def votes(self) -> sp.csr_matrix:
        """Titles x titles: how many people recommended one to those who liked the other."""
        by_title: Dict[str, int] = {}
        t = self.table
        for row, names in enumerate(zip(t.title, t.title_english, t.aliases, strict=True)):
            for name in dict.fromkeys([names[0], names[1], *names[2]]):
                if isinstance(name, str) and len(squash(name)) > 2:
                    by_title.setdefault(squash(name), row)  # the most read work keeps a shared title

        def work(show: str) -> Optional[int]:
            for name in (show, _SEASON.sub("", show), show.split(":")[0]):
                if len(squash(name)) > 2 and squash(name) in by_title:
                    return by_title[squash(name)]
            return None

        pairs: Dict[Tuple[int, int], int] = collections.Counter()
        known: Dict[str, Optional[int]] = {}
        for row in json.loads((WORK / "shows.json").read_text()):
            said = row["messages"][1]["content"]
            # The first form also copes with titles that contain quotation marks.
            other = re.search(r'say the anime "(.*?)" is a similar', said) or re.search(r'the anime "(.*?)"', said)
            if not other:
                continue
            a, b = (known.setdefault(show, work(show)) for show in (row["show"], other[1]))
            if a is not None and b is not None and a != b:
                pair = (min(a, b), max(a, b))
                pairs[pair] = max(pairs[pair], row["score"])
        at = np.array(list(pairs)).T
        votes = sp.csr_matrix((np.array(list(pairs.values()), np.float32), tuple(at)), shape=(len(self), len(self)))
        return (votes + votes.T).tocsr()


def _download(url: str, path: Path) -> None:
    if not path.exists():
        urllib.request.urlretrieve(url, path)


def _parquet() -> str:
    listing = HUB.replace("datasets/", "api/datasets/") + "LeData/media-metadata-jikan-manga/tree/main?recursive=true"
    with urllib.request.urlopen(listing) as response:
        return next(file["path"] for file in json.load(response) if file["path"].endswith(".parquet"))


def main() -> None:
    from app.recommender.embedder import embedder

    WORK.mkdir(parents=True, exist_ok=True)
    if not (WORK / "manga.parquet").exists():
        _download(METADATA + _parquet(), WORK / "manga.parquet")
    _download(VOTES, WORK / "shows.json")
    series = Series()
    if not embedder.load():
        raise SystemExit("model unavailable; run: python -m app.recommender.embedder")
    texts = []
    for genres, themes, synopsis in zip(
        series.table.genres, series.table.themes, series.table.synopsis.fillna(""), strict=True
    ):
        texts.append(f"{', '.join(genres + themes)}. {' '.join(_CREDIT.sub('', synopsis).split()[:110])}")
    vectors = np.zeros((len(texts), 384), np.float32)
    order = np.argsort([len(text) for text in texts])  # similar lengths together waste no padding
    for start in range(0, len(texts), 64):
        batch = order[start : start + 64]
        vectors[batch] = embedder.embed([texts[i] for i in batch])
    np.save(WORK / "series_text.npy", vectors)
    voted = np.diff(series.votes.indptr) > 0
    print(f"{len(series)} titles, {voted.sum()} with votes, {series.votes.nnz // 2} pairs")


if __name__ == "__main__":
    main()
