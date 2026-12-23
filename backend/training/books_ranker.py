"""Neighbour tables, EASE and the boosted trees that decide between their proposals and the transformer's.

    python -m training.books_ranker                 # train, choose on validation readers, write books.npz
    python -m training.books_ranker --test          # and score the test readers. Once.

Every example is built by app.recommender.learned.books.BookModel, the class that serves them.
"""

from __future__ import annotations

import argparse
import json
import multiprocessing
from typing import Dict, List, Optional, Tuple

import numpy as np
import xgboost as xgb

from app.recommender.learned import trees
from app.recommender.learned.books import FEATURES, BookModel
from app.recommender.learned.library import DATA
from training.books_data import BOOKS, WORK, Data

LINKS = 100  # stored per book and model
SHRINK = 20  # readers; keeps two rare books with three shared readers from looking inseparable
RIDGE = 100
GAIN = 1 / np.log2(np.arange(2, 8))
NETWORK = ("q", "inp", "enc", "out")


def together(data: Data) -> np.ndarray:
    """How many base readers loved both books."""
    return (data.loved.T @ data.loved).toarray().astype(np.float64)


def neighbours(both: np.ndarray) -> np.ndarray:
    count = np.diag(both)
    links = both / (np.sqrt(np.outer(count, count)) + SHRINK)
    np.fill_diagonal(links, 0)
    return links.astype(np.float32)


def ease(both: np.ndarray) -> np.ndarray:
    """Embarrassingly shallow autoencoder (Steck, 2019): ridge regression of each book on all the others."""
    inverse = np.linalg.inv(both + RIDGE * np.eye(BOOKS))
    weights = -inverse / np.diag(inverse)
    np.fill_diagonal(weights, 0)
    return weights.astype(np.float32)


def table(name: str, links: np.ndarray, data: Data) -> Dict[str, np.ndarray]:
    """The strongest links of each book to works, in eight bits."""
    works = data.works
    links = works.best_volume(links)
    links[:, works.hidden] = 0
    links[np.arange(BOOKS), works.work_of] = 0
    top = np.argpartition(-links, LINKS, axis=1)[:, :LINKS]
    value = np.maximum(np.take_along_axis(links, top, 1), 0)
    scale = np.maximum(value.max(1), 1e-9) / 255
    return {
        f"{name}_work": top.astype(np.uint16),
        f"{name}_value": np.round(value / scale[:, None]).astype(np.uint8),
        f"{name}_scale": scale.astype(np.float32),
    }


def eight_bits(name: str, matrix: np.ndarray) -> Dict[str, np.ndarray]:
    scale = np.abs(matrix).max(1) / 127
    return {
        name: np.round(matrix / np.maximum(scale, 1e-9)[:, None]).astype(np.int8),
        name + "_scale": scale.astype(np.float32),
    }


def reader_share(data: Data, table_works: np.ndarray) -> np.ndarray:
    """Percent of the readers who loved a book who also loved the linked one: the volume that is shown, not any
    of its series. 0 where too few to say."""
    both = np.asarray((data.loved.T @ data.loved[:, data.works.first]).todense())
    count = np.asarray(data.loved.sum(0)).ravel()
    share = np.take_along_axis(both, table_works.astype(np.int64), 1) / np.maximum(count, 1)[:, None]
    return np.where(count[:, None] >= 50, np.round(100 * share), 0).astype(np.uint8)


