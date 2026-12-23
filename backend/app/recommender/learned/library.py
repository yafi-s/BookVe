"""The titles the learned models know, and how a book on a shelf is matched to one of them."""

from __future__ import annotations

import gzip
import json
import re
from pathlib import Path
from typing import Any, Dict, List, NamedTuple, Optional, Tuple

from app.recommender.text import fold, work_key

DATA = Path(__file__).parent / "trained"
COMICS = ("manga", "manhwa", "manhua")
SERIES = (*COMICS, "light novel")

# "Solo Leveling, Vol. 3 (comic)" and "One Piece 12" are volumes of a series.
_VOLUME = re.compile(r"[\s,:(\-]*\b(?:vol(?:ume)?|chapter|ch|tome|book)?\.?\s*#?\d{1,3}\b.*$", re.IGNORECASE)
_COMIC_SHELF = re.compile(r"comic|manga|graphic|light novel|webtoon", re.IGNORECASE)


class Place(NamedTuple):
    is_series: bool
    number: int  # the row of the title in the arrays of its model


class Library:
    def __init__(self, entries: List[Dict[str, Any]]) -> None:
        self.ids: Tuple[Dict[int, str], Dict[int, str]] = ({}, {})
        self._by_id: Dict[str, Place] = {}
        self._by_work: Dict[Tuple[str, str], Place] = {}
        self._by_title: Dict[str, Tuple[Place, frozenset]] = {}
        for entry in entries:
            place = Place(entry["kind"] in SERIES, entry["number"])
            self.ids[place.is_series][place.number] = entry["id"]
            self._by_id[entry["id"]] = place
            if place.is_series:
                names = frozenset(fold(entry["author"]).split())
                for title in (entry["title"], *entry.get("aliases", ())):
                    self._by_title.setdefault(fold(title), (place, names))  # entries come most read first
            else:
                self._by_work.setdefault(work_key(entry), place)

    def place(self, book: Dict[str, Any]) -> Optional[Place]:
        known = self._by_id.get(book.get("_id") or "") or self._by_work.get(work_key(book))
        return known or self._series(book)

    def _series(self, book: Dict[str, Any]) -> Optional[Place]:
        title = book.get("title") or ""
        found = self._by_title.get(fold(title)) or self._by_title.get(fold(_VOLUME.sub("", title)))
        if not found:
            return None
        place, names = found
        # "Monster" is a manga and also several novels: the title alone is not enough.
        same_author = bool(names & set(fold(book.get("author") or "").split()))
        a_comic = bool(book.get("is_webnovel")) or any(_COMIC_SHELF.search(c) for c in book.get("categories") or [])
        return place if same_author or a_comic else None


def load_entries() -> List[Dict[str, Any]]:
    with gzip.open(DATA / "library.json.gz", "rt", encoding="utf-8") as file:
        return json.load(file)
