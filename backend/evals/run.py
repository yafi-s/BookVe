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
from app.recommender.learned.engine import engine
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


def miscalibration(shelf: List[Book], shown: List[Book]) -> float:
    """KL divergence in bits from the shelf's genre mix to the shown one (Steck 2018, alpha 0.01). 0 is a match.

    Uses only catalogue genres, so it does not depend on how the ranker groups tastes.
    """

    def mix(books: List[Book]) -> Dict[str, float]:
        share: Dict[str, float] = {}
        for book in books:
            for genre in book["categories"]:
                share[genre] = share.get(genre, 0.0) + 1 / len(book["categories"]) / len(books)
        return share

    wanted, got = mix(shelf), mix(shown)
    return float(sum(p * np.log2(p / (0.99 * got.get(genre, 0.0) + 0.01 * p)) for genre, p in wanted.items()))


def systems(vectors: np.ndarray, position: Dict[str, int]) -> Dict[str, Callable[[List[Book], List[Book]], List[Book]]]:
    rng = np.random.default_rng(SEED)

    def pipeline(
        semantic: bool = True, words: bool = True, prior: bool = True, diverse: bool = True, split: bool = True
    ):
        def run(shelf: List[Book], candidates: List[Book]) -> List[Book]:
            rows = vectors[[position[b["_id"]] for b in [*shelf, *candidates]]] if semantic else None
            if words and prior and diverse:
                return [pick.book for pick in service.rank(shelf, candidates, rows, K, split)]  # exactly what is served
            similarity = rows[: len(shelf)] @ rows[len(shelf) :].T if semantic else None
            if words:
                evidence = ranking.blend(lexical.similarity(shelf, candidates), similarity)
            else:
                evidence = ranking.standardize(similarity)
            scores = ranking.score(shelf, candidates, evidence, ranking.PRIOR_WEIGHT if prior else 0.0)
            return [candidates[i] for i in np.argsort(-scores, kind="stable")]

        return run

    def learned(shelf: List[Book], candidates: List[Book]) -> List[Book]:
        """The learned models, choosing among these books only instead of their 6,800 works."""
        work = {int(engine.books.work_of[engine.place(book).number]): book for book in reversed(candidates)}
        only = np.zeros(engine.books.works, dtype=bool)
        only[list(work)] = True
        numbers = np.array([engine.place(book).number for book in shelf])
        return [work[choice.work] for choice in engine.books.choose(numbers, np.ones(len(shelf)), K, only)]

    return {
        "random": lambda shelf, candidates: baselines.random_order(rng, candidates),
        "popularity": lambda shelf, candidates: baselines.popularity(candidates),
        "previous heuristic (v1)": baselines.previous_heuristic,
        "embeddings only": pipeline(words=False, prior=False, diverse=False),
        "lexical only": pipeline(semantic=False, prior=False, diverse=False),
        "embeddings + lexical": pipeline(prior=False, diverse=False),
        "local engine, one taste per shelf (before)": pipeline(split=False),
        "served: lexical engine": pipeline(semantic=False),
        "served: local engine": pipeline(),
        LEARNED: learned,
    }


# Column order of the per-reader scores.
METRICS = (f"hit_rate@{K}", f"ndcg@{K}", "shelf_coverage", "genre_miscalibration", "genre_variety")
BEFORE = "local engine, one taste per shelf (before)"
LEARNED = "served: learned engine"


