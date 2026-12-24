import os
import socket
import uuid
from datetime import datetime, timedelta

import httpx
import pytest
from pymongo import MongoClient

from app.config import settings
from app.core.http import close_client
from app.core.limits import limiter
from app.db import mongodb as mongo_module
from app.main import app
from app.recommender import llm, service, vectors
from tests.fakes import FakeEmbedder, FakeUpstream

MONGO_URL = os.environ.get("TEST_MONGODB_URL", "mongodb://localhost:27017")


@pytest.fixture(scope="session")
def mongo_available():
    """The API tests need a real MongoDB. Without one they fail; they are never skipped quietly."""
    try:
        MongoClient(MONGO_URL, serverSelectionTimeoutMS=2000).admin.command("ping")
    except Exception as exc:
        pytest.exit(f"MongoDB not reachable at TEST_MONGODB_URL={MONGO_URL}: {exc}", returncode=2)


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    """No test may resolve a non-local host, and no test sees the developer's own keys."""
    real = socket.getaddrinfo

    def guard(host, *args, **kwargs):
        if host not in ("localhost", "127.0.0.1", "::1"):
            raise OSError(f"network access blocked in tests: {host}")
        return real(host, *args, **kwargs)

    monkeypatch.setattr(socket, "getaddrinfo", guard)
    limiter.clear()  # every test calls from the same address
    monkeypatch.setattr(settings, "LLM_PROVIDER", "none")
    monkeypatch.setattr(settings, "GOOGLE_BOOKS_API_KEY", None)


@pytest.fixture
def upstream(monkeypatch):
    fake = FakeUpstream()

    async def handle(_self, request):
        return await fake.handle(request)

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", handle)
    return fake


@pytest.fixture
def embedder(monkeypatch):
    fake = FakeEmbedder()
    monkeypatch.setattr(service, "embedder", fake)
    monkeypatch.setattr(vectors, "embedder", fake)
    return fake


@pytest.fixture
async def db(mongo_available):
    name = f"bookve_test_{uuid.uuid4().hex[:12]}"
    await mongo_module.connect_to_mongo(MONGO_URL, name)
    yield mongo_module.get_database()
    await mongo_module.mongodb.client.drop_database(name)
    await mongo_module.close_mongo_connection()


@pytest.fixture
async def client(db, upstream, embedder, monkeypatch):
    monkeypatch.setattr(llm.reranker, "_down_until", 0.0)
    transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        yield c
    await close_client()


@pytest.fixture
def session():
    return {"X-Session-ID": str(uuid.uuid4())}


@pytest.fixture
def stranger():
    return {"X-Session-ID": str(uuid.uuid4())}


@pytest.fixture
def seed_book(db):
    async def _seed(book_id, title="Title", author="Author", age_days=0, **extra):
        doc = {
            "_id": book_id,
            "title": title,
            "author": author,
            "total_pages": 300,
            "cover_image_url": f"https://covers.test/{book_id}.jpg",
            "description": f"About {title}.",
            "categories": ["Fiction"],
            "is_webnovel": False,
            "source": "google",
            "last_api_update": datetime.utcnow() - timedelta(days=age_days),
            "ttl_days": 30,
            **extra,
        }
        await db.global_book_metadata.insert_one(doc)
        return doc

    return _seed


@pytest.fixture
def own(db):
    """Put a cached book on a session's shelf."""

    async def _own(session, book_id, status="Completed"):
        now = datetime.utcnow()
        result = await db.user_books.insert_one(
            {
                "user_id": session["X-Session-ID"],
                "book_ref_id": book_id,
                "pages_read": 0,
                "status": status,
                "notes": [],
                "added_at": now,
                "last_updated": now,
                "is_webnovel": False,
            }
        )
        return str(result.inserted_id)

    return _own
