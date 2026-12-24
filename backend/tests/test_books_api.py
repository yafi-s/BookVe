import asyncio
import logging

import httpx
import pytest

from app.config import settings
from tests.fakes import google_volume

BOOKS = "/api/v1/books"
OUTAGES = [503, httpx.ReadTimeout("slow"), httpx.ConnectError("down")]


async def titles(client, path, **params):
    response = await client.get(f"{BOOKS}/{path}", params=params)
    assert response.status_code == 200, response.text
    return [book["title"] for book in response.json()]


# --- the main path ------------------------------------------------------------


async def test_add_progress_note_dashboard_delete(client, upstream, session):
    upstream.google = [google_volume("9780441013593", "Dune", "Frank Herbert", pages=600)]
    added = await client.post(f"{BOOKS}/", json={"isbn": "9780441013593"}, headers=session)
    assert added.status_code == 200
    book_id = added.json()["id"]
    assert added.json()["book_metadata"]["title"] == "Dune"
    assert added.json()["book_metadata"]["published_year"] == 1965

    half = await client.put(f"{BOOKS}/{book_id}", json={"pages_read": 300}, headers=session)
    assert (half.json()["status"], half.json()["pages_read"]) == ("Reading", 300)
    done = await client.put(f"{BOOKS}/{book_id}", json={"pages_read": 9999}, headers=session)
    assert (done.json()["status"], done.json()["pages_read"]) == ("Completed", 600)

    note = await client.post(f"{BOOKS}/{book_id}/notes", json={"text": "spice"}, headers=session)
    assert note.status_code == 200
    notes = await client.get(f"{BOOKS}/{book_id}/notes", headers=session)
    assert [n["text"] for n in notes.json()] == ["spice"]

    board = (await client.get("/api/v1/dashboard/", headers=session)).json()
    assert (board["total_books"], board["completed_count"], board["reading_count"]) == (1, 1, 0)

    assert (await client.delete(f"{BOOKS}/{book_id}", headers=session)).status_code == 200
    assert (await client.get("/api/v1/dashboard/", headers=session)).json()["total_books"] == 0


async def test_same_book_added_five_times_at_once_is_stored_once(client, upstream, session, db):
    upstream.google = [google_volume("111", "Dune")]
    responses = await asyncio.gather(
        *(client.post(f"{BOOKS}/", json={"isbn": "111"}, headers=session) for _ in range(5))
    )
    assert sorted(r.status_code for r in responses) == [200, 409, 409, 409, 409]
    assert await db.user_books.count_documents({}) == 1


async def test_fresh_cache_skips_the_upstream(client, upstream, session, seed_book):
    await seed_book("111", "Dune")
    assert (await client.post(f"{BOOKS}/", json={"isbn": "111"}, headers=session)).status_code == 200
    assert upstream.calls == []


# --- one session cannot touch another's shelf -----------------------------------


@pytest.mark.parametrize(
    "method,suffix,body",
    [
        ("PUT", "", {"pages_read": 5}),
        ("DELETE", "", None),
        ("GET", "/notes", None),
        ("POST", "/notes", {"text": "intruder"}),
        ("DELETE", "/notes/{note_id}", None),
    ],
)
async def test_another_session_gets_404_and_changes_nothing(
    client, session, stranger, seed_book, own, db, method, suffix, body
):
    await seed_book("111")
    book_id = await own(session, "111")
    note = (await client.post(f"{BOOKS}/{book_id}/notes", json={"text": "private"}, headers=session)).json()
    before = await db.user_books.find_one({})

    url = f"{BOOKS}/{book_id}{suffix.format(note_id=note['note_id'])}"
    response = await client.request(method, url, json=body, headers=stranger)

    assert response.status_code == 404
    assert "private" not in response.text
    assert await db.user_books.find_one({}) == before


async def test_dashboard_lists_only_own_books(client, session, stranger, seed_book, own):
    await seed_book("111", "Mine")
    await seed_book("222", "Theirs")
    await own(session, "111")
    await own(stranger, "222")
    board = (await client.get("/api/v1/dashboard/", headers=session)).json()
    assert [b["book_metadata"]["title"] for b in board["books"]] == ["Mine"]