def arrays(data: Data) -> Dict[str, np.ndarray]:
    """Everything the app needs except the trees."""
    works, books = data.works, data.books
    both = together(data)
    network = np.load(WORK / "transformer.npz")
    read = np.asarray((data.base > 0).sum(0)).ravel()
    loved = np.asarray(data.loved.sum(0)).ravel()
    low = np.asarray(((data.base > 0).astype(np.int8) - (data.base > 2).astype(np.int8)).sum(0)).ravel()
    _, author = np.unique(books.author.values.astype(str), return_inverse=True)
    packed = {
        **table("knn", neighbours(both), data),
        **table("ease", ease(both), data),
        **eight_bits("items", network["items"]),
        **eight_bits("outputs", network["outputs"]),
        "bias": network["bias"].astype(np.float32),
        "representative": works.first.astype(np.uint16),
        "work_of": works.work_of.astype(np.uint16),
        "hidden": works.hidden,
        "author": author.astype(np.int32),
        "popularity": np.log1p(works.popularity[works.work_of]).astype(np.float32),
        "rating": books.rating.values.astype(np.float32),
        # Shares of readers, pulled towards the average for books few have read.
        "liked": ((loved + 20 * 0.69) / (read + 20)).astype(np.float32),
        "disliked": ((low + 20 * 0.08) / (read + 20)).astype(np.float32),
        "year": books.year.fillna(2000).clip(1700, 2020).values.astype(np.float32),
    }
    for name in network.files:
        if name.split(".")[0] in NETWORK:
            packed["net." + name] = network[name].astype(np.float16)
    packed["knn_share"] = reader_share(data, packed["knn_work"])
    return packed


_model: Optional[BookModel] = None


def _candidates(shelf: List[int]) -> Tuple[np.ndarray, np.ndarray]:
    found = _model.candidates(np.array(shelf))  # type: ignore[union-attr]
    return found.works, found.features


def examples(data: Data, split: str) -> Tuple[List[np.ndarray], np.ndarray, np.ndarray]:
    """(candidate works per reader, features, answers) with one row per reader and candidate."""
    with multiprocessing.get_context("fork").Pool() as pool:
        rows = pool.map(_candidates, [shelf for _, shelf in data.splits[split]], chunksize=50)
    _, answers = data.works.answers(data, split)
    found = [works for works, _ in rows]
    return found, np.concatenate([x for _, x in rows]), np.concatenate([answers[i, w] for i, w in enumerate(found)])


def measure(top: np.ndarray, shown: np.ndarray, answers: np.ndarray, works) -> Dict[str, np.ndarray]:
    """Per reader. ``top`` holds six works each; ``tail`` scores only works outside the 300 best known."""
    hits = np.take_along_axis(answers, top, 1)
    total = answers.sum(1)
    ideal = np.cumsum(GAIN)[np.clip(total, 1, 6) - 1]
    use = total > 0
    return {"ndcg@6": ((hits * GAIN).sum(1) / ideal)[use], "hit@6": hits.any(1)[use], "precision@6": hits.mean(1)[use]}


def best_six(scores: np.ndarray, closed: np.ndarray) -> np.ndarray:
    return np.argsort(-np.where(closed, -np.inf, scores), axis=1, kind="stable")[:, :6]


def fit(rows: np.ndarray, answers: np.ndarray, sizes: np.ndarray) -> Tuple[xgb.Booster, Dict]:
    """LambdaMART on 7,000 readers; the other 1,000 say when to stop."""
    cut, at = 7000, sizes[:7000].sum()
    train = xgb.DMatrix(rows[:at], answers[:at], feature_names=list(FEATURES))
    train.set_group(sizes[:cut])
    stop = xgb.DMatrix(rows[at:], answers[at:], feature_names=list(FEATURES))
    stop.set_group(sizes[cut:])
    settings = {
        "objective": "rank:ndcg", "lambdarank_pair_method": "topk", "lambdarank_num_pair_per_sample": 12,
        "eval_metric": "ndcg@6", "eta": 0.06, "max_depth": 7, "min_child_weight": 40, "subsample": 0.8,
        "colsample_bytree": 0.5, "reg_lambda": 8, "tree_method": "hist",
    }  # fmt: skip
    booster = xgb.train(settings, train, 700, evals=[(stop, "stop")], early_stopping_rounds=50, verbose_eval=False)
    rounds = booster.best_iteration + 1
    model = json.loads(booster.save_raw("json"))
    gain = booster.get_score(importance_type="gain")
    print("rounds", rounds, "most used:", sorted(gain, key=gain.get, reverse=True)[:8])
    return booster, trees.pack(model, rounds)


