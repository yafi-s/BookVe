"""Which series go together: a two-tower network on what a series is, then boosted trees on pairs.

    python -m training.series_model evaluate          # held-out series: choose
    python -m training.series_model evaluate --test   # and score the test series. Once.
    python -m training.series_model final             # fit on every vote and link all titles

Series are split, not votes. All votes of a held-out series are hidden from training, so it is
placed by its labels, authors, synopsis and numbers alone. That is the situation of nearly every
manhwa, for which there are no votes at all.
"""

from __future__ import annotations

import argparse
from typing import Callable, Dict, List, NamedTuple, Tuple

import numpy as np
import scipy.sparse as sp
import torch
import torch.nn.functional as F
import xgboost as xgb
from torch import nn

from training.books_data import WORK
from training.series_data import SEED, Series

FEATURES = (
    "net", "net_rank", "labels", "labels_rank", "text", "text_rank", "shared", "author", "magazine", "same_type",
    "same_demographic", "both_demographic", "prose", "prose_gap", "reach", "reach_gap", "score", "score_gap",
    "year", "year_gap", "length", "length_gap", "years_apart",
)  # fmt: skip
LINKS = 60
TRAIN, VAL, TEST = 0, 1, 2
DISCOUNT = 1 / np.log2(np.arange(2, 12))


class Tower(nn.Module):
    def __init__(self, labels: int, dense: int, hidden: int = 256, size: int = 96) -> None:
        super().__init__()
        self.labels = nn.Linear(labels, hidden, bias=False)
        nn.init.normal_(self.labels.weight, std=0.05)
        self.dense = nn.Linear(dense, hidden)
        self.body = nn.Sequential(
            nn.LayerNorm(hidden), nn.GELU(), nn.Dropout(0.4), nn.Linear(hidden, hidden),
            nn.LayerNorm(hidden), nn.GELU(), nn.Dropout(0.4),
        )  # fmt: skip
        self.query, self.key, self.bias = nn.Linear(hidden, size), nn.Linear(hidden, size), nn.Linear(hidden, 1)
        self.temperature = nn.Parameter(torch.tensor(2.3))

    def forward(self, labels: torch.Tensor, dense: torch.Tensor) -> Tuple[torch.Tensor, torch.Tensor, torch.Tensor]:
        x = self.body(self.labels(F.dropout(labels, 0.2, self.training)) + self.dense(dense))
        key = F.normalize(self.key(x), dim=1) * self.temperature.exp()
        return F.normalize(self.query(x), dim=1), key, self.bias(x)[:, 0]


class Towers:
    """Fits the network and scores series against series."""

    def __init__(self, series: Series, voted: np.ndarray) -> None:
        self.voted = voted
        common = np.asarray(series.authors.sum(0)).ravel() >= 3
        self.labels = torch.tensor(sp.hstack([series.labels * 2, series.authors[:, common]]).toarray())
        n = series.numbers
        numbers = np.c_[n["year"], n["reach"], n["score"], n["length"]]
        scaled = (numbers - [2010, 8, 7.2, 3.5]) / [9, 1.5, 0.6, 1.5]
        self.dense = torch.tensor(np.hstack([series.text * 3, scaled, n["prose"][:, None]]).astype(np.float32))
        self.votes = torch.tensor(np.log1p(series.votes[voted][:, voted].toarray()))

    def scores(self, seen: np.ndarray, seed: int, rows: np.ndarray, epochs: int = 60, everything: bool = False):
        """Scores of ``rows`` against the voted series (or all), learned from votes between ``seen`` ones."""
        torch.manual_seed(seed)
        known = torch.tensor(seen[self.voted])
        target = self.votes * known[None] * known[:, None]
        anchors = torch.where(target.sum(1) > 0)[0]
        target = target / target.sum(1, keepdim=True).clamp(min=1e-9)
        labels, dense = self.labels[self.voted], self.dense[self.voted]
        net = Tower(labels.shape[1], dense.shape[1])
        optimizer = torch.optim.AdamW(net.parameters(), 2e-3, weight_decay=0.1)
        schedule = torch.optim.lr_scheduler.OneCycleLR(optimizer, 4e-3, total_steps=epochs * 4, pct_start=0.15)
        for _ in range(epochs):
            for part in anchors[torch.randperm(len(anchors))].chunk(4):
                query, key, bias = net(labels, dense)
                logits = (query[part] @ key.T + bias).masked_fill(~known, -1e9)
                logits[torch.arange(len(part)), part] = -1e9
                loss = -(target[part] * F.log_softmax(logits, 1).clamp(min=-40)).sum(1).mean()
                optimizer.zero_grad()
                loss.backward()
                optimizer.step()
                schedule.step()
        net.eval()
        with torch.no_grad():
            query, key, bias = (part.numpy() for part in net(self.labels, self.dense))
        among = query[rows] @ key[self.voted].T + bias[self.voted]
        mean, spread = among.mean(1, keepdims=True), among.std(1, keepdims=True)
        if everything:
            among = query[rows] @ key.T + bias
        return (among - mean) / spread


