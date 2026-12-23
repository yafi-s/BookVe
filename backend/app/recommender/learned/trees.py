"""Scores gradient-boosted trees with numpy, so serving does not need XGBoost installed."""

from __future__ import annotations

import json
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


def predict(trees: Mapping[str, np.ndarray], rows: np.ndarray) -> np.ndarray:
    """One score per row: the sum of the leaves it lands in."""
    rows = rows.astype(np.float32, copy=False)
    node = np.broadcast_to(trees["roots"], (len(rows), len(trees["roots"]))).copy()
    row = np.arange(len(rows))[:, None]
    for _ in range(int(trees["depth"])):
        value = rows[row, trees["feature"][node]]
        go_left = np.where(np.isnan(value), trees["missing_left"][node], value < trees["threshold"][node])
        node = np.where(go_left, trees["left"][node], trees["right"][node])
    return trees["threshold"][node].sum(axis=1)


def load(path: str) -> Dict[str, Any]:
    with open(path, encoding="utf-8") as file:
        return json.load(file)