def evaluate(split: str) -> Dict[str, Any]:
    if not embedder.load():
        raise SystemExit("model unavailable; run: python -m app.recommender.embedder")
    if not engine.load():
        raise SystemExit("the learned recommender is unavailable")
    fixture = json.loads(FIXTURE.read_text())
    catalog = [{**book, "_id": book["id"]} for book in load_catalog()]
    # Shuffled once, so that no ranker gains from the order of the file when scores tie.
    np.random.default_rng(SEED).shuffle(catalog)
    position = {book["_id"]: i for i, book in enumerate(catalog)}
    vectors = embedder.embed([document(book) for book in catalog])

    evidence: Dict[tuple, np.ndarray] = {}
    per_user: Dict[str, np.ndarray] = {}
    table: Dict[str, Any] = {}
    for name, system in systems(vectors, position).items():
        rows, shown = [], set()
        for user in fixture[split]:
            shelf = [{**catalog[position[i]], "status": "Completed"} for i in user["shelf"]]
            candidates = ranking.eligible(shelf, catalog)
            column = {b["_id"]: i for i, b in enumerate(candidates)}
            if (key := tuple(user["shelf"])) not in evidence:
                rows_of = [vectors[[position[b["_id"]] for b in books]] for books in (shelf, candidates)]
                evidence[key] = ranking.blend(lexical.similarity(shelf, candidates), rows_of[0] @ rows_of[1].T)
            ranked = system(shelf, candidates)[:K]
            ids, relevant = [b["_id"] for b in ranked], set(user["held_out"])
            shown.update(ids)
            # Which shelf book each shown one is closest to, by the same yardstick for every ranker.
            represented = {int(np.argmax(evidence[key][:, column[i]])) for i in ids}
            rows.append(
                (
                    any(i in relevant for i in ids),
                    ndcg(ids, relevant, K),
                    len(represented) / min(K, len(shelf)),
                    miscalibration(shelf, ranked),
                    genre_variety(ranked),
                )
            )
        per_user[name] = np.array(rows, dtype=float)
        table[name] = {"catalogue_coverage": len(shown) / len(catalog)}

    users = len(fixture[split])
    resample = np.random.default_rng(SEED).integers(0, users, size=(2000, users))
    for name, values in per_user.items():
        means = values[resample].mean(axis=1)
        for column, metric in enumerate(METRICS):
            low, high = np.percentile(means[:, column], [2.5, 97.5])
            table[name][metric] = {"mean": values[:, column].mean(), "ci95": [low, high]}

    def change(name: str, others: List[str]) -> Dict[str, Any]:
        differences: Dict[str, Any] = {}
        for other in others:
            delta = per_user[name] - per_user[other]
            spread = np.percentile(delta[resample].mean(axis=1), [2.5, 97.5], axis=0)
            differences[other] = {
                metric: {"mean": delta[:, i].mean(), "ci95": list(spread[:, i])} for i, metric in enumerate(METRICS)
            }
        return differences

    return {
        "split": split,
        "users": users,
        "books": len(catalog),
        "mean_held_out": np.mean([len(u["held_out"]) for u in fixture[split]]),
        "model": embedder.version,
        "python": platform.python_version(),
        "systems": table,
        "change_with_local_engine_over": change(
            "served: local engine", ["popularity", "previous heuristic (v1)", BEFORE, "served: lexical engine"]
        ),
        "change_with_learned_engine_over": change(
            LEARNED, ["popularity", "previous heuristic (v1)", "served: local engine"]
        ),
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
    parser.add_argument("--check", action="store_true", help="exit 1 unless each engine beats the one before")
    args = parser.parse_args()
    result = rounded(evaluate(args.split))

    print(f"{result['users']} users, {result['books']} books, {args.split} split, 95% bootstrap intervals\n")
    print(f"| ranker | hit rate@{K} | nDCG@{K} | shelf coverage | genre miscalibration | catalogue shown |")
    print("|---|---|---|---|---|---|")
    for name, row in result["systems"].items():
        cells = [
            f"{metric['mean']:.3f} ({metric['ci95'][0]:.3f} to {metric['ci95'][1]:.3f})"
            for metric in (row[f"hit_rate@{K}"], row[f"ndcg@{K}"])
        ]
        cells += [f"{row['shelf_coverage']['mean']:.2f}", f"{row['genre_miscalibration']['mean']:.2f}"]
        print(f"| {name} | {' | '.join([*cells, format(row['catalogue_coverage'], '.0%')])} |")
    for engine_name in ("local", "learned"):
        print(f"\nChange with the served {engine_name} engine, paired by reader:")
        for name, row in result[f"change_with_{engine_name}_engine_over"].items():
            for metric in METRICS[:4]:
                low, high = row[metric]["ci95"]
                print(f"  {metric} over {name}: {row[metric]['mean']:+.3f} ({low:+.3f} to {high:+.3f})")
    if args.json:
        args.json.write_text(json.dumps(result, indent=1) + "\n")
    if args.check:
        served, chance = (result["systems"][n][f"ndcg@{K}"]["mean"] for n in ("served: local engine", "random"))
        local, learned = result["change_with_local_engine_over"], result["change_with_learned_engine_over"]
        better = [local["previous heuristic (v1)"], learned["popularity"], learned["served: local engine"]]
        if any(row[f"ndcg@{K}"]["ci95"][0] <= 0 for row in better) or served < 3 * chance:
            raise SystemExit("quality check failed")


if __name__ == "__main__":
    main()
