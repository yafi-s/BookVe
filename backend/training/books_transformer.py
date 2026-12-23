"""The shelf transformer: reads up to 20 loved books as a set and predicts which other works the reader loves.

    python -m training.books_transformer        # about 25 minutes on 4 CPU cores

A book enters as the sum of its own vector, its author's and a projection of how readers shelve
it, so a book with few ratings still starts near its kind. Each step hides part of a reader's
books and asks for the rest; works already on the shelf never count, since the next volume of a
series is no discovery.
"""

from __future__ import annotations

import time
from typing import Tuple

import numpy as np
import scipy.sparse as sp
import torch
import torch.nn.functional as F
from scipy.sparse.linalg import svds
from torch import nn

from training.books_data import BOOKS, WORK, Data

WIDTH, HEADS, LAYERS, SHELF, TOPICS = 320, 8, 2, 20, 160
EPOCHS, BATCH, SEED = 48, 512, 0
PAD = BOOKS


class ShelfTransformer(nn.Module):
    def __init__(self, first: np.ndarray, author: np.ndarray, topics: np.ndarray) -> None:
        super().__init__()
        works = len(first)
        self.first = torch.tensor(first)
        self.author = torch.tensor(np.append(author, 0))
        self.topics = torch.tensor(np.vstack([topics, np.zeros((1, TOPICS), np.float32)]))
        self.book = nn.Embedding(BOOKS + 1, WIDTH, padding_idx=PAD)
        self.work = nn.Embedding(works, WIDTH)
        self.by_author = nn.Embedding(int(author.max()) + 1, WIDTH)
        self.by_topic = nn.Linear(TOPICS, WIDTH, bias=False)
        for layer, spread in ((self.book, 0.02), (self.work, 0.02), (self.by_author, 0.01), (self.by_topic, 0.01)):
            nn.init.normal_(layer.weight, std=spread)
        self.q = nn.Parameter(torch.randn(1, 1, WIDTH) * 0.02)
        self.inp = nn.LayerNorm(WIDTH)
        layer = nn.TransformerEncoderLayer(
            WIDTH, HEADS, WIDTH * 2, dropout=0.2, batch_first=True, norm_first=True, activation="gelu"
        )
        self.enc = nn.TransformerEncoder(layer, LAYERS, enable_nested_tensor=False)
        self.out = nn.Sequential(
            nn.LayerNorm(WIDTH), nn.Linear(WIDTH, WIDTH * 2), nn.GELU(), nn.Dropout(0.3), nn.Linear(WIDTH * 2, WIDTH)
        )
        self.bias = nn.Parameter(torch.zeros(works))

    def items(self) -> torch.Tensor:
        return self.book.weight + self.by_author(self.author) + self.by_topic(self.topics)

    def outputs(self, items: torch.Tensor) -> torch.Tensor:
        return items[self.first] + self.work.weight

    def forward(self, shelves: torch.Tensor) -> torch.Tensor:
        items = self.items()
        empty = shelves == PAD
        books = items[shelves] * (~empty)[..., None]
        tokens = torch.cat([self.q.expand(len(shelves), 1, -1), self.inp(books)], 1)
        mask = torch.cat([torch.zeros(len(shelves), 1, dtype=torch.bool), empty], 1)
        reader = self.out(self.enc(tokens, src_key_padding_mask=mask)[:, 0])
        reader = reader + books.sum(1) / (~empty).sum(1, keepdim=True).clamp(min=1)
        return reader @ self.outputs(items).T + self.bias


def topic_vectors(data: Data) -> np.ndarray:
    left, strength, _ = svds(data.topics.astype(np.float64), k=TOPICS, random_state=0)
    vectors = left * strength
    return (vectors / vectors.std()).astype(np.float32)


def author_numbers(data: Data) -> np.ndarray:
    """Authors with at least two books; the rest share number 0."""
    names, number, count = np.unique(data.books.author.values.astype(str), return_inverse=True, return_counts=True)
    several = np.cumsum(count >= 2) * (count >= 2)
    return several[number]


def build(data: Data) -> ShelfTransformer:
    works = data.works
    model = ShelfTransformer(works.first, author_numbers(data), topic_vectors(data))
    with torch.no_grad():
        model.bias.copy_(torch.log(torch.tensor((works.popularity + 1.0) / works.popularity.sum())))
        # Start from what a plain matrix factorization knows.
        loved, count = data.loved, np.asarray(data.loved.sum(0)).ravel()
        scaled = sp.diags(1 / np.sqrt(np.asarray(loved.sum(1)).ravel() + 1)) @ loved @ sp.diags(1 / np.sqrt(count + 20))
        _, strength, right = svds(scaled.astype(np.float64), k=256, random_state=0)
        vectors = right.T * np.sqrt(strength)
        vectors /= np.linalg.norm(vectors, axis=1).mean()
        model.book.weight[:BOOKS, :256] = torch.tensor(vectors, dtype=torch.float32)
    return model


