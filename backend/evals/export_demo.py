"""Write the frontend's backend-free demo data: the starter books, some well-known series, and the learned links.

python -m evals.export_demo
"""

from __future__ import annotations

import base64
import json
from pathlib import Path
from typing import Any, Dict, List

import numpy as np

from app.recommender.learned.engine import Engine
from app.recommender.learned.library import SERIES, load_entries
from app.recommender.text import themes_of
from app.seed import load_catalog

OUTPUT = Path(__file__).parents[2] / "frontend" / "src" / "demo" / "catalog.json"
NEIGHBORS, ACROSS = 20, 8
# The most read of each kind that have a cover to show, or any for manhwa, where few do.
SHOWN = {"manga": 60, "manhwa": 40, "light novel": 12, "manhua": 4}


def choose_series() -> List[Dict[str, Any]]:
    chosen: List[Dict[str, Any]] = []
    for kind, count in SHOWN.items():
        of_kind = [entry for entry in load_entries() if entry["kind"] == kind]
        covered = [entry for entry in of_kind if entry.get("cover_image_url")]
        bare = [entry for entry in of_kind[:count] if not entry.get("cover_image_url")]
        chosen += (covered[:count] if kind == "manga" else [*covered[: count // 2], *bare])[:count]
    return chosen


def links(engine: Engine, titles: List[Dict[str, Any]]) -> np.ndarray:
    """How strongly each title leads to each other one. 0 where the models see nothing."""
    size = len(titles)
    places = [engine.place({**title, "_id": title["id"]}) for title in titles]
    column = {title["id"]: i for i, title in enumerate(titles)}
    matrix = np.zeros((size, size), np.float32)
    for row, place in enumerate(places):
        for want_series in (False, True):
            found = engine.suggest([place], np.ones(1), want_series, depth=4000)
            hits = [column[item.id] for item in found if item.id in column and item.id != titles[row]["id"]]
            # The order is what the models are trained to get right, so the order is what is exported.
            matrix[row, hits] = 3 * 0.9 ** np.arange(len(hits))
    return matrix


def main() -> None:
    engine = Engine()
    if not engine.load():
        raise SystemExit("the learned recommender is unavailable")
    titles = [{**book, "kind": "book"} for book in load_catalog()] + choose_series()
    series = np.array([title["kind"] in SERIES for title in titles])
    strength = links(engine, titles)

    # How alike two titles are in what they lead to, which is what groups a shelf into tastes: percent, as
    # signed bytes, for each pair (row < column) in catalogue order.
    own = strength + 3 * np.eye(len(titles), dtype=np.float32)
    unit = own / np.linalg.norm(own, axis=1, keepdims=True)
    alike = np.where(series[:, None] == series, np.clip(np.round(unit @ unit.T * 100), 0, 100), -100).astype(np.int8)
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
