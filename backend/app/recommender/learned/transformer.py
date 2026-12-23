"""The forward pass of the shelf transformer in numpy (trained in training/books_transformer.py).

A shelf is a set of at most 20 books, so this is a couple of small matrix products: running it
here is quicker than handing it to a separate runtime, and there is no order to encode.
"""

from __future__ import annotations

import math
from typing import Mapping

import numpy as np

HEADS = 8


def _norm(x: np.ndarray, weight: np.ndarray, bias: np.ndarray) -> np.ndarray:
    centred = x - x.mean(-1, keepdims=True)
    return centred / np.sqrt((centred**2).mean(-1, keepdims=True) + 1e-5) * weight + bias


def _gelu(x: np.ndarray) -> np.ndarray:
    # erf by Abramowitz and Stegun 7.1.26 (error below 1.5e-7); numpy has none of its own.
    z = np.abs(x) / math.sqrt(2)
    t = 1 / (1 + 0.3275911 * z)
    poly = t * (0.254829592 + t * (-0.284496736 + t * (1.421413741 + t * (-1.453152027 + t * 1.061405429))))
    return x * 0.5 * (1 + np.sign(x) * (1 - poly * np.exp(-(z**2))))


def reader_vector(w: Mapping[str, np.ndarray], books: np.ndarray) -> np.ndarray:
    """``books`` holds the vectors of the books on the shelf, one per row."""
    x = np.vstack([w["q"].reshape(1, -1), _norm(books, w["inp.weight"], w["inp.bias"])])
    size, width = x.shape
    for layer in range(2):
        p = f"enc.layers.{layer}."
        h = _norm(x, w[p + "norm1.weight"], w[p + "norm1.bias"])
        qkv = h @ w[p + "self_attn.in_proj_weight"].T + w[p + "self_attn.in_proj_bias"]
        q, k, v = (part.reshape(size, HEADS, -1).transpose(1, 0, 2) for part in np.split(qkv, 3, axis=1))
        attention = q @ k.transpose(0, 2, 1) / math.sqrt(width / HEADS)
        attention = np.exp(attention - attention.max(-1, keepdims=True))
        attention /= attention.sum(-1, keepdims=True)
        mixed = (attention @ v).transpose(1, 0, 2).reshape(size, width)
        x = x + mixed @ w[p + "self_attn.out_proj.weight"].T + w[p + "self_attn.out_proj.bias"]
        h = _norm(x, w[p + "norm2.weight"], w[p + "norm2.bias"])
        h = _gelu(h @ w[p + "linear1.weight"].T + w[p + "linear1.bias"])
        x = x + h @ w[p + "linear2.weight"].T + w[p + "linear2.bias"]
    out = _norm(x[0], w["out.0.weight"], w["out.0.bias"])
    out = _gelu(out @ w["out.1.weight"].T + w["out.1.bias"]) @ w["out.4.weight"].T + w["out.4.bias"]
    return out + books.mean(axis=0)
