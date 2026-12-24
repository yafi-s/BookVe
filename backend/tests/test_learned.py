"""The learned recommender: the shipped files, the matching of titles, and the picks for real shelves."""
import httpx
import numpy as np
import pytest

from app.core.enrichment import _find_cover
from app.recommender import ranking
from app.recommender.learned import trees
from app.recommender.learned.engine import DATA, Engine, engine
from app.recommender.learned.library import SERIES, Library, load_entries
from app.seed import load_catalog, seed_database, seed_library
from tests.fakes import google_volume
from tests.test_recommendations_api import CARD, recommend


@pytest.fixture(scope="module", autouse=True)
def loaded():
    assert engine.load()
    yield
    engine.ready = False


@pytest.fixture
async def library(db):
    await seed_database(db)
    await seed_library(db)


def by_title(title, kind="book"):
    return next(e["id"] for e in load_entries() if e["title"] == title and e["kind"] == kind)


# --- the files --------------------------------------------------------------------


def test_library_is_well_formed():
    entries = load_entries()
    assert len({entry["id"] for entry in entries}) == len(entries)
    assert {entry["kind"] for entry in entries} == {"book", *SERIES}
    assert all(entry["title"] and entry["author"] for entry in entries)
    assert not any("description" in entry for entry in entries)
    seeds = {book["id"] for book in load_catalog()}
    assert seeds <= {entry["id"] for entry in entries}


def test_nothing_sexually_explicit_is_in_the_library():
    explicit = {"hentai", "erotica", "ecchi", "smut", "adult"}
    for entry in load_entries():
        labels = [*entry.get("categories", []), *entry.get("themes", [])]
        assert not explicit & {label.lower() for label in labels}, entry["title"]


def test_a_damaged_file_is_refused(tmp_path, monkeypatch):
    for file in DATA.iterdir():
        (tmp_path / file.name).write_bytes(file.read_bytes())
    monkeypatch.setattr("app.recommender.learned.engine.DATA", tmp_path)
    assert Engine().load()
    (tmp_path / "books.npz").write_bytes((tmp_path / "books.npz").read_bytes()[:-1] + b"x")
    assert not Engine().load()


def test_trees_walk_to_the_right_leaf():
    # x0 < 1 ? (x1 < 5 ? 10 : 20) : 30, and a second tree that is a single leaf.
    tree = {
        "left_children": [1, 3, -1, -1, -1], "right_children": [2, 4, -1, -1, -1], "split_indices": [0, 1, 0, 0, 0],
        "split_conditions": [1.0, 5.0, 30.0, 10.0, 20.0], "default_left": [0, 1, 0, 0, 0],
    }  # fmt: skip
    leaf = {
        "left_children": [-1], "right_children": [-1], "split_indices": [0],
        "split_conditions": [0.5], "default_left": [0],
    }  # fmt: skip
    model = {"learner": {"gradient_booster": {"model": {"trees": [tree, leaf]}}}}
    rows = np.array([[0, 4], [0, 5], [1, 0], [np.nan, 0], [0, np.nan]])
    assert trees.predict(trees.pack(model, 2), rows).tolist() == [10.5, 20.5, 30.5, 30.5, 10.5]
    assert trees.predict(trees.pack(model, 1), rows[:1]).tolist() == [10]


# --- matching ---------------------------------------------------------------------


@pytest.mark.parametrize(
    "book,title",
    [
        ({"title": "Dune (Dune Chronicles, #1)", "author": "Frank Herbert"}, "Dune"),
        ({"title": "Solo Leveling, Vol. 3 (comic)", "author": "Chugong"}, "Solo Leveling"),
        ({"title": "Shingeki no Kyojin", "author": "Isayama Hajime"}, "Attack on Titan"),
        ({"title": "Berserk 12", "author": "Someone", "categories": ["Comics & Graphic Novels"]}, "Berserk"),
        ({"title": "Monster", "author": "Walter Dean Myers"}, None),
        ({"title": "A Book Nobody Has Heard Of", "author": "Nobody"}, None),
    ],
)
def test_a_shelf_book_finds_its_title(book, title):
    place = engine.place(book)
    if title is None:
        # "Monster" by another author may be a book the models know, but never the manga.
        assert place is None or not place.is_series
    else:
        names = {entry["id"]: entry["title"] for entry in load_entries()}
        assert names[engine.library.ids[place.is_series][place.number]] == title


def test_the_first_and_most_read_title_wins():
    entry = {"kind": "manga", "author": "A B", "title": "Same"}
    library = Library([{**entry, "id": "one", "number": 0}, {**entry, "id": "two", "number": 1}])
    assert library.place({"title": "Same", "author": "B"}).number == 0


# --- picks ------------------------------------------------------------------------


async def test_books_come_from_what_readers_loved(client, session, own, library):
    for title in ("The Hobbit", "The Fellowship of the Ring", "A Game of Thrones"):
        await own(session, by_title(title))
    body = await recommend(client, session, limit=12)
    assert body["engine"] == "learned"
    picks = body["recommendations"]
    assert len(picks) == 12 and all(set(pick) == CARD for pick in picks)
    assert {pick["kind"] for pick in picks} == {"book"}
    assert "The Eye of the World" in {pick["title"] for pick in picks}
    assert sum("Fantasy" in pick["categories"] for pick in picks) >= 6
    assert any("% of readers who loved" in pick["why"] for pick in picks)
    shelf = {"The Hobbit", "The Fellowship of the Ring", "A Game of Thrones"}
    assert all({cause["title"] for cause in pick["because_of"]} <= shelf for pick in picks)


