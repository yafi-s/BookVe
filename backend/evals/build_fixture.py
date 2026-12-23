"""Rebuild evals/fixtures/goodbooks_seed.json from the public goodbooks-10k ratings.

    curl -LO https://raw.githubusercontent.com/zygmuntz/goodbooks-10k/master/ratings.csv
    python -m evals.build_fixture ratings.csv

Only ratings of books in the seed catalogue are used. A rating of 4 or 5 counts as "liked".
Each sampled user's liked books are split at random into a shelf (what the recommender
sees) and held-out books (what it should find). Popularity is counted over the users who
are in neither split.
"""
from __future__ import annotations

import collections
import csv
import json
import random
import sys
from pathlib import Path

FIXTURE = Path(__file__).parent / "fixtures" / "goodbooks_seed.json"
SEED = 20261223
USERS_PER_SPLIT = 500
MIN_LIKED = 12


def main(ratings_csv: str) -> None:
    fixture = json.loads(FIXTURE.read_text())
    to_seed = {v: k for k, v in fixture["goodbooks_ids"].items()}
    liked = collections.defaultdict(list)
    with open(ratings_csv, newline="") as handle:
        for row in csv.DictReader(handle):
            book = to_seed.get(int(row["book_id"]))
            if book and int(row["rating"]) >= 4:
                liked[int(row["user_id"])].append(book)

    rng = random.Random(SEED)
    eligible = sorted(user for user, books in liked.items() if len(set(books)) >= MIN_LIKED)
    sampled = rng.sample(eligible, USERS_PER_SPLIT * 2)
    chosen = set(sampled)

    popularity = collections.Counter(b for user, books in liked.items() if user not in chosen for b in set(books))
    users = []
    for user in sampled:
        books = sorted(set(liked[user]))
        rng.shuffle(books)
        size = rng.randint(3, 8)
        users.append({"shelf": books[:size], "held_out": sorted(books[size:])})

    fixture["popularity"] = dict(sorted(popularity.items()))
    fixture["dev"], fixture["test"] = users[:USERS_PER_SPLIT], users[USERS_PER_SPLIT:]
    FIXTURE.write_text(json.dumps(fixture, separators=(",", ":"), sort_keys=True) + "\n")
    print(f"{len(eligible)} eligible users, {len(users)} sampled")


if __name__ == "__main__":
    main(sys.argv[1])
