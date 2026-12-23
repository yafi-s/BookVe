import asyncio
import json
from datetime import datetime, timedelta

import httpx
import pytest
from pymongo import monitoring

from app.config import settings
from app.db.mongodb import ENRICHMENT_TTL
from app.recommender import llm, vectors
from app.seed import load_catalog, seed_database
from tests.fakes import google_volume

URL = "/api/v1/recommendations/"
CARD = {
    "id", "title", "author", "total_pages", "published_year", "categories", "cover_image_url",
    "description", "kind", "chapters", "volumes", "why", "because_of", "shared_themes",
}


async def recommend(client, session, **params):
    response = await client.get(URL, headers=session, params=params)
    assert response.status_code == 200, response.text
    return response.json()


@pytest.fixture
async def shelf(db, session, own, embedder, request):
    """The real starter catalogue, and a reader who finished two science fiction books, after warm-up."""
    await seed_database(db)
    await own(session, "seed_dune")
    await own(session, "seed_foundation")
    if "cold" not in request.keywords:
        books = await db.global_book_metadata.find({}).to_list(length=None)
        await vectors.vectors_for(db, books, len(books))
        embedder.texts.clear()
    return session


# --- contract -------------------------------------------------------------------


async def test_works_with_no_key_and_every_upstream_down(client, upstream, shelf):
    upstream.google = upstream.anilist = httpx.ConnectError("down")
    body = await recommend(client, shelf)
    assert body["engine"] == "local"
    assert len(body["recommendations"]) == 6
    assert all(set(item) == CARD for item in body["recommendations"])
    assert upstream.count("openai", "gemini", "ollama") == 0


async def test_empty_shelf_returns_nothing(client, upstream, session, db):
    await seed_database(db)
    assert (await recommend(client, session))["recommendations"] == []
    assert upstream.calls == []


@pytest.mark.parametrize("limit,status", [(1, 200), (12, 200), (0, 422), (13, 422)])
async def test_limit(client, shelf, limit, status):
    response = await client.get(URL, headers=shelf, params={"limit": limit})
    assert response.status_code == status
    if status == 200:
        assert len(response.json()["recommendations"]) == limit


async def test_without_the_model_the_lexical_ranker_answers(client, shelf, embedder):
    embedder.ready = False
    body = await recommend(client, shelf)
    assert (body["engine"], len(body["recommendations"])) == ("lexical", 6)
    assert embedder.texts == []


@pytest.mark.cold
async def test_model_crash_mid_request_falls_back_to_lexical(client, shelf, embedder):
    embedder.error = RuntimeError("onnx")
    body = await recommend(client, shelf)
    assert (body["engine"], len(body["recommendations"])) == ("lexical", 6)


# --- what may be recommended ------------------------------------------------------


async def test_owned_works_are_excluded_in_any_edition(client, session, seed_book, own):
    await seed_book("own", "Dune", "Frank Herbert")
    await own(session, "own")
    await seed_book("dup1", "Dune (Deluxe Edition)", "Frank Herbert")
    await seed_book("dup2", "DUNE: A Novel", "Frank Herbert")
    await seed_book("new1", "Hyperion", "Dan Simmons")
    await seed_book("new2", "Hyperion (Hyperion Cantos, #1)", "Dan Simmons")
    items = (await recommend(client, session))["recommendations"]
    assert len(items) == 1
    assert items[0]["title"].startswith("Hyperion")


async def test_hand_typed_books_stay_private(client, session, stranger, seed_book, own):
    await seed_book("own", "Dune")
    await own(session, "own")
    await client.post("/api/v1/books/", json={"title": "Secret Diary", "author": "Them"}, headers=stranger)
    assert (await recommend(client, session))["recommendations"] == []


async def test_recommendations_do_not_depend_on_other_shelves(client, shelf, stranger, own):
    before = await recommend(client, shelf)
    await own(stranger, "seed_quiet")
    assert await recommend(client, shelf) == before


async def test_reasons_are_true(client, shelf):
    """Every claim in a card is checked against the catalogue and the shelf."""
    catalog = {book["id"]: book for book in load_catalog()}
    labels = {i: {t.lower() for t in b["themes"] + b["categories"]} for i, b in catalog.items()}
    for item in (await recommend(client, shelf, limit=12))["recommendations"]:
        assert {ref["book_id"] for ref in item["because_of"]} <= {"seed_dune", "seed_foundation"}
        anchor = item["because_of"][0]
        assert anchor["title"] in item["why"]
        for theme in item["shared_themes"]:
            assert theme.lower() in labels[item["id"]] & labels[anchor["book_id"]]


