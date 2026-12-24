"""What running in public, and on Vercel, adds: limits, start-up that finishes first, and the files Vercel reads."""
import json
import os
import uuid
from pathlib import Path

import httpx
import pytest
from pymongo.errors import OperationFailure, ServerSelectionTimeoutError

from app import main
from app.config import LOCAL_MONGODB, Settings, settings
from app.core import limits
from app.core import startup as startup_module
from app.db import mongodb
from tests.conftest import MONGO_URL
from tests.fakes import FakeEmbedder

ROOT = Path(__file__).parents[2]
SEARCH = "/api/v1/books/search?q=dune&source=cache"


async def test_searches_are_limited_sooner_than_the_rest(client, session, monkeypatch):
    monkeypatch.setattr(settings, "RATE_LIMIT_SEARCH_PER_MINUTE", 2)
    monkeypatch.setattr(settings, "RATE_LIMIT_PER_MINUTE", 5)
    assert [(await client.get(SEARCH)).status_code for _ in range(3)] == [200, 200, 429]
    refused = await client.get(SEARCH)
    assert 1 <= int(refused.headers["Retry-After"]) <= 60 and "Try again" in refused.json()["detail"]
    assert (await client.get("/api/v1/dashboard/", headers=session)).status_code == 200
    assert (await client.get("/api/v1/dashboard/", headers=session)).status_code == 429
    assert (await client.get("/health")).status_code == 200


def test_the_limit_starts_again_after_a_minute_and_remembers_only_so_many(monkeypatch):
    clock = [0.0]
    monkeypatch.setattr(limits.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(limits, "ADDRESSES", 3)
    limiter = limits.Limiter()
    assert [limiter.wait("all", "a", 1) for _ in range(2)] == [None, 60]
    clock[0] = 60.0
    assert limiter.wait("all", "a", 1) is None
    for address in "bcdef":
        limiter.wait("all", address, 1)
    assert len(limiter._seen) == 3


@pytest.mark.parametrize("serverless,statuses", [(False, [200, 429]), (True, [200, 200])])
async def test_a_forwarded_address_is_believed_only_on_vercel(client, monkeypatch, serverless, statuses):
    monkeypatch.setattr(settings, "SERVERLESS", serverless)
    monkeypatch.setattr(settings, "RATE_LIMIT_SEARCH_PER_MINUTE", 1)
    found = [(await client.get(SEARCH, headers={"X-Forwarded-For": f"203.0.113.{i}"})).status_code for i in range(2)]
    assert found == statuses


async def test_a_shelf_has_a_limit(client, session, seed_book, monkeypatch):
    monkeypatch.setattr(settings, "MAX_SHELF", 1)
    for book, status in (("111", 200), ("222", 409)):
        await seed_book(book)
        assert (await client.post("/api/v1/books/", json={"isbn": book}, headers=session)).status_code == status


async def test_on_vercel_everything_is_ready_before_the_first_request(mongo_available, monkeypatch):
    name = f"bookve_test_{uuid.uuid4().hex[:12]}"
    fake = FakeEmbedder()
    fake.ready = False
    monkeypatch.setattr(main, "embedder", fake)
    monkeypatch.setattr(settings, "MONGODB_URL", MONGO_URL)
    monkeypatch.setattr(settings, "DATABASE_NAME", name)
    monkeypatch.setattr(settings, "SERVERLESS", True)
    async with main.lifespan(main.app):
        try:
            assert (await main.health_check())["engine"] == "learned"
        finally:
            main.engine.ready = False
            await mongodb.mongodb.client.drop_database(name)


@pytest.mark.parametrize("name", ["MONGODB_URL", "MONGODB_URI", "BOOKVE_MONGODB_URI"])
def test_the_names_atlas_gives_the_address_are_understood(monkeypatch, name):
    for other in [key for key in os.environ if "MONGODB_UR" in key]:
        monkeypatch.delenv(other)
    monkeypatch.setenv("TEST_MONGODB_URL", "mongodb://tests.test/")
    assert Settings(_env_file=None).MONGODB_URL == LOCAL_MONGODB
    monkeypatch.setenv(name, "mongodb://atlas.test/")
    assert Settings(_env_file=None).MONGODB_URL == "mongodb://atlas.test/"


async def ask(path):
    transport = httpx.ASGITransport(app=main.app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.get(path)
        return response.status_code, response.json()


async def test_without_a_database_it_says_so_and_recovers(mongo_available, monkeypatch):
    name = f"bookve_test_{uuid.uuid4().hex[:12]}"
    fresh = startup_module.Startup()
    monkeypatch.setattr(main, "startup", fresh)
    monkeypatch.setattr(startup_module, "startup", fresh)
    monkeypatch.setattr(main.embedder, "load", lambda: False)
    monkeypatch.setattr(settings, "SERVERLESS", True)
    monkeypatch.setattr(settings, "DATABASE_NAME", name)
    monkeypatch.setattr(settings, "MONGODB_URL", LOCAL_MONGODB)
    async with main.lifespan(main.app):
        try:
            for path in ("/health", "/api/v1/books/search?q=dune"):
                status, body = await ask(path)
                assert status == 503 and "MONGODB_URI is not set" in json.dumps(body)

            monkeypatch.setattr(settings, "MONGODB_URL", f"{MONGO_URL}/")
            assert (await ask("/health"))[0] == 503  # not on every request
            monkeypatch.setattr(startup_module, "RETRY_AFTER_SEC", 0)
            assert await ask("/health") == (200, {"status": "healthy", "engine": "learned"})
            assert (await ask("/api/v1/books/search?q=dune&source=cache"))[0] == 200
        finally:
            main.engine.ready = False
            await mongodb.mongodb.client.drop_database(name)


@pytest.mark.parametrize(
    "error,advice", [(ServerSelectionTimeoutError, "0.0.0.0/0"), (OperationFailure, "user and password")]
)
async def test_a_database_problem_is_explained_without_its_address(monkeypatch, error, advice):
    async def fail():
        raise error("mongodb+srv://reader:secret@cluster.test")

    monkeypatch.setattr(settings, "MONGODB_URL", "mongodb+srv://reader:secret@cluster.test")
    startup = startup_module.Startup()
    await startup.run(fail)
    assert advice in startup.problem and "secret" not in startup.problem and "cluster.test" not in startup.problem


def test_vercel_installs_the_app_without_the_text_model():
    # Its builder takes the packages from pyproject.toml if there is one, and does not follow "-r other.txt".
    backend = ROOT / "backend"
    assert not (backend / "pyproject.toml").exists()
    lines = (backend / "requirements.txt").read_text().splitlines()
    assert not [line for line in lines if line.startswith(("-", "onnxruntime", "tokenizers"))]
    assert "-r requirements.txt" in (backend / "requirements-text-model.txt").read_text()


def test_vercel_makes_only_the_two_services_public():
    config = json.loads((ROOT / "vercel.json").read_text())
    assert {name: service["root"] for name, service in config["services"].items()} == {
        "backend": "backend",
        "frontend": "frontend",
    }
    assert config["services"]["backend"]["entrypoint"] == "app.main:app" and main.app
    routes = [(rule["source"], rule["destination"]["service"]) for rule in config["rewrites"]]
    assert routes == [("/api/(.*)", "backend"), ("/health", "backend"), ("/(.*)", "frontend")]
    assert settings.API_V1_STR.startswith("/api/")