class Pairs(NamedTuple):
    rows: np.ndarray
    grades: np.ndarray


class Describer:
    def __init__(self, series: Series) -> None:
        self.s = series
        self.text = series.text / np.linalg.norm(series.text, axis=1, keepdims=True)
        self.has_label = (series.labels > 0).astype(np.float32).tocsr()
        self.same_author = (series.authors @ series.authors.T).tocsr()
        self.same_magazine = (series.magazines @ series.magazines.T).tocsr()
        self.type = series.table.type.values.astype(str)
        self.demographic = series.table.demographic.values.astype(str)

    def __call__(self, anchor: int, others: np.ndarray, net: np.ndarray, ranks=None) -> np.ndarray:
        """One row of FEATURES per other series. ``ranks`` replaces the ranks among ``others``."""
        s, n = self.s, self.s.numbers
        labels = (s.labels[anchor] @ s.labels[others].T).toarray()[0]
        text = self.text[others] @ self.text[anchor]
        net_rank, labels_rank, text_rank = ranks or [_rank(values) for values in (net, labels, text)]
        mine = self.demographic[anchor]
        columns = [
            net, net_rank, labels, labels_rank, text, text_rank,
            (self.has_label[anchor] @ self.has_label[others].T).toarray()[0],
            self.same_author[anchor, others].toarray()[0] > 0,
            self.same_magazine[anchor, others].toarray()[0] > 0,
            self.type[others] == self.type[anchor],
            (self.demographic[others] == mine) & (mine != ""),
            (self.demographic[others] != "") & (mine != ""),
        ]  # fmt: skip
        for name in ("prose", "reach", "score", "year", "length"):
            columns += [n[name][others], n[name][others] - n[name][anchor]]
        columns.append(np.abs(n["year"][others] - n["year"][anchor]))
        return np.stack(columns, 1).astype(np.float32)


def _rank(values: np.ndarray) -> np.ndarray:
    ranks = np.empty(len(values), np.float32)
    ranks[np.argsort(-values, kind="stable")] = np.arange(len(values))
    return np.log1p(ranks)


def grade(votes: np.ndarray) -> np.ndarray:
    """0 to 4: a hundred people agreeing is not a hundred times one person's word."""
    return np.minimum(4, np.ceil(np.log2(votes + 1) / 1.5)).astype(int)