# --- cost ---------------------------------------------------------------------------


class Commands(monitoring.CommandListener):
    def __init__(self):
        self.names = []

    def started(self, event):
        self.names.append(event.command_name)

    def succeeded(self, event):
        pass

    def failed(self, event):
        pass


@pytest.fixture
def commands(monkeypatch):
    listener = Commands()
    monkeypatch.setattr(monitoring, "_LISTENERS", monitoring._Listeners([listener], [], [], [], []))
    return listener


async def test_query_count_does_not_grow_with_the_shelf(commands, client, session, stranger, seed_book, own):
    for i in range(60):
        await seed_book(f"b{i}", f"Book {i}", f"Author {i}", categories=["Fantasy"])
    for i in range(3):
        await own(session, f"b{i}")
    for i in range(40):
        await own(stranger, f"b{i}")
    settings.RECOMMENDER_ENABLE_EXTERNAL_ENRICHMENT, saved = False, settings.RECOMMENDER_ENABLE_EXTERNAL_ENRICHMENT
    try:
        await recommend(client, stranger)  # embeds everything once
        counts = {}
        for name, reader in {"small": session, "large": stranger}.items():
            for path in (URL, "/api/v1/dashboard/"):
                commands.names.clear()
                assert (await client.get(path, headers=reader)).status_code == 200
                counts[name, path] = commands.names.count("find")
    finally:
        settings.RECOMMENDER_ENABLE_EXTERNAL_ENRICHMENT = saved
    assert counts["small", URL] == counts["large", URL] == 5
    assert counts["small", "/api/v1/dashboard/"] == counts["large", "/api/v1/dashboard/"] == 2


@pytest.mark.cold
async def test_each_text_is_embedded_once(client, shelf, embedder, monkeypatch):
    monkeypatch.setattr(settings, "RECOMMENDER_EMBED_PER_REQUEST", 400)
    await recommend(client, shelf)
    first = len(embedder.texts)
    await recommend(client, shelf)
    assert first == len(set(embedder.texts)) == len(embedder.texts) == len(load_catalog())


@pytest.mark.cold
async def test_embedding_work_per_request_is_bounded(client, shelf, embedder, monkeypatch):
    monkeypatch.setattr(settings, "RECOMMENDER_EMBED_PER_REQUEST", 10)
    assert len((await recommend(client, shelf))["recommendations"]) == 6
    assert len(embedder.texts) == 10


# --- background enrichment -------------------------------------------------------------


async def test_enrichment_feeds_the_next_request_and_repeats_no_query(client, upstream, shelf, db):
    upstream.google = lambda q: (
        [google_volume("ext1", "Children of Dune", "Frank Herbert", categories=["Science Fiction"])]
        if q == "inauthor:Frank Herbert"
        else []
    )
    await recommend(client, shelf)
    assert (await db.global_book_metadata.find_one({"_id": "ext1"}))["source"] == "google"
    calls = len(upstream.calls)
    assert calls
    again = await recommend(client, shelf)
    assert "ext1" in {item["id"] for item in again["recommendations"]}
    assert len(upstream.calls) == calls


async def test_failed_lookup_is_retried_after_an_hour_not_a_week(client, upstream, shelf, db):
    upstream.google = 429
    await recommend(client, shelf)
    entry = await db.enrichment_log.find_one({"_id": "google:author:frank herbert"})
    expires = entry["at"] + ENRICHMENT_TTL - datetime.utcnow()
    assert timedelta(minutes=55) < expires < timedelta(minutes=61)


async def test_cover_lookup_accepts_only_the_same_work(client, upstream, shelf, db):
    # Most starter books ship with a cover; the lookup is for those without one.
    await db.global_book_metadata.update_many({"source": "seed"}, {"$set": {"cover_image_url": None}})
    upstream.google = lambda q: [google_volume("x", "A Completely Different Book", "Nobody")]
    await recommend(client, shelf)
    assert await db.global_book_metadata.count_documents({"source": "seed", "cover_image_url": {"$ne": None}}) == 0

    await db.enrichment_log.delete_many({})
    target = (await recommend(client, shelf))["recommendations"][0]
    await db.enrichment_log.delete_many({})
    upstream.google = lambda q: [google_volume("x", target["title"], target["author"])]
    await recommend(client, shelf)
    assert (await db.global_book_metadata.find_one({"_id": target["id"]}))["cover_image_url"]