async def test_every_taste_on_a_shelf_is_served(client, session, own, library):
    tastes = ("Dune", "The Night Circus", "Beloved")
    for title in tastes:
        await own(session, by_title(title))
    picks = (await recommend(client, session, limit=6))["recommendations"]
    assert sorted(cause["title"] for pick in picks for cause in pick["because_of"]) == sorted(2 * tastes)
    assert {"The Bluest Eye", "The Color Purple"} & {pick["title"] for pick in picks}


def test_fame_counts_against_a_work():
    books = engine.books
    shelf = np.array([engine.place({"_id": by_title(title)}).number for title in ("Dune", "Foundation")])
    works, score, _ = books.scores(shelf)
    known = books.a["popularity"][books._first[works]]
    straight = known[np.argsort(-score)[:12]].mean()
    chosen = [books._first[choice.work] for choice in books.choose(shelf, np.ones(2), 12)]
    assert books.a["popularity"][chosen].mean() < straight


async def test_a_series_already_started_is_not_a_discovery(client, session, own, library):
    await own(session, by_title("Harry Potter and the Goblet of Fire"))
    await own(session, by_title("The Hunger Games"))
    titles = [pick["title"] for pick in (await recommend(client, session, limit=12))["recommendations"]]
    assert not [title for title in titles if "Harry Potter" in title or title in ("Catching Fire", "Mockingjay")]


async def test_manhwa_leads_to_series(client, session, own, library):
    await own(session, by_title("Solo Leveling", "manhwa"))
    picks = (await recommend(client, session, limit=12))["recommendations"]
    assert len(picks) == 12 and all(pick["kind"] in SERIES for pick in picks)
    assert sum(pick["kind"] == "manhwa" for pick in picks) >= 3
    assert not any("Solo Leveling" in pick["title"] for pick in picks)


async def test_a_mixed_shelf_gets_both_in_proportion(client, session, own, library):
    for title in ("Dune", "Foundation"):
        await own(session, by_title(title))
    await own(session, by_title("Berserk", "manga"))
    picks = (await recommend(client, session, limit=6))["recommendations"]
    assert sum(pick["kind"] == "book" for pick in picks) == 4


@pytest.mark.parametrize("start,kind", [(("Gone Girl", "book"), "comics"), (("Berserk", "manga"), "books")])
async def test_asking_for_the_other_medium_crosses_over(client, session, own, library, start, kind):
    await own(session, by_title(*start))
    picks = (await recommend(client, session, limit=6, kind=kind))["recommendations"]
    assert len(picks) == 6
    assert all((pick["kind"] == "book") == (kind == "books") for pick in picks)


async def test_a_series_gets_the_cover_of_one_of_its_volumes(client, upstream, db, library):
    item = {"id": by_title("Tower of God", "manhwa"), "title": "Tower of God", "author": "SIU", "cover_image_url": None}
    upstream.google = lambda query: [
        google_volume("1", "The Tower of God: A Novel", "Someone"),
        google_volume("2", "Tower of God Volume One", "S.I.U.", categories=["Comics & Graphic Novels"]),
        google_volume("3", "Tower of God, Vol. 2", "S.I.U.", categories=["Comics & Graphic Novels"]),
    ]
    await _find_cover(db, item)
    assert upstream.calls[-1]["query"] == "Tower of God Vol. 1 SIU"
    stored = await db.global_book_metadata.find_one({"_id": item["id"]})
    assert stored["cover_image_url"] == "https://covers.test/3.jpg"


async def test_an_unknown_book_still_counts(client, session, own, library, seed_book):
    await seed_book("new", title="Reactor Dreams", author="Q", description="A physicist on a space station.")
    await own(session, "new")
    await own(session, by_title("Pride and Prejudice"))
    body = await recommend(client, session, limit=6)
    assert body["engine"] == "learned" and len(body["recommendations"]) == 6
    assert any(cause["title"] == "Reactor Dreams" for p in body["recommendations"] for cause in p["because_of"])


async def test_no_shelf_book_known_falls_back(client, session, own, library, seed_book):
    await seed_book("new", title="Reactor Dreams", author="Q", description="A physicist on a space station.")
    await own(session, "new")
    body = await recommend(client, session)
    assert body["engine"] == "local" and body["recommendations"]


async def test_unknown_kind_is_refused(client, session):
    assert (await client.get("/api/v1/recommendations/?kind=films", headers=session)).status_code == 422


async def test_series_are_searchable_and_counted_in_chapters(client, session, library):
    found = (await client.get("/api/v1/books/search?q=Shingeki no Kyojin&source=cache")).json()
    titan = next(book for book in found if book["title"] == "Attack on Titan")
    assert (titan["kind"], titan["total_pages"]) == ("manga", titan["chapters"])
    added = await client.post("/api/v1/books/", headers=session, json={"isbn": titan["isbn"]})
    assert added.json()["book_metadata"]["kind"] == "manga"


async def test_light_novels_are_found_with_every_source_down(client, upstream, library):
    upstream.google = httpx.ConnectError("down")
    found = (await client.get("/api/v1/books/search?q=Spice and Wolf")).json()
    assert any(book["kind"] == "light novel" for book in found)


async def test_library_is_stored_once(db):
    assert await seed_library(db) > 15_000
    assert await seed_library(db) == 0


def test_share_out_follows_the_weights_and_the_author_cap():
    def picks(name, author=None):
        return [ranking.Pick(book={"title": f"{name}{i}", "author": author or f"{name} {i}"}) for i in range(9)]

    chosen = ranking.share_out([(3.0, picks("a")), (1.0, picks("b"))], 8)
    assert sum(pick.book["title"].startswith("a") for pick in chosen) == 6
    assert len(ranking.share_out([(1.0, picks("a", "Same Person"))], 8)) == ranking.MAX_PER_AUTHOR