async def test_hand_typed_book_cannot_rename_the_shared_one(client, upstream, session, stranger):
    """Adding an unknown ISBN by hand used to write the shared cache under that ISBN."""
    upstream.google = 503
    typed = {"isbn": "9780441013593", "title": "Buy my course", "author": "Spammer"}
    first = await client.post(f"{BOOKS}/", json=typed, headers=session)
    assert first.json()["book_metadata"]["title"] == "Buy my course"
    assert (await client.post(f"{BOOKS}/", json=typed, headers=session)).status_code == 409

    assert await titles(client, "search", q="course") == []
    assert await titles(client, "search/predictive", q="course") == []
    upstream.google = [google_volume("9780441013593", "Dune")]
    theirs = await client.post(f"{BOOKS}/", json={"isbn": "9780441013593"}, headers=stranger)
    assert theirs.json()["book_metadata"]["title"] == "Dune"


@pytest.mark.parametrize("header", [{}, {"X-Session-ID": "1"}, {"X-Session-ID": "0" * 32}])
@pytest.mark.parametrize("path", ["/api/v1/dashboard/", "/api/v1/recommendations/", f"{BOOKS}/{'a' * 24}/notes"])
async def test_missing_or_guessable_session_is_401(client, path, header):
    assert (await client.get(path, headers=header)).status_code == 401


async def test_issued_session_works_and_is_not_logged(client, caplog):
    with caplog.at_level(logging.INFO):
        issued = (await client.post("/api/v1/session")).json()["session_id"]
        assert (await client.get("/api/v1/dashboard", headers={"X-Session-ID": issued})).status_code == 200
    assert issued not in caplog.text


# --- regressions ----------------------------------------------------------------


async def test_deleting_a_missing_note_is_404(client, session, seed_book, own):
    """It used to report success, because the same update always changed last_updated."""
    await seed_book("111")
    book_id = await own(session, "111")
    assert (await client.delete(f"{BOOKS}/{book_id}/notes/nope", headers=session)).status_code == 404


@pytest.mark.parametrize("query", ["C++ (", "[", "*abc", "\\"])
@pytest.mark.parametrize("path", ["search", "search/predictive"])
async def test_search_text_is_not_a_regular_expression(client, seed_book, path, query):
    await seed_book("111", "Dune")
    await seed_book("222", f"Learn {query}x")
    assert await titles(client, path, q=query.ljust(2)) == [f"Learn {query}x"]


async def test_incomplete_cached_metadata_does_not_break_search(client, seed_book):
    await seed_book("111", "Dune", author=None, total_pages=None)
    await seed_book("222", "Dune Messiah", categories=None)
    assert await titles(client, "search", q="dune") == ["Dune Messiah"]


async def test_adding_without_an_isbn_works_by_hand_and_is_404_otherwise(client, session):
    assert (await client.post(f"{BOOKS}/", json={"title": "My Zine"}, headers=session)).status_code == 404
    typed = await client.post(f"{BOOKS}/", json={"title": "My Zine", "author": "Me"}, headers=session)
    assert typed.status_code == 200


async def test_isbn_lookup_rejects_a_different_book(client, upstream, session):
    upstream.google = [google_volume("999", "Something Else")]
    assert (await client.post(f"{BOOKS}/", json={"isbn": "111"}, headers=session)).status_code == 404


async def test_google_volume_without_isbn_is_fetched_by_its_id(client, upstream, session):
    upstream.google = [google_volume(None, "Old Book", volume_id="abc")]
    added = await client.post(f"{BOOKS}/", json={"isbn": "google_abc"}, headers=session)
    assert added.json()["book_metadata"]["title"] == "Old Book"
    assert upstream.calls[0]["query"] == "abc"


async def test_stale_metadata_survives_an_upstream_outage(client, upstream, session, seed_book, db):
    """An outage used to overwrite good cached metadata with a stub of zero pages."""
    await seed_book("111", "Dune", age_days=90)
    upstream.google = 503
    body = {"isbn": "111", "title": "Dune", "author": "Frank Herbert"}
    added = await client.post(f"{BOOKS}/", json=body, headers=session)
    assert added.json()["book_metadata"]["total_pages"] == 300
    assert (await db.global_book_metadata.find_one({"_id": "111"}))["total_pages"] == 300


