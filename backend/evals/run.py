"""Offline recommendation quality on held-out public ratings. No key, no database.

    python -m evals.run                 # development split, for tuning
    python -m evals.run --split test    # held-out split, for reporting

See evals/README.md for what this does and does not show.
"""
from __future__ import annotations

import argparse
import itertools
import json
import platform
from pathlib import Path
from typing import Any, Callable, Dict, List

import numpy as np

from app.recommender import lexical, ranking, service
from app.recommender.embedder import embedder
from app.recommender.text import document
from app.seed import load_catalog
from evals import baselines

FIXTURE = Path(__file__).parent / "fixtures" / "goodbooks_seed.json"
K = 6
SEED = 7
Book = Dict[str, Any]


def ndcg(ranked: List[str], relevant: set, k: int) -> float:
    gain = sum(1 / np.log2(i + 2) for i, book in enumerate(ranked[:k]) if book in relevant)
    ideal = sum(1 / np.log2(i + 2) for i in range(min(k, len(relevant))))
    return gain / ideal


def genre_variety(books: List[Book]) -> float:
    """1 minus the mean Jaccard overlap of genres between every pair shown."""
    genres = [set(b["categories"]) for b in books]
    return 1 - float(np.mean([len(a & b) / len(a | b) for a, b in itertools.combinations(genres, 2)]))


def systems(vectors: np.ndarray, position: Dict[str, int]) -> Dict[str, Callable[[List[Book], List[Book]], List[Book]]]:
    rng = np.random.default_rng(SEED)

    def pipeline(semantic: bool = True, words: bool = True, prior: bool = True, diverse: bool = True):
        def run(shelf: List[Book], candidates: List[Book]) -> List[Book]:
            rows = vectors[[position[b["_id"]] for b in [*shelf, *candidates]]] if semantic else None
            if words and prior and diverse:
                return [pick.book for pick in service.rank(shelf, candidates, rows, K)]  # exactly what is served
            similarity = rows[: len(shelf)] @ rows[len(shelf) :].T if semantic else None
            if words:
                evidence = ranking.blend(lexical.similarity(shelf, candidates), similarity)
            else:
                evidence = ranking.standardize(similarity)
            scores = ranking.score(shelf, candidates, evidence, ranking.PRIOR_WEIGHT if prior else 0.0)
            return [candidates[i] for i in np.argsort(-scores, kind="stable")]

        return run

    return {
        "random": lambda shelf, candidates: baselines.random_order(rng, candidates),
        "popularity": lambda shelf, candidates: baselines.popularity(candidates),
        "previous heuristic (v1)": baselines.previous_heuristic,
        "embeddings only": pipeline(words=False, prior=False, diverse=False),
        "lexical only": pipeline(semantic=False, prior=False, diverse=False),
        "embeddings + lexical": pipeline(prior=False, diverse=False),
        "served: lexical engine": pipeline(semantic=False),
        "served: local engine": pipeline(),
    }


def evaluate(split: str) -> Dict[str, Any]:
    if not embedder.load():
        raise SystemExit("model unavailable; run: python -m app.recommender.embedder")
    fixture = json.loads(FIXTURE.read_text())
    catalog = [{**book, "_id": book["id"]} for book in load_catalog()]
    # Shuffled once, so that no ranker gains from the order of the file when scores tie.
    np.random.default_rng(SEED).shuffle(catalog)
    position = {book["_id"]: i for i, book in enumerate(catalog)}
    vectors = embedder.embed([document(book) for book in catalog])

    per_user: Dict[str, np.ndarray] = {}
    table: Dict[str, Any] = {}
    for name, system in systems(vectors, position).items():
        rows, shown = [], set()
        for user in fixture[split]:
            shelf = [{**catalog[position[i]], "status": "Completed"} for i in user["shelf"]]
            candidates = ranking.eligible(shelf, catalog)
            ranked = system(shelf, candidates)[:K]
            ids, relevant = [b["_id"] for b in ranked], set(user["held_out"])
            shown.update(ids)
            rows.append((any(i in relevant for i in ids), ndcg(ids, relevant, K), genre_variety(ranked)))
        per_user[name] = np.array(rows, dtype=float)
        table[name] = {"catalogue_coverage": len(shown) / len(catalog)}

    users = len(fixture[split])
    resample = np.random.default_rng(SEED).integers(0, users, size=(2000, users))
    for name, values in per_user.items():
        means = values[resample].mean(axis=1)
        for column, metric in enumerate((f"hit_rate@{K}", f"ndcg@{K}", "genre_variety")):
            low, high = np.percentile(means[:, column], [2.5, 97.5])
            table[name][metric] = {"mean": values[:, column].mean(), "ci95": [low, high]}
    served = per_user["served: local engine"]
    differences = {}
    for other in ("popularity", "previous heuristic (v1)", "served: lexical engine"):
        delta = (served - per_user[other])[resample].mean(axis=1)[:, 1]
        low, high = np.percentile(delta, [2.5, 97.5])
        differences[other] = {"mean": (served - per_user[other])[:, 1].mean(), "ci95": [low, high]}
    return {
        "split": split,
        "users": users,
        "books": len(catalog),
        "mean_held_out": np.mean([len(u["held_out"]) for u in fixture[split]]),
        "model": embedder.version,
        "python": platform.python_version(),
        "systems": table,
        f"ndcg@{K}_gain_of_local_engine_over": differences,
    }


def rounded(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: rounded(v) for k, v in value.items()}
    if isinstance(value, list):
        return [rounded(v) for v in value]
    return round(float(value), 4) if isinstance(value, (float, np.floating)) else value


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--split", choices=["dev", "test"], default="dev")
    parser.add_argument("--json", type=Path, help="also write the full result here")
    parser.add_argument("--check", action="store_true", help="exit 1 unless the local engine beats v1 and random")
    args = parser.parse_args()
    result = rounded(evaluate(args.split))

    print(f"{result['users']} users, {result['books']} books, {args.split} split, 95% bootstrap intervals\n")
    print(f"| ranker | hit rate@{K} | nDCG@{K} | genre variety | catalogue shown |\n|---|---|---|---|---|")
    for name, row in result["systems"].items():
        cells = [
            f"{metric['mean']:.3f} ({metric['ci95'][0]:.3f} to {metric['ci95'][1]:.3f})"
            for metric in (row[f"hit_rate@{K}"], row[f"ndcg@{K}"])
        ]
        cells += [f"{row['genre_variety']['mean']:.2f}", f"{row['catalogue_coverage']:.0%}"]
        print(f"| {name} | {' | '.join(cells)} |")
    print(f"\nnDCG@{K} gain of the served local engine, paired by user:")
    for name, row in result[f"ndcg@{K}_gain_of_local_engine_over"].items():
        print(f"  over {name}: {row['mean']:+.3f} ({row['ci95'][0]:+.3f} to {row['ci95'][1]:+.3f})")
    if args.json:
        args.json.write_text(json.dumps(result, indent=1) + "\n")
    if args.check:
        gains = result[f"ndcg@{K}_gain_of_local_engine_over"]
        served, chance = (result["systems"][n][f"ndcg@{K}"]["mean"] for n in ("served: local engine", "random"))
        if gains["previous heuristic (v1)"]["ci95"][0] <= 0 or served < 3 * chance:
            raise SystemExit("quality check failed")


if __name__ == "__main__":
    main()