# --- optional LLM ------------------------------------------------------------------------


@pytest.fixture
def provider(monkeypatch):
    def use(name):
        monkeypatch.setattr(settings, "LLM_PROVIDER", name)
        monkeypatch.setattr(settings, "OPENAI_API_KEY", "fake-key")
        monkeypatch.setattr(settings, "GEMINI_API_KEY", "fake-key")
        monkeypatch.setattr(settings, "OLLAMA_BASE_URL", "http://ollama.test")

    return use


def ids_of(body):
    return [item["id"] for item in body["recommendations"]]


@pytest.mark.parametrize("name", ["openai", "gemini", "ollama"])
async def test_llm_may_reorder_but_not_rewrite(client, upstream, shelf, provider, name):
    local = await recommend(client, shelf, limit=12)
    provider(name)
    upstream.llm = lambda prompt: json.dumps({"ids": [c["id"] for c in json.loads(prompt)["candidates"]][::-1]})
    body = await recommend(client, shelf, limit=12)
    assert body["engine"] == "llm"
    assert ids_of(body) == ids_of(local)[::-1]
    assert {i["id"]: i["why"] for i in body["recommendations"]} == {i["id"]: i["why"] for i in local["recommendations"]}


async def test_invented_repeated_and_missing_ids_are_harmless(client, upstream, shelf, provider):
    local = ids_of(await recommend(client, shelf, limit=12))
    provider("openai")
    upstream.llm = json.dumps({"ids": ["made-up", local[5], local[5], "seed_dune"]})
    body = await recommend(client, shelf)
    assert body["engine"] == "llm"
    assert ids_of(body) == [local[5], *local[:5]]


@pytest.mark.parametrize(
    "reply",
    [401, 503, httpx.ReadTimeout("slow"), "Sure! Here you go", '{"ids": [', '{"ids": []}', '{"ids": ["x"]}',
     '{"ids": 3}', '{"ids": [{}]}', "null", "[]"],
)
async def test_any_llm_failure_leaves_the_local_result(client, upstream, shelf, provider, reply):
    local = await recommend(client, shelf)
    provider("openai")
    upstream.llm = reply
    assert await recommend(client, shelf) == local
    # A dead key is not retried on every request.
    assert await recommend(client, shelf) == local
    assert upstream.count("openai") == 1


async def test_a_slow_llm_costs_at_most_the_timeout(client, upstream, shelf, provider, monkeypatch):
    local = await recommend(client, shelf)
    provider("openai")
    monkeypatch.setattr(settings, "LLM_TIMEOUT_SEC", 0.2)
    upstream.delay = 5
    started = asyncio.get_running_loop().time()
    body = await recommend(client, shelf)
    assert body == local
    assert asyncio.get_running_loop().time() - started < 2


async def test_provider_without_its_key_is_off(monkeypatch):
    for name in ("openai", "gemini", "anthropic", "nonsense"):
        monkeypatch.setattr(settings, "LLM_PROVIDER", name)
        for key in ("OPENAI_API_KEY", "GEMINI_API_KEY", "ANTHROPIC_API_KEY"):
            monkeypatch.setattr(settings, key, None)
        assert not llm.reranker.enabled


async def test_anthropic_goes_through_the_official_sdk(monkeypatch):
    import anthropic

    seen = {}

    class Messages:
        async def create(self, **kwargs):
            seen.update(kwargs)
            text = type("Block", (), {"type": "text", "text": '{"ids": ["b", "a"]}'})
            thinking = type("Block", (), {"type": "thinking"})
            return type("Reply", (), {"stop_reason": "end_turn", "content": [thinking, text]})

    class Client:
        def __init__(self, **kwargs):
            seen["client"] = kwargs
            self.messages = Messages()

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            pass

    monkeypatch.setattr(anthropic, "AsyncAnthropic", Client)
    monkeypatch.setattr(settings, "LLM_PROVIDER", "anthropic")
    monkeypatch.setattr(settings, "ANTHROPIC_API_KEY", "fake-key")
    monkeypatch.setattr(llm.reranker, "_down_until", 0.0)
    assert await llm.reranker.order([], [{"_id": "a"}, {"_id": "b"}]) == ["b", "a"]
    assert seen["client"]["max_retries"] == 0
    assert seen["output_config"]["format"]["schema"] == llm.SCHEMA