@pytest.mark.parametrize("body", [{"pages_read": -1}, {"status": "Burned"}, {"pages_read": "many"}])
async def test_invalid_progress_is_422(client, session, seed_book, own, body):
    await seed_book("111")
    book_id = await own(session, "111")
    assert (await client.put(f"{BOOKS}/{book_id}", json=body, headers=session)).status_code == 422


async def test_progress_with_unknown_length_or_lost_metadata(client, session, seed_book, own, db):
    await seed_book("111", total_pages=None)
    book_id = await own(session, "111", "Reading")
    assert (await client.put(f"{BOOKS}/{book_id}", json={"pages_read": 5}, headers=session)).json()["pages_read"] == 5
    await db.global_book_metadata.delete_many({})
    lost = await client.put(f"{BOOKS}/{book_id}", json={"pages_read": 6}, headers=session)
    assert (lost.status_code, lost.json()["book_metadata"]) == (200, None)


@pytest.mark.parametrize("text", ["", "   ", "x" * 5001])
async def test_empty_or_huge_note_is_422(client, session, seed_book, own, text):
    await seed_book("111")
    book_id = await own(session, "111")
    assert (await client.post(f"{BOOKS}/{book_id}/notes", json={"text": text}, headers=session)).status_code == 422


async def test_notes_per_book_are_capped(client, session, seed_book, own, monkeypatch):
    monkeypatch.setattr("app.api.endpoints.books.MAX_NOTES", 2)
    await seed_book("111")
    book_id = await own(session, "111")
    codes = [
        (await client.post(f"{BOOKS}/{book_id}/notes", json={"text": "n"}, headers=session)).status_code
        for _ in range(3)
    ]
    assert codes == [200, 200, 409]


# --- search sources ---------------------------------------------------------------


@pytest.mark.parametrize("failure", OUTAGES)
@pytest.mark.parametrize("path", ["search", "search/predictive"])
async def test_search_works_from_the_catalogue_when_google_fails(client, upstream, seed_book, path, failure):
    await seed_book("111", "Dune")
    upstream.google = failure
    assert await titles(client, path, q="dune") == ["Dune"]


async def test_search_merges_sources_and_drops_zero_page_books(client, upstream, seed_book):
    await seed_book("mal_7", "Dune LN", source="library", is_webnovel=True, kind="light novel")
    upstream.google = [google_volume("111", "Dune"), google_volume("222", "Dune Notes", pages=0)]
    assert await titles(client, "search", q="dune") == ["Dune LN", "Dune"]
    assert "Dune LN" not in await titles(client, "search", q="dune", include_webnovels=False)


@pytest.mark.parametrize("path", ["search", "search/predictive"])
async def test_search_asks_google_and_nobody_else(client, upstream, path):
    await titles(client, path, q="dune")
    assert [call["kind"] for call in upstream.calls] == ["google"]


async def test_titles_cached_from_anilist_are_kept_but_not_offered(client, upstream, seed_book, own, session):
    await seed_book("anilist_7", "Dune LN", source="anilist", is_webnovel=True, categories=["Fantasy"])
    await own(session, "anilist_7")
    for path in ("search", "search/predictive"):
        assert await titles(client, path, q="dune") == []
    shelf = (await client.get("/api/v1/dashboard/", headers=session)).json()["books"]
    assert [entry["book_metadata"]["title"] for entry in shelf] == ["Dune LN"]


async def test_live_edition_replaces_the_coverless_starter_entry(client, upstream, seed_book):
    await seed_book("seed_dune", "Dune", "Frank Herbert", source="seed", cover_image_url=None)
    upstream.google = [google_volume("111", "Dune (Deluxe Edition)", "Frank Herbert")]
    assert await titles(client, "search", q="dune") == ["Dune (Deluxe Edition)"]
    upstream.google = 503
    assert "Dune" in await titles(client, "search", q="dune")


async def test_google_key_stays_out_of_urls_and_logs(client, upstream, monkeypatch, caplog):
    """httpx logs every URL at INFO, and its errors quote them."""
    monkeypatch.setattr(settings, "GOOGLE_BOOKS_API_KEY", "fake-google-key")
    upstream.google = 403
    with caplog.at_level(logging.DEBUG):
        await titles(client, "search", q="dune")
    call = next(c for c in upstream.calls if c["kind"] == "google")
    assert call["headers"]["x-goog-api-key"] == "fake-google-key"
    assert "fake-google-key" not in call["url"] + caplog.text
