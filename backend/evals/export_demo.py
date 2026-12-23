"""Write the frontend's backend-free demo data: the starter books, some well-known series, and the learned links.

python -m evals.export_demo
"""

from __future__ import annotations

import base64
import json
from pathlib import Path
from typing import Any, Dict, List, Tuple

import numpy as np

from app.recommender.learned.engine import Engine
from app.recommender.learned.library import SERIES, load_entries
from app.recommender.text import themes_of
from app.seed import load_catalog

OUTPUT = Path(__file__).parents[2] / "frontend" / "src" / "demo" / "catalog.json"
NEIGHBORS, ACROSS = 20, 8
SHOWN = {"manga": 110, "manhwa": 60, "light novel": 15, "manhua": 5}
NO_COVER = 60  # places a title gives up for having no cover to show


def choose_series() -> List[Dict[str, Any]]:
    """The most read of each kind, preferring those with a cover."""
    chosen: List[Dict[str, Any]] = []
    for kind, count in SHOWN.items():
        ranked = enumerate(entry for entry in load_entries() if entry["kind"] == kind)
        ordered = sorted(ranked, key=lambda item: item[0] + NO_COVER * ("cover_image_url" not in item[1]))
        chosen += [entry for _, entry in ordered[:count]]
    return chosen


def links(engine: Engine, titles: List[Dict[str, Any]]) -> Tuple[np.ndarray, np.ndarray]:
    """(how strongly each title leads to each other one, how alike two titles are in percent)."""
    size = len(titles)
    places = [engine.place({**title, "_id": title["id"]}) for title in titles]
    series = np.array([place.is_series for place in places])
    numbers = np.array([place.number for place in places])
    books, comics = np.flatnonzero(~series), np.flatnonzero(series)
    model, column = engine.books, {int(engine.books.work_of[numbers[i]]): i for i in np.flatnonzero(~series)}
    only = np.zeros(model.works, dtype=bool)
    only[list(column)] = True

    strength = np.zeros((size, size), np.float32)
    for row in books:
        works, score, _ = model.standard(numbers[[row]], only)
        strength[row, [column[work] for work in works.tolist()]] = np.maximum(score, 0)
    for row in comics:
        found = engine.series.like(numbers[[row]], np.ones(1))[0][numbers[comics]]
        strength[row, comics] = 3 * found / max(found.max(), 1e-9)
    # Across, a strong link counts for half: there is less to go on.
    for row in books:
        found = engine.series.for_books(model.work_of[numbers[[row]]], np.ones(1))[0][numbers[comics]]
        strength[row, comics] = 1.5 * found / max(found.max(), 1e-9)
    for row in comics:
        found = engine.series.books_for(numbers[[row]], np.ones(1))[0][model.work_of[numbers[books]]]
        strength[row, books] = 1.5 * found / max(found.max(), 1e-9)
    np.fill_diagonal(strength, 0)

    alike = np.full((size, size), -1.0)
    alike[np.ix_(books, books)] = np.corrcoef(model.tastes(numbers[books]))
    leads = strength[np.ix_(comics, comics)] + 3 * np.eye(len(comics))
    alike[np.ix_(comics, comics)] = np.corrcoef(leads)
    return strength, np.clip(np.round(alike * 100), -100, 100).astype(np.int8)


def main() -> None:
    engine = Engine()
    if not engine.load():
        raise SystemExit("the learned recommender is unavailable")
    titles = [{**book, "kind": "book"} for book in load_catalog()] + choose_series()
    while True:
        series = np.array([title["kind"] in SERIES for title in titles])
        strength, alike = links(engine, titles)
        # The full library has company for every series; this small selection leaves some with almost none.
        lonely = series & ((strength[:, series] > 0).sum(axis=1) < 4)
        if not lonely.any():
            break
        titles = [title for title, alone in zip(titles, lonely, strict=True) if not alone]
    # Alike titles are one taste. Signed bytes for each pair (row < column) in catalogue order.
    taste = base64.b64encode(alike[np.triu_indices(len(titles), 1)].tobytes()).decode()

    exported = []
    for row, title in enumerate(titles):
        mine = {theme.lower() for theme in themes_of(title)}
        neighbors = []
        for same, count in ((True, NEIGHBORS), (False, ACROSS)):
            score = np.where((series == series[row]) == same, strength[row], 0)
            for i in np.argsort(-score, kind="stable")[:count]:
                if score[i] > 0:
                    shared = [theme for theme in themes_of(titles[i]) if theme.lower() in mine]
                    neighbors.append(
                        {"id": titles[i]["id"], "score": round(float(score[i]), 2), "shared_themes": shared}
                    )
                    share = None if series[row] or series[i] else engine.share(title, titles[i])
                    if share:
                        neighbors[-1]["share"] = share
        exported.append({
            **{field: title.get(field) for field in ("id", "title", "author")},
            "kind": title["kind"],
            "total_pages": title.get("chapters") if series[row] else title.get("total_pages"),
            **{field: title.get(field) for field in ("published_year", "categories", "description", "cover_image_url")},
            "neighbors": neighbors,
        })  # fmt: skip
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    demo = {"model": "learned", "taste": taste, "books": exported}
    OUTPUT.write_text(json.dumps(demo, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    print(f"{len(exported)} titles -> {OUTPUT}")


if __name__ == "__main__":
    main()
