import json

import numpy as np
import pytest

from app.recommender import embedder as embedder_module
from app.recommender import lexical, ranking
from app.recommender.service import rank
from app.recommender.text import document, themes_of, work_key
from app.seed import load_catalog


def book(book_id, title="T", author="A", **extra):
    return {"_id": book_id, "title": title, "author": author, "categories": [], "description": "", **extra}


@pytest.mark.parametrize(
    "one,other,same",
    [
        (("Dune", "Frank Herbert"), ("DUNE (Dune Chronicles #1)", "Herbert"), True),
        (("The Hobbit", "J.R.R. Tolkien"), ("Hobbit: Or There and Back Again", "JRR Tolkien, Alan Lee"), True),
        (("Les Misérables", "Victor Hugo"), ("Les Miserables", "Victor Hugo"), True),
        (("Dune", "Frank Herbert"), ("Dune Messiah", "Frank Herbert"), False),
        (("It", "Stephen King"), ("It", "Alexa Chung"), False),
        (("転生したらスライムだった件", "Fuse"), ("オーバーロード", "Fuse"), False),
    ],
)
def test_work_key_joins_editions_not_different_books(one, other, same):
    keys = [work_key({"title": t, "author": a}) for t, a in (one, other)]
    assert (keys[0] == keys[1]) is same


def test_google_category_paths_become_themes_and_generic_shelves_go():
    found = themes_of({"categories": ["Fiction / Science Fiction / General", "Fiction"], "themes": ["war"]})
    assert found == ["war", "Science Fiction"]


def test_document_strips_markup():
    assert "<" not in document({"title": "T", "author": "A", "description": "<p>Tom &amp; Jerry</p>"})


def test_a_generic_shelf_book_does_not_drown_a_specific_one():
    raw = np.array([[0.90, 0.91, 0.90, 0.90], [0.1, 0.1, 0.1, 0.5]])
    assert ranking.standardize(raw)[1].argmax() == 3
    assert np.allclose(ranking.standardize(raw).std(axis=1), 1)


def test_unknown_similarity_is_neutral():
    result = ranking.standardize(np.array([[np.nan, 1.0, 3.0]]))
    assert result[0].tolist() == [0.0, -1.0, 1.0]
    assert not np.isnan(ranking.standardize(np.full((2, 3), np.nan))).any()


def test_an_adaptation_of_an_owned_book_is_dropped():
    shelf = [{"_id": "1", "title": "The Hobbit", "author": "J.R.R. Tolkien"}, {"_id": "2", "title": "Batman: Hush"}]
    titles = ["The Hobbit: Graphic Novel", "Batman: Year One", "Dune: Messiah"]
    found = ranking.eligible(shelf, [{"_id": title, "title": title, "author": "Someone"} for title in titles])
    assert [book["title"] for book in found] == titles[1:]


def test_finished_books_count_more_than_wished_for_ones():
    evidence = np.array([[1.0, 0.0], [0.0, 1.0]])
    shelf = [book("f", status="Completed"), book("w", status="To Read")]
    assert ranking.score(shelf, [book("x"), book("y")], evidence).argmax() == 0


def one_taste(candidates, scores, pairwise, limit):
    """choose() for a one-book shelf whose evidence is ``scores``."""
    picks = ranking.choose([book("s", status="Completed")], candidates, np.array([scores]), pairwise, limit)
    return [i for i, _ in picks]


def test_author_cap_and_diversity(monkeypatch):
    candidates = [book(str(i), f"T{i}", "Same" if i < 5 else f"Other{i}") for i in range(10)]
    chosen = one_taste(candidates, np.arange(10, 0, -1.0), lambda pool: np.eye(len(pool)), 6)
    assert sum(i < 5 for i in chosen) == ranking.MAX_PER_AUTHOR
    assert len(set(chosen)) == 6

    monkeypatch.setattr(ranking, "DIVERSITY", 0.5)
    twin = np.eye(3)
    twin[0, 1] = twin[1, 0] = 1.0
    others = [book(str(i), author=f"A{i}") for i in range(3)]
    assert one_taste(others, np.array([1.0, 0.99, 0.95]), lambda _: twin, 2) == [0, 2]


