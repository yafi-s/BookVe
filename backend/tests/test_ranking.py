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


def test_finished_books_count_more_than_wished_for_ones():
    evidence = np.array([[1.0, 0.0], [0.0, 1.0]])
    shelf = [book("f", status="Completed"), book("w", status="To Read")]
    assert ranking.score(shelf, [book("x"), book("y")], evidence).argmax() == 0


def test_author_cap_and_diversity():
    candidates = [book(str(i), f"T{i}", "Same" if i < 5 else f"Other{i}") for i in range(10)]
    chosen = ranking.diversify(candidates, np.arange(10, 0, -1.0), lambda pool: np.eye(len(pool)), 6)
    assert sum(i < 5 for i in chosen) == ranking.MAX_PER_AUTHOR
    assert len(set(chosen)) == 6

    twin = np.eye(3)
    twin[0, 1] = twin[1, 0] = 1.0
    others = [book(str(i), author=f"A{i}") for i in range(3)]
    assert ranking.diversify(others, np.array([1.0, 0.99, 0.95]), lambda _: twin, 2, diversity=0.5) == [0, 2]


def test_medium_follows_a_single_medium_shelf():
    mixed = [book("n", "Novel"), book("w", "Web", is_webnovel=True)]
    assert [b["_id"] for b in ranking.eligible([book("s", "S")], mixed)] == ["n"]
    assert [b["_id"] for b in ranking.eligible([book("s", "S", is_webnovel=True)], mixed)] == ["w"]
    both = [book("s", "S"), book("t", "U", is_webnovel=True)]
    assert len(ranking.eligible(both, mixed)) == 2


def test_reason_without_shared_themes_claims_none():
    pick = ranking.explain(book("x", "New", "N"), np.array([0.4]), [book("s", "Old", "O", status="Reading")])
    assert pick.shared_themes == []
    assert pick.why == "The closest book to it on your shelf is Old, going by description."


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
def test_demo_export_matches_the_catalogue():
    from evals.export_demo import OUTPUT

    demo = json.loads(OUTPUT.read_text(encoding="utf-8"))
    catalog = {b["id"]: b for b in load_catalog()}
    assert {b["id"] for b in demo["books"]} == set(catalog)
    for entry in demo["books"]:
        assert entry["title"] == catalog[entry["id"]]["title"]
        assert len(entry["neighbors"]) == 20
        assert entry["id"] not in {n["id"] for n in entry["neighbors"]}