def report(data: Data, split: str, packed: Dict[str, np.ndarray], show: bool = True) -> Dict[str, Dict]:
    """Every system on the same readers."""
    works = data.works
    model = BookModel(packed)
    shown, answers = works.answers(data, split)
    closed = shown | works.hidden
    names = ("knn", "ease", "transformer")
    scores = {name: np.zeros(answers.shape, np.float32) for name in ("popularity", "topics", *names, "trees")}
    topics, served = data.topics.astype(np.float32), []
    for row, (_, shelf) in enumerate(data.splits[split]):
        found = model.candidates(np.array(shelf))
        for column, name in zip((0, 2, 4), names, strict=True):
            scores[name][row] = -np.inf
            scores[name][row, found.works] = found.features[:, column]
        scores["trees"][row] = -np.inf
        scores["trees"][row, found.works] = model.rate(found.features)
        served.append([choice.work for choice in model.choose(np.array(shelf), np.ones(len(shelf)), 6)])
        scores["topics"][row] = works.best_volume(np.asarray(topics[shelf].sum(0) @ topics.T))[0]
    scores["popularity"][:] = works.popularity
    tail = closed.copy()
    tail[:, np.argsort(-np.where(works.hidden, -1, works.popularity))[:300]] = True
    tops = {name: best_six(score, closed) for name, score in scores.items()}
    tops["served"] = np.array(served)
    results = {}
    for name, top in tops.items():
        score = scores["trees" if name == "served" else name]
        found = measure(top, shown, answers, works)
        found["tail ndcg@6"] = measure(best_six(score, tail), shown, answers & ~tail, works)["ndcg@6"]
        results[name] = {**found, "distinct": len(np.unique(top))}
        if show:
            line = "  ".join(f"{key} {np.mean(value):.3f}" for key, value in found.items())
            print(f"{split} {name:12s} {line}  distinct works {results[name]['distinct']}", flush=True)
    return results


def compare(results: Dict[str, Dict]) -> None:
    """What the app shows against each other system, reader by reader."""
    rng = np.random.default_rng(0)
    for other in ("trees", "transformer", "knn", "popularity"):
        gap = results["served"]["ndcg@6"] - results[other]["ndcg@6"]
        means = gap[rng.integers(0, len(gap), (2000, len(gap)))].mean(1)
        low, high = np.percentile(means, [2.5, 97.5])
        print(f"served - {other}: {gap.mean():+.3f} nDCG@6, 95% interval {low:+.3f} to {high:+.3f}")


def main() -> None:
    global _model
    parser = argparse.ArgumentParser()
    parser.add_argument("--test", action="store_true")
    parser.add_argument("--only-report", action="store_true", help="score the trained file, do not train")
    options = parser.parse_args()
    data = Data()
    if options.only_report:
        packed = dict(np.load(DATA / "books.npz"))
        report(data, "val", packed)
        if options.test:
            compare(report(data, "test", packed))
        return
    packed = arrays(data)
    _model = BookModel(packed)
    found, rows, answers = examples(data, "rank")
    print("examples", rows.shape, "answers", round(float(answers.mean()), 3), flush=True)
    _, flat = fit(rows, answers, np.array([len(works) for works in found]))
    packed.update({f"tree.{name}": value for name, value in flat.items()})
    DATA.mkdir(exist_ok=True)
    np.savez_compressed(DATA / "books.npz", **packed)
    print(f"books.npz {(DATA / 'books.npz').stat().st_size / 1e6:.1f} MB")
    report(data, "val", packed)
    if options.test:
        compare(report(data, "test", packed))


if __name__ == "__main__":
    main()