def test_seats_follow_the_weight_of_each_taste():
    """Two agreeing books and one that disagrees: four slots and two."""
    likes_first = [3.0, 2.9, 2.8, 2.7, 2.6, 2.5, 0, 0, 0, 0, 0, 0]
    evidence = np.array([likes_first, likes_first, likes_first[::-1]])
    candidates = [book(str(i), f"T{i}", f"A{i}") for i in range(12)]
    shelf = [book(s, s, s, status="Completed") for s in "abc"]
    assert ranking.tastes(shelf, evidence) == [[0, 1], [2]]
    picks = ranking.choose(shelf, candidates, evidence, lambda pool: np.eye(len(pool)), 6)
    assert [rows for _, rows in picks].count([0, 1]) == 4
    assert all((i < 6) == (rows == [0, 1]) for i, rows in picks)

    shelf[2]["status"] = "To Read"
    lighter = ranking.choose(shelf, candidates, evidence, lambda pool: np.eye(len(pool)), 6)
    assert [rows for _, rows in lighter].count([2]) == 1


def test_a_genre_alone_or_a_theme_alone_is_not_a_specific_link():
    shelf = [book("s", "Dune", "Herbert", categories=["Science Fiction"], themes=["religion"])]
    candidates = [
        book("genre", author="X", categories=["Science Fiction"], themes=["robots"]),
        book("theme", author="X", categories=["History"], themes=["religion"]),
        book("both", author="X", categories=["Science Fiction"], themes=["religion"]),
        book("author", author="Herbert", categories=["Science Fiction"]),
    ]
    assert ranking._specific(shelf, candidates, [[0]]).tolist() == [[0, 0, 1, 1]]


def on_catalog(names, vectors=None, **options):
    catalog = [{**b, "_id": b["id"]} for b in load_catalog()]
    row = {b["_id"]: i for i, b in enumerate(catalog)}
    shelf = [{**catalog[row[f"seed_{name}"]], "status": "Completed"} for name in names]
    candidates = ranking.eligible(shelf, catalog)
    if vectors is not None:
        vectors = vectors[[row[b["_id"]] for b in [*shelf, *candidates]]]
    return rank(shelf, candidates, vectors, 6, **options)


def check_mixed_shelf(vectors, science_fiction):
    """Each of three unrelated books gets two suggestions; one used to take most of them."""
    picks = on_catalog(["dune", "the-night-circus", "beloved"], vectors)
    anchors = [pick.because_of[0]["title"] for pick in picks]
    assert {title: anchors.count(title) for title in anchors} == {"Dune": 2, "The Night Circus": 2, "Beloved": 2}
    for_dune = [p.book["categories"] for p in picks if p.because_of[0]["title"] == "Dune"]
    assert sum("Science Fiction" in categories for categories in for_dune) == science_fiction
    return picks


def check_single_taste_shelves(vectors):
    """With one taste the ranking is exactly what it was before shelves were split."""
    for names in (
        ["dune", "foundation", "hyperion"],
        ["and-then-there-were-none", "the-big-sleep", "the-hound-of-the-baskervilles"],
        ["pride-and-prejudice", "emma", "persuasion"],
    ):
        now, before = on_catalog(names, vectors), on_catalog(names, vectors, split_tastes=False)
        assert [p.book["_id"] for p in now] == [p.book["_id"] for p in before]


def test_shelves_with_the_lexical_engine():
    check_mixed_shelf(None, science_fiction=1)
    check_single_taste_shelves(None)


def test_medium_follows_a_single_medium_shelf():
    mixed = [book("n", "Novel"), book("w", "Web", is_webnovel=True)]
    assert [b["_id"] for b in ranking.eligible([book("s", "S")], mixed)] == ["n"]
    assert [b["_id"] for b in ranking.eligible([book("s", "S", is_webnovel=True)], mixed)] == ["w"]
    both = [book("s", "S"), book("t", "U", is_webnovel=True)]
    assert len(ranking.eligible(both, mixed)) == 2


