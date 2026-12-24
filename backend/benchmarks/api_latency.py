"""Mongo queries and latency per request, for this version or an older one.

    python benchmarks/api_latency.py --mongo mongodb://localhost:27017 --json out.json
    python benchmarks/api_latency.py --app-dir /path/to/other/backend ...

In-process requests against a real local MongoDB, one at a time. Google Books and AniList
are faked with a fixed delay and no LLM key is set. This measures the application and its
queries, not a deployment. AniList is still faked because v1, the baseline, searched it.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
import platform
import random
import sys
import time
import uuid
from datetime import datetime
from pathlib import Path

import httpx
from pymongo import monitoring

LIBRARY_SIZES = (10, 50, 200)
CATALOGUE = 1200
GENRES = ["Fantasy", "Science Fiction", "Mystery", "History", "Romance", "Science", "Horror", "Biography"]
WORDS = "river empire garden winter machine letter island doctor shadow music border engine forest king ocean".split()


class Commands(monitoring.CommandListener):
    reads = 0

    def started(self, event):
        if event.command_name in ("find", "aggregate", "getMore"):
            self.reads += 1

    def succeeded(self, event):
        pass

    def failed(self, event):
        pass


def percentile(values, q):
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(q * len(ordered)))]


async def learned_library(db, readers, rng, now) -> None:
    """The library of 20,000 titles, and shelves of the better-known fifth of it: four books to one series."""
    from app.recommender.learned.engine import engine
    from app.recommender.learned.library import SERIES, load_entries
    from app.seed import seed_library

    await seed_library(db)
    if not engine.load():
        raise SystemExit("the learned recommender is unavailable")
    entries = [entry for entry in load_entries() if not entry["id"].startswith("seed_")]
    series = [entry["id"] for entry in entries if entry["kind"] in SERIES][:2000]
    books = [entry["id"] for entry in entries if entry["kind"] not in SERIES][:2000]
    await db.user_books.delete_many({})
    for size, reader in readers.items():
        shelf = rng.sample(books, size - size // 5) + rng.sample(series, size // 5)
        await db.user_books.insert_many(
            [
                {
                    "user_id": reader, "book_ref_id": title, "pages_read": 0, "notes": [], "added_at": now,
                    "status": rng.choice(["Completed", "Reading", "To Read"]), "last_updated": now,
                    "is_webnovel": False,
                }
                for title in shelf
            ]
        )


async def main(args) -> None:
    commands = Commands()
    monitoring.register(commands)
    sys.path.insert(0, args.app_dir)
    logging.disable(logging.CRITICAL)
    from app.db import mongodb
    from app.main import app

    upstream_calls = 0

    async def fake(_self, request):
        nonlocal upstream_calls
        upstream_calls += 1
        await asyncio.sleep(args.upstream_ms / 1000)
        if request.url.host == "www.googleapis.com":
            items = [
                {
                    "id": f"v{i}",
                    "volumeInfo": {
                        "title": f"Found {i}", "authors": ["Author 1"], "pageCount": 200, "description": "A book.",
                        "categories": ["Fantasy"], "imageLinks": {"thumbnail": "https://covers.test/x.jpg"},
                        "industryIdentifiers": [{"type": "ISBN_13", "identifier": f"978{i:010d}"}],
                    },
                }
                for i in range(10)
            ]
            return httpx.Response(200, json={"items": items}, request=request)
        if request.url.host == "graphql.anilist.co":
            return httpx.Response(200, json={"data": {"Page": {"media": []}}}, request=request)
        raise httpx.ConnectError("no such service", request=request)

    httpx.AsyncHTTPTransport.handle_async_request = fake

    name = f"bookve_bench_{uuid.uuid4().hex[:8]}"
    await mongodb.connect_to_mongo(args.mongo, name)
    db = mongodb.get_database()
    rng = random.Random(1)
    now = datetime.utcnow()
    await db.global_book_metadata.insert_many(
        [
            {
                "_id": f"b{i}", "title": f"{rng.choice(WORDS)} {rng.choice(WORDS)} {i}", "author": f"Author {i % 300}",
                "total_pages": 300, "cover_image_url": "https://covers.test/x.jpg",
                "description": " ".join(rng.choices(WORDS, k=60)), "categories": rng.sample(GENRES, 2),
                "is_webnovel": False, "source": "google", "last_api_update": now, "ttl_days": 30,
            }
            for i in range(CATALOGUE)
        ]
    )
    readers = {}
    for size in LIBRARY_SIZES:
        readers[size] = str(uuid.uuid4())
        await db.user_books.insert_many(
            [
                {
                    "user_id": readers[size], "book_ref_id": f"b{i}", "pages_read": 0, "notes": [], "added_at": now,
                    "status": rng.choice(["Completed", "Reading", "To Read"]), "last_updated": now,
                    "is_webnovel": False,
                }
                for i in rng.sample(range(CATALOGUE), size)
            ]
        )
    try:  # versions with a local model: load it and embed the catalogue, as start-up does
        from app.recommender.embedder import embedder
        from app.recommender.vectors import vectors_for
    except ImportError:
        pass
    else:
        if not embedder.load():
            raise SystemExit("model unavailable; run: python -m app.recommender.embedder")
        await vectors_for(db, await db.global_book_metadata.find({}).to_list(length=None), CATALOGUE)

    if args.learned:
        await learned_library(db, readers, rng, now)

    rows = []
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://bench") as client:
        for path, params in {
            "/api/v1/dashboard/": {},
            "/api/v1/recommendations/": {},
            "/api/v1/books/search": {"q": "river"},
        }.items():
            for size, reader in readers.items():
                times, reads, calls = [], set(), []
                for i in range(args.requests + 5):
                    commands.reads, upstream_calls = 0, 0
                    started = time.perf_counter()
                    response = await client.get(path, params=params, headers={"X-Session-ID": reader})
                    elapsed = (time.perf_counter() - started) * 1000
                    assert response.status_code == 200, response.text
                    if i >= 5:
                        times.append(elapsed)
                        reads.add(commands.reads)
                        calls.append(upstream_calls)
                rows.append(
                    {
                        "path": path, "library": size, "requests": len(times), "mongo_reads": max(reads),
                        "upstream_calls": max(calls), "p50_ms": round(percentile(times, 0.5), 1),
                        "p95_ms": round(percentile(times, 0.95), 1),
                    }
                )
                if path.endswith("search"):
                    break  # does not depend on the library
    await mongodb.mongodb.client.drop_database(name)

    print("| endpoint | library | Mongo reads | upstream calls | p50 ms | p95 ms |\n|---|---|---|---|---|---|")
    for r in rows:
        cells = (r["path"], r["library"], r["mongo_reads"], r["upstream_calls"], r["p50_ms"], r["p95_ms"])
        print(f"| {' | '.join(map(str, cells))} |")
    if args.json:
        result = {
            "label": args.label, "upstream_ms": args.upstream_ms, "catalogue": CATALOGUE, "cpus": os.cpu_count(),
            "machine": platform.platform(), "python": platform.python_version(), "rows": rows,
        }
        args.json.write_text(json.dumps(result, indent=1) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--app-dir", default=str(Path(__file__).resolve().parents[1]))
    parser.add_argument("--mongo", default="mongodb://localhost:27017")
    parser.add_argument("--requests", type=int, default=100)
    parser.add_argument("--upstream-ms", type=float, default=100)
    parser.add_argument("--label", default="current")
    parser.add_argument("--json", type=Path)
    parser.add_argument("--learned", action="store_true", help="with the 20,000-title library and the learned engine")
    asyncio.run(main(parser.parse_args()))
