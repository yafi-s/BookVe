"""Write the frontend's backend-free demo data from the seed catalogue and the real model.

    python -m evals.export_demo
"""
from __future__ import annotations

import base64
import json
from pathlib import Path

import numpy as np

from app.recommender import lexical, ranking
from app.recommender.embedder import MODEL, embedder
from app.recommender.text import document, themes_of
from app.seed import load_catalog

OUTPUT = Path(__file__).parents[2] / "frontend" / "src" / "demo" / "catalog.json"
NEIGHBORS = 20
FIELDS = ("id", "title", "author", "total_pages", "published_year", "categories", "description")


def main() -> None:
    if not embedder.load():
        raise SystemExit("model unavailable; run: python -m app.recommender.embedder")
    books = load_catalog()
    vectors = embedder.embed([document(book) for book in books])
    # The same evidence the API ranks with, less the popularity prior: how unusually close
    # each book is to this one. Scores are in standard deviations.
    lexical_scores, semantic = lexical.similarity(books, books), vectors @ vectors.T
    for matrix in (lexical_scores, semantic):
        np.fill_diagonal(matrix, np.nan)
    evidence = ranking.blend(lexical_scores, semantic)
    # How alike two books rank the catalogue, which is what groups a shelf into tastes: percent, as
    # signed bytes, for each pair (row < column) in catalogue order.
    alike = np.clip(np.round(np.corrcoef(evidence) * 100), -100, 100).astype(np.int8)
    taste = base64.b64encode(alike[np.triu_indices(len(books), 1)].tobytes()).decode()
    np.fill_diagonal(evidence, -np.inf)

    exported = []
    for row, book in enumerate(books):
        mine = {theme.lower() for theme in themes_of(book)}
        neighbors = [
            {
                "id": books[i]["id"],
                "score": round(float(evidence[row, i]), 3),
                "shared_themes": [theme for theme in themes_of(books[i]) if theme.lower() in mine],
            }
            for i in np.argsort(-evidence[row], kind="stable")[:NEIGHBORS]
        ]
        exported.append({
            **{field: book[field] for field in FIELDS},
            "cover_image_url": book.get("cover_image_url"),
            "neighbors": neighbors,
        })
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    demo = {"model": MODEL, "taste": taste, "books": exported}
    OUTPUT.write_text(json.dumps(demo, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    print(f"{len(exported)} books -> {OUTPUT}")


if __name__ == "__main__":
    main()