class Lab:
    def __init__(self) -> None:
        self.series = Series()
        self.voted = np.flatnonzero(np.diff(self.series.votes.indptr) > 0)
        self.row = {title: i for i, title in enumerate(self.voted)}
        self.towers = Towers(self.series, self.voted)
        self.describe = Describer(self.series)

    def split(self) -> np.ndarray:
        """20% test, 15% validation, of the series with votes."""
        order = np.random.default_rng(SEED).permutation(self.voted)
        role = np.full(len(self.series), -1)
        role[order] = TRAIN
        role[order[: int(0.2 * len(order))]] = TEST
        role[order[int(0.2 * len(order)) : int(0.35 * len(order))]] = VAL
        return role

    def cross_fitted(self, seen: np.ndarray) -> np.ndarray:
        """Network scores in which every row comes from a network that was not shown that row's votes."""
        part = np.full(len(self.series), -1)
        part[seen] = np.random.default_rng(77).integers(0, 5, seen.sum())
        out = np.zeros((len(self.voted), len(self.voted)), np.float32)
        for k in range(5):
            rows = np.flatnonzero(part == k)
            runs = [self.towers.scores(seen & (part != k), 10 * k + run, rows) for run in range(2)]
            out[[self.row[i] for i in rows]] = np.mean(runs, 0)
        rest = np.array([i for i in self.voted if not seen[i]], dtype=int)
        if len(rest):
            runs = [self.towers.scores(seen, 100 + run, rest) for run in range(3)]
            out[[self.row[i] for i in rest]] = np.mean(runs, 0)
        return out

    def others(self, anchor: int, allowed: np.ndarray) -> np.ndarray:
        """Positions in ``voted`` that may be suggested for this anchor: not itself, not its own spin-offs."""
        family = self.series.family
        return np.flatnonzero(allowed & (family[self.voted] != family[anchor]))

    def votes(self, anchor: int, others: np.ndarray) -> np.ndarray:
        return self.series.votes[anchor, self.voted[others]].toarray()[0]

    def pairs(self, anchors: np.ndarray, allowed: np.ndarray, net: np.ndarray) -> Pairs:
        rows, grades = [], []
        for anchor in anchors:
            others = self.others(anchor, allowed)
            rows.append(self.describe(anchor, self.voted[others], net[self.row[anchor]][others]))
            grades.append(grade(self.votes(anchor, others)))
        return Pairs(np.concatenate(rows), np.concatenate(grades))

    def measure(self, anchors: np.ndarray, score: Callable[[int, np.ndarray], np.ndarray]) -> Dict[str, float]:
        everyone, found = np.ones(len(self.voted), bool), []
        for anchor in anchors:
            others = self.others(anchor, everyone)
            grades = grade(self.votes(anchor, others))
            if not grades.any():
                continue
            top, gain = np.argsort(-score(anchor, others), kind="stable")[:50], 2.0**grades - 1
            best = np.sort(gain)[::-1][:10]
            found.append((
                (gain[top[:10]] * DISCOUNT).sum() / (best * DISCOUNT[: len(best)]).sum(),
                grades[top[:6]].any(), (grades[top[:6]] > 0).mean(), (grades[top] > 0).sum() / (grades > 0).sum(),
            ))  # fmt: skip
        return dict(zip(("ndcg@10", "hit@6", "precision@6", "recall@50"), np.mean(found, 0), strict=True), n=len(found))


def train(pairs: Pairs, rounds: int, stop: List = None) -> xgb.Booster:
    """The expected grade of a pair. Poisson because most pairs have none, and so that scores can be added up."""
    settings = {
        "objective": "count:poisson", "eta": 0.05, "max_depth": 5, "min_child_weight": 20, "subsample": 0.8,
        "colsample_bytree": 0.6, "reg_lambda": 8,
    }  # fmt: skip
    names = list(FEATURES)
    data = xgb.DMatrix(pairs.rows, pairs.grades, feature_names=names)
    if stop is None:
        return xgb.train(settings, data, rounds)
    held, sizes = stop
    watch = xgb.DMatrix(held.rows, held.grades, feature_names=names)
    data.set_group(sizes[0])
    watch.set_group(sizes[1])
    return xgb.train(
        {**settings, "eval_metric": "ndcg@10"}, data, rounds, evals=[(watch, "stop")],
        early_stopping_rounds=60, verbose_eval=False,
    )  # fmt: skip


