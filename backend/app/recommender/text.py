"""How a book is identified and turned into text, shared by every ranker."""
from __future__ import annotations

import html
import re
import unicodedata
from functools import lru_cache
from typing import Any, Dict, List, Tuple

# Shelf labels too broad to be evidence that two books are alike.
GENERIC = {"fiction", "nonfiction", "general", "books", "literary collections", "juvenile fiction"}
# Whom a magazine is sold to says nothing about the story.
GENERIC |= {"shounen", "shoujo", "seinen", "josei", "kids"}

_ARTICLES = re.compile(r"^(the|a|an) ")
_BRACKETS = re.compile(r"\s*[(\[].*?[)\]]")
_TAGS = re.compile(r"<[^>]+>")


def fold(text: str) -> str:
    ascii_text = unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode()
    folded = re.sub(r"[^a-z0-9]+", " ", ascii_text.lower()).strip()
    # Titles in other scripts fold to nothing; keep them distinguishable.
    return folded or (text or "").strip().lower()


def work_key(book: Dict[str, Any]) -> Tuple[str, str]:
    """Same key for every edition of a work: title without series or subtitle, author surname."""
    return _work_key(book.get("title") or "", book.get("author") or "")


@lru_cache(maxsize=8192)
def _work_key(title: str, author: str) -> Tuple[str, str]:
    bare = _BRACKETS.sub("", title) or title
    bare = _ARTICLES.sub("", fold(bare.split(":")[0] or bare))
    surname = (fold(author.split(",")[0]).split() or [""])[-1]
    return bare, surname


def themes_of(book: Dict[str, Any]) -> List[str]:
    """Themes and genres in display form, without duplicates or generic shelves.

    Google Books returns paths such as "Fiction / Science Fiction / General".
    """
    seen, result = set(), []
    for raw in [*(book.get("themes") or []), *(book.get("categories") or [])]:
        for part in str(raw).split(" / "):
            key = part.strip().lower()
            if key and key not in GENERIC and key not in seen:
                seen.add(key)
                result.append(part.strip())
    return result


def plain_text(description: str) -> str:
    """The first 600 characters without markup (Google and AniList send HTML)."""
    return " ".join(html.unescape(_TAGS.sub(" ", description)).split())[:600]


def document(book: Dict[str, Any]) -> str:
    """What the embedding model reads."""
    parts = [
        f"{book.get('title') or ''} by {book.get('author') or 'unknown'}.",
        f"{', '.join(themes_of(book))}.",
        plain_text(book.get("description") or ""),
    ]
    return " ".join(part for part in parts if part.strip(" ."))
