"""library.json.gz: the titles the models can suggest, and checksums of everything the app loads.

    python -m training.library --covers    # look up covers at Open Library first (an hour, politely)
    python -m training.library

Facts and labels only. No publisher's or site's description is copied.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import re
import time
import urllib.parse
import urllib.request
from typing import Any, Dict, List, Optional

import numpy as np

from app.recommender.learned.library import DATA
from app.seed import load_catalog
from training.books_data import BACKEND, BOOKS, WORK, Data
from training.series_data import Series, squash

COVER = "https://covers.openlibrary.org/b/id/{}-L.jpg"
KINDS = {
    "Manga": "manga", "One-shot": "manga", "Manhwa": "manhwa", "Manhua": "manhua",
    "Light Novel": "light novel", "Novel": "light novel",
}  # fmt: skip
GENRES = {"Sci-Fi": "Science Fiction", "Suspense": "Thriller", "Avant Garde": "Avant-garde", "Award Winning": None}
THEMES = {
    "CGDCT": "cute girls doing cute things", "Iyashikei": "soothing slice of life", "Mahou Shoujo": "magical girls",
    "Love Polygon": "love triangle", "Love Status Quo": "slow-burn romance", "High Stakes Game": "high-stakes games",
    "Strategy Game": "strategy games", "Video Game": "video games", "Showbiz": "show business",
    "Childcare": "raising children", "Anthropomorphic": "talking animals", "Idols (Female)": "idols",
    "Idols (Male)": "idols", "Super Power": "superpowers", "Adult Cast": None,
}  # fmt: skip


def _get(url: str) -> Any:
    request = urllib.request.Request(url, headers={"User-Agent": "book-catalog-script/1.0"})
    for attempt in range(5):
        try:
            with urllib.request.urlopen(request, timeout=40) as response:
                return json.load(response)
        except (OSError, ValueError):
            time.sleep(2 + 3 * attempt)
    return None


def _saved(name: str) -> Dict[str, int]:
    path = WORK / name
    return json.loads(path.read_text()) if path.exists() else {}


def book_covers(data: Data) -> None:
    """Open Library cover number per book, by ISBN. 0 means it has none."""
    found = _saved("book_covers.json")
    isbn = {str(i + 1): str(code).zfill(10) for i, code in enumerate(data.books.isbn) if isinstance(code, str)}
    wanted = [book for book in isbn if book not in found]
    for start in range(0, len(wanted), 30):
        batch = wanted[start : start + 30]
        keys = ",".join(f"ISBN:{isbn[book]}" for book in batch)
        reply = _get(f"https://openlibrary.org/api/books?format=json&jscmd=viewapi&bibkeys={keys}")
        if reply is None:
            continue
        for book in batch:
            thumbnail = reply.get(f"ISBN:{isbn[book]}", {}).get("thumbnail_url") or ""
            number = re.search(r"/id/(\d+)-", thumbnail)
            found[book] = int(number[1]) if number else 0
        (WORK / "book_covers.json").write_text(json.dumps(found))
        time.sleep(1.2)


def series_covers(series: Series, limit: int = 2000) -> None:
    """The same for the best-known series, by exact title and author."""
    found = _saved("series_covers.json")
    table = series.table
    popular = list(dict.fromkeys([*table.index[:1500], *table.index[table.type == "Manhwa"][:500]]))
    for row in popular[:limit]:
        entry = table.loc[row]
        if entry.mal_id in found:
            continue
        names = [name for name in (entry.title_english, entry.title) if isinstance(name, str) and name]
        query = urllib.parse.urlencode({"title": names[0], "limit": 12, "fields": "title,author_name,cover_i"})
        reply = _get(f"https://openlibrary.org/search.json?{query}")
        if reply is None:
            continue
        surnames = [squash(author.split(",")[0]) for author in entry.authors]
        found[entry.mal_id] = 0
        for match in reply["docs"]:
            title = squash(re.sub(r"[,:(]?\s*(vol(ume)?\.?|#)\s*\d+.*$", "", match.get("title", ""), flags=re.I))
            author = squash(" ".join(match.get("author_name") or []))
            same = title in {squash(name) for name in names} and any(name and name in author for name in surnames)
            if same and match.get("cover_i", 0) > 0:
                found[entry.mal_id] = match["cover_i"]
                break
        (WORK / "series_covers.json").write_text(json.dumps(found))
        time.sleep(0.8)


def _known(entry: Dict[str, Any]) -> Dict[str, Any]:
    return {key: value for key, value in entry.items() if value not in (None, 0, [], "")}


def _number(value: float) -> Optional[int]:
    return int(value) if value == value and value > 0 else None


def books(data: Data) -> List[Dict[str, Any]]:
    fixture = json.loads((BACKEND / "evals" / "fixtures" / "goodbooks_seed.json").read_text())["goodbooks_ids"]
    seeds = {fixture[book["id"]] - 1: book for book in load_catalog()}
    covers, pages = _saved("book_covers.json"), _saved("book_pages.json")
    loved, table = np.asarray(data.loved.sum(0)).ravel(), data.books
    entries = []
    for book in np.argsort(-loved, kind="stable"):
        if data.works.hidden_books[book]:
            continue
        cover = covers.get(str(book + 1))
        entry = {
            "id": f"gb_{book + 1}", "number": int(book), "kind": "book", "title": table.title[book],
            "author": ", ".join(re.sub(r"\s+", " ", name).strip() for name in table.authors[book].split(",")[:2]),
            "published_year": int(table.year[book]) if table.year[book] == table.year[book] else None,
            "total_pages": pages.get(str(book + 1)), "cover_image_url": COVER.format(cover) if cover else None,
            "categories": table.genres[book], "themes": table.themes[book],
        }  # fmt: skip
        checked = {k: v for k, v in seeds.get(book, {}).items() if v is not None and k in {*entry, "published_year"}}
        entries.append(_known({**entry, **checked}))
    return entries


def _western(name: str) -> str:
    """ "Urasawa, Naoki" to "Naoki Urasawa"."""
    parts = [part.strip() for part in name.split(",")]
    return " ".join(reversed(parts)) if len(parts) == 2 else name


def series_entries(series: Series) -> List[Dict[str, Any]]:
    covers, entries = _saved("series_covers.json"), []
    for row in series.table.itertuples():
        title = row.title_english if isinstance(row.title_english, str) and row.title_english else row.title
        names = dict.fromkeys([row.title, *row.aliases])
        genres = [genre for genre in (GENRES.get(name, name) for name in row.genres) if genre]
        themes = [THEMES.get(name, name.lower() if name != "Isekai" else "isekai") for name in row.themes]
        demographic = [row.demographic.lower()] if row.demographic else []
        cover = covers.get(row.mal_id)
        entries.append(_known({
            "id": f"mal_{row.mal_id}", "number": int(row.Index), "kind": KINDS[row.type], "title": title,
            "author": ", ".join(_western(name) for name in row.authors[:2]) or "Unknown Author",
            "published_year": _number(series.numbers["year"][row.Index]) if row.published_from else None,
            "chapters": _number(row.chapters), "volumes": _number(row.volumes),
            "aliases": [name for name in names if name != title and name.isascii() and len(name) > 2][:4],
            "cover_image_url": COVER.format(cover) if cover else None,
            "categories": (genres or row.themes[:1])[:4],
            "themes": [*[*dict.fromkeys(theme for theme in themes if theme)][:6], *demographic],
        }))  # fmt: skip
    return entries


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--covers", action="store_true")
    data, series = Data(), Series()
    if parser.parse_args().covers:
        book_covers(data)
        series_covers(series)
    entries = [*books(data), *series_entries(series)]
    raw = json.dumps(entries, ensure_ascii=False, separators=(",", ":")).encode()
    DATA.mkdir(exist_ok=True)
    (DATA / "library.json.gz").write_bytes(gzip.compress(raw, 9, mtime=0))
    names = ("books.npz", "library.json.gz", "series.npz")
    sums = {name: hashlib.sha256((DATA / name).read_bytes()).hexdigest() for name in names}
    (DATA / "checksums.json").write_text(json.dumps(sums, indent=2) + "\n")
    print(f"{len(entries)} titles of {BOOKS + len(series)}, {len(raw) / 1e6:.1f} MB before compression")


if __name__ == "__main__":
    main()