def evaluate(lab: Lab, test: bool) -> None:
    role = lab.split()
    net = lab.cross_fitted(role == TRAIN)
    anchors = np.random.default_rng(1).permutation(np.flatnonzero(role == TRAIN))
    seen = role[lab.voted] == TRAIN
    groups = [anchors[120:], anchors[:120]]
    fitted, held = (lab.pairs(group, seen, net) for group in groups)
    sizes = [[len(lab.others(anchor, seen)) for anchor in group] for group in groups]
    booster = train(fitted, 600, [held, sizes])
    rounds = booster.best_iteration + 1
    print("pairs", fitted.rows.shape, "rounds", rounds)
    (WORK / "series_rounds.txt").write_text(str(rounds))

    s, voted = lab.series, lab.voted

    def boosted(anchor: int, others: np.ndarray) -> np.ndarray:
        rows = lab.describe(anchor, voted[others], net[lab.row[anchor]][others])
        return booster.predict(xgb.DMatrix(rows, feature_names=list(FEATURES)), iteration_range=(0, rounds))

    systems = {
        "popularity": lambda anchor, others: s.numbers["reach"][voted[others]],
        "shared labels": lambda anchor, others: (s.labels[anchor] @ s.labels[voted[others]].T).toarray()[0],
        "synopsis": lambda anchor, others: lab.describe.text[voted[others]] @ lab.describe.text[anchor],
        "network": lambda anchor, others: net[lab.row[anchor]][others],
        "trees": boosted,
    }
    for name, which in (("val", VAL), ("test", TEST)):
        if name == "test" and not test:
            continue
        for system, score in systems.items():
            found = lab.measure(np.flatnonzero(role == which), score)
            print(name, f"{system:14s}", "  ".join(f"{key} {value:.3f}" for key, value in found.items()), flush=True)


def final(lab: Lab) -> None:
    s, voted, size = lab.series, lab.voted, len(lab.series)
    seen = np.zeros(size, bool)
    seen[voted] = True
    pairs = lab.pairs(voted, np.ones(len(voted), bool), lab.cross_fitted(seen))
    booster = train(pairs, int((WORK / "series_rounds.txt").read_text()))
    del pairs
    everyone = np.arange(size)
    net = np.mean([lab.towers.scores(seen, 200 + run, everyone, everything=True) for run in range(4)], 0)

    index, value = np.zeros((size, LINKS), int), np.zeros((size, LINKS), np.float32)
    shrink = len(voted) / size  # ranks as if among as many titles as in training
    for start in range(0, size, 400):
        anchors, rows, groups = range(start, min(size, start + 400)), [], []
        for anchor in anchors:
            measures = (
                net[anchor],
                (s.labels[anchor] @ s.labels.T).toarray()[0],
                lab.describe.text @ lab.describe.text[anchor],
            )
            others = np.unique(np.concatenate([
                np.argpartition(-measures[0], 250)[:250],
                np.argpartition(-measures[1] - 0.002 * s.numbers["reach"], 100)[:100],
                np.argpartition(-measures[2], 60)[:60],
                lab.describe.same_author[anchor].indices[:40],
            ]))  # fmt: skip
            others = others[s.family[others] != s.family[anchor]]
            ranks = [np.log1p(np.expm1(_rank(measure))[others] * shrink) for measure in measures]
            rows.append(lab.describe(anchor, others, net[anchor][others], ranks))
            groups.append(others)
        scores = booster.predict(xgb.DMatrix(np.concatenate(rows), feature_names=list(FEATURES)))
        for anchor, others, mine in zip(
            anchors, groups, np.split(scores, np.cumsum([len(o) for o in groups])[:-1]), strict=True
        ):
            # What readers said about this very pair counts on top of what the model makes of it.
            mine = mine + 0.5 * grade(s.votes[anchor, others].toarray()[0])
            top = np.argsort(-mine)[:LINKS]
            index[anchor], value[anchor] = others[top], mine[top]
    np.savez(WORK / "series_links.npz", index=index, value=value)
    print(f"linked {size} titles")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("step", choices=("evaluate", "final"))
    parser.add_argument("--test", action="store_true")
    options = parser.parse_args()
    lab = Lab()
    evaluate(lab, options.test) if options.step == "evaluate" else final(lab)


if __name__ == "__main__":
    main()
