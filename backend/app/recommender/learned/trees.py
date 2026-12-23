"""Scores gradient-boosted trees with numpy, so serving does not need XGBoost installed."""

from __future__ import annotations

from typing import Any, Dict, Mapping

import numpy as np


def pack(model: Dict[str, Any], rounds: int) -> Dict[str, np.ndarray]:
    """Flatten an XGBoost JSON model into arrays. ``rounds`` drops the trees after the best round."""
    trees = model["learner"]["gradient_booster"]["model"]["trees"][:rounds]
    feature, threshold, left, right, missing_left, roots, offset = [], [], [], [], [], [], 0
    for tree in trees:
        size = len(tree["left_children"])
        go_left, go_right = np.array(tree["left_children"]), np.array(tree["right_children"])
        leaf = go_left < 0
        own = np.arange(size)
        # A leaf points at itself, so every row can walk the same number of steps.
        left.append(np.where(leaf, own, go_left) + offset)
        right.append(np.where(leaf, own, go_right) + offset)
        feature.append(np.where(leaf, 0, tree["split_indices"]))
        threshold.append(np.array(tree["split_conditions"]))  # the value of the leaf, for a leaf
        missing_left.append(np.array(tree["default_left"]).astype(bool))
        roots.append(offset)
        offset += size
    return {
        "feature": np.concatenate(feature).astype(np.int16),
        "threshold": np.concatenate(threshold).astype(np.float32),
        "left": np.concatenate(left).astype(np.int32),
        "right": np.concatenate(right).astype(np.int32),
        "missing_left": np.concatenate(missing_left),
        "roots": np.array(roots, dtype=np.int32),
        "depth": np.array(max(_depth(tree) for tree in trees)),
    }


def _depth(tree: Dict[str, Any]) -> int:
    depth = np.zeros(len(tree["left_children"]), dtype=int)
    for node, (left, right) in enumerate(zip(tree["left_children"], tree["right_children"], strict=True)):
        if left >= 0:  # children always come after their parent
            depth[left] = depth[right] = depth[node] + 1
    return int(depth.max())


class Forest:
    """The packed trees, laid out for reading: each level of all trees and rows is one pass over flat arrays."""

    def __init__(self, trees: Mapping[str, np.ndarray]) -> None:
        self._feature = trees["feature"].astype(np.intp)
        self._threshold = trees["threshold"]
        self._left, self._right = trees["left"].astype(np.intp), trees["right"].astype(np.intp)
        self._missing_left = trees["missing_left"]
        self._roots = trees["roots"].astype(np.intp)
        self._depth = int(trees["depth"])

    def predict(self, rows: np.ndarray) -> np.ndarray:
        """One score per row: the sum of the leaves it lands in."""
        flat = np.ascontiguousarray(rows, dtype=np.float32).ravel()
        gaps = bool(np.isnan(flat).any())
        start = np.repeat(np.arange(len(rows)) * rows.shape[1], len(self._roots))
        node = np.tile(self._roots, len(rows))
        for _ in range(self._depth):
            value = flat.take(self._feature.take(node) + start)
            right = value >= self._threshold.take(node)
            if gaps:
                right = np.where(np.isnan(value), ~self._missing_left.take(node), right)
            node = np.where(right, self._right.take(node), self._left.take(node))
        return self._threshold.take(node).reshape(len(rows), -1).sum(axis=1)


def predict(trees: Mapping[str, np.ndarray], rows: np.ndarray) -> np.ndarray:
    return Forest(trees).predict(rows)