def padded(shelves) -> torch.Tensor:
    rows = np.full((len(shelves), SHELF), PAD)
    for row, shelf in zip(rows, shelves, strict=True):
        row[: len(shelf)] = shelf
    return torch.tensor(rows)


def evaluate(model: ShelfTransformer, shelves: torch.Tensor, closed: np.ndarray, answers: np.ndarray) -> Tuple:
    """nDCG@6, hit@6 and recall@50 on validation readers."""
    model.eval()
    with torch.no_grad():
        scores = torch.cat([model(part) for part in shelves.split(500)]).numpy()
    scores[closed] = -np.inf
    top = np.argsort(-scores, axis=1)[:, :50]
    hits, total = np.take_along_axis(answers, top, 1), answers.sum(1)
    use, gain = total > 0, 1 / np.log2(np.arange(2, 8))
    ideal = np.cumsum(gain)[np.minimum(total[use], 6) - 1]
    ndcg = (hits[use, :6] * gain).sum(1) / ideal
    return tuple(
        round(float(value), 4)
        for value in (ndcg.mean(), hits[use, :6].any(1).mean(), (hits[use].sum(1) / total[use]).mean())
    )


def main() -> None:
    torch.manual_seed(SEED)
    rng = np.random.default_rng(SEED)
    data = Data()
    works, loved = data.works, data.loved
    readers = [loved.indices[a:b] for a, b in zip(loved.indptr[:-1], loved.indptr[1:], strict=True) if b - a >= 8]
    model = build(data)
    shown, answers = works.answers(data, "val")
    val, closed = padded([shelf for _, shelf in data.splits["val"]]), shown | works.hidden
    hidden = torch.tensor(works.hidden)
    work_of = torch.tensor(np.append(works.work_of, works.count))

    vectors = [p for name, p in model.named_parameters() if name.split(".")[0] in ("book", "work", "by_author", "bias")]
    weights = [p for p in model.parameters() if not any(p is v for v in vectors)]
    optimizer = torch.optim.AdamW(
        [{"params": vectors, "weight_decay": 1e-4}, {"params": weights, "weight_decay": 0.05}], lr=1e-3
    )
    batches = len(readers) // BATCH
    schedule = torch.optim.lr_scheduler.OneCycleLR(optimizer, 2e-3, total_steps=EPOCHS * batches, pct_start=0.1)
    best, started = 0.0, time.time()
    for epoch in range(1, EPOCHS + 1):
        model.train()
        order, total = rng.permutation(len(readers)), 0.0
        for batch in range(batches):
            shelves, target = [], np.zeros((BATCH, works.count + 1), np.float32)
            for row, reader in enumerate(order[batch * BATCH : (batch + 1) * BATCH]):
                books = rng.permutation(readers[reader])
                size = min(int(rng.integers(3, SHELF + 1)), len(books) - 4)
                shelves.append(books[:size])
                target[row, works.work_of[books[size:]]] = 1
            x = padded(shelves)
            shut = torch.zeros(BATCH, works.count + 1, dtype=torch.bool).scatter_(1, work_of[x], True)[:, :-1] | hidden
            wanted = torch.tensor(target[:, :-1]).masked_fill(shut, 0)
            count = wanted.sum(1, keepdim=True)
            chance = F.log_softmax(model(x).masked_fill(shut, -1e9), 1).clamp(min=-50)
            loss = -(wanted / count.clamp(min=1) * chance).sum(1)[count[:, 0] > 0].mean()
            optimizer.zero_grad()
            loss.backward()
            nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            optimizer.step()
            schedule.step()
            total += loss.item()
        if epoch % 3 == 0:
            scores = evaluate(model, val, closed, answers)
            print(epoch, round(total / batches, 4), scores, f"{time.time() - started:.0f} s", flush=True)
            if scores[0] > best:
                best = scores[0]
                state = {name: value.numpy() for name, value in model.state_dict().items()}
                with torch.no_grad():
                    items = model.items()
                    state["items"], state["outputs"] = items[:BOOKS].numpy(), model.outputs(items).numpy()
                np.savez(WORK / "transformer.npz", **state)


if __name__ == "__main__":
    main()
