import asyncio
import uuid

import pytest

from app import main
from app.config import settings
from app.core.enrichment import enrich
from app.db import mongodb
from app.seed import load_catalog, seed_database
from tests.conftest import MONGO_URL
from tests.fakes import FakeEmbedder, anilist_novel


@pytest.mark.parametrize("ready", [True, False])
async def test_start_up_seeds_and_embeds_and_survives_a_missing_model(mongo_available, monkeypatch, ready):
    fake = FakeEmbedder()
    fake.ready = ready
    name = f"bookve_test_{uuid.uuid4().hex[:12]}"
    monkeypatch.setattr(main, "embedder", fake)
    monkeypatch.setattr("app.recommender.vectors.embedder", fake)
    monkeypatch.setattr(settings, "MONGODB_URL", MONGO_URL)
    monkeypatch.setattr(settings, "DATABASE_NAME", name)
    async with main.lifespan(main.app):
        db = mongodb.get_database()
        try:
            assert await db.global_book_metadata.count_documents({"source": "seed"}) == len(load_catalog())
            expected = len(load_catalog()) if ready else 0
            for _ in range(100):
                if await db.book_vectors.count_documents({}) == expected:
                    break
                await asyncio.sleep(0.05)
            assert await db.book_vectors.count_documents({}) == expected
            assert (await main.health_check())["engine"] == ("local" if ready else "lexical")
        finally:
            await mongodb.mongodb.client.drop_database(name)


async def test_seeding_is_idempotent_and_keeps_found_covers(db):
    assert await seed_database(db) == len(load_catalog())
    await db.global_book_metadata.update_one({"_id": "seed_dune"}, {"$set": {"cover_image_url": "https://c.test/d.jpg"}})
    assert await seed_database(db) == 0
    await db.meta.delete_many({})  # as after a catalogue change
    await seed_database(db)
    assert (await db.global_book_metadata.find_one({"_id": "seed_dune"}))["cover_image_url"]


async def test_webnovel_readers_get_anilist_candidates(client, upstream, db):
    upstream.anilist = [anilist_novel(7, "Another World")]
    await enrich(db, [{"_id": "x", "author": "A", "categories": ["Fantasy"], "is_webnovel": True}], [])
    assert (await db.global_book_metadata.find_one({"_id": "anilist_7"}))["is_webnovel"] is True
    calls = upstream.count("anilist")
    await enrich(db, [{"_id": "x", "author": "A", "categories": ["Fantasy"], "is_webnovel": False}], [])
    assert upstream.count("anilist") == calls