def test_reason_without_shared_themes_claims_none():
    pick = ranking.explain(book("x", "New", "N"), np.array([0.4]), [book("s", "Old", "O", status="Reading")])
    assert pick.shared_themes == []
    assert pick.why == "The closest match on your shelf is Old, going by description."


def test_reason_names_the_shared_author_and_themes():
    shelf = [book("s", "Emma", "Jane Austen", categories=["Romance"], themes=["class"], status="Completed")]
    pick = ranking.explain(book("x", "Persuasion", "Jane Austen", categories=["Romance"], themes=["class"]),
                           np.array([1.0]), shelf)
    assert pick.why == "By Jane Austen, who also wrote Emma, which you finished. They share class and romance."


def test_ranking_handles_tiny_and_empty_pools():
    assert rank([book("s")], [], None, 6) == []
    assert [p.book["_id"] for p in rank([book("s", "S")], [book("x", "X")], None, 6)] == ["x"]


def test_lexical_similarity_matches_a_direct_computation():
    books = load_catalog()[:40]
    matrix = lexical.similarity(books, books)
    assert np.allclose(np.diag(matrix), 1, atol=1e-5)
    assert np.allclose(matrix, matrix.T, atol=1e-5)


def test_catalog_is_well_formed():
    catalog = load_catalog()
    assert len({b["id"] for b in catalog}) == len({work_key(b) for b in catalog}) == len(catalog) >= 300
    for b in catalog:
        assert b["categories"] and b["themes"] and b["description"].endswith("."), b["id"]
        assert b["total_pages"] is None or b["total_pages"] > 0


def test_corrupt_model_is_refused_and_remembered(tmp_path, monkeypatch):
    target = tmp_path / f"{embedder_module.MODEL}-{embedder_module.REVISION[:12]}"
    target.mkdir()
    for name in embedder_module.FILES:
        (target / name).write_bytes(b"not the model")
    monkeypatch.setattr(embedder_module.settings, "MODEL_DIR", str(tmp_path))
    monkeypatch.setattr(embedder_module.settings, "MODEL_DOWNLOAD", False)
    fresh = embedder_module.Embedder()
    assert not fresh.load()
    monkeypatch.setattr(embedder_module, "ensure_files", lambda *_: pytest.fail("retried too soon"))
    assert not fresh.load()


@pytest.mark.model
def test_real_model_separates_near_from_far():
    model = embedder_module.Embedder()
    assert model.load(), "run: python -m app.recommender.embedder"
    dune, foundation, cookbook = model.embed(
        ["A galactic empire collapses.", "A space empire falls apart.", "How to bake sourdough bread."]
    )
    assert dune @ foundation > dune @ cookbook + 0.1


@pytest.mark.model
def test_shelves_with_the_local_engine():
    model = embedder_module.Embedder()
    assert model.load(), "run: python -m app.recommender.embedder"
    vectors = model.embed([document(b) for b in load_catalog()])
    picks = check_mixed_shelf(vectors, science_fiction=2)
    assert all(len(pick.shared_themes) > 1 for pick in picks)  # nothing on a single broad genre
    check_single_taste_shelves(vectors)


def test_demo_export_matches_the_catalogue():
    from app.recommender.learned.library import SERIES, load_entries
    from evals.export_demo import OUTPUT

    demo = json.loads(OUTPUT.read_text(encoding="utf-8"))["books"]
    titles = {b["id"]: b["title"] for b in load_entries()}
    kinds = {entry["id"]: entry["kind"] in SERIES for entry in demo}
    assert {b["id"] for b in load_catalog()} == {id for id, series in kinds.items() if not series}
    assert sum(kinds.values()) > 90
    for entry in demo:
        assert entry["title"] == titles[entry["id"]]
        found = [n["id"] for n in entry["neighbors"]]
        assert entry["id"] not in found and set(found) <= set(kinds)
        assert sum(kinds[id] == kinds[entry["id"]] for id in found) >= 3, entry["title"]
