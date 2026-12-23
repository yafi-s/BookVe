# Offline recommendation quality

This is the small evaluation, on the 323 starter books. It compares every engine BookVe has had on the same readers. The
learned engine's own, larger one (10,000 books, 4,000 readers) is in [training/README.md](../training/README.md).

```
python -m app.recommender.embedder                 # once: fetch and verify the model
python -m evals.run                                # development split
python -m evals.run --split test                   # held-out split
```

**Data.** 1,000 public Goodreads readers from [goodbooks-10k](https://github.com/zygmuntz/goodbooks-10k),
restricted to the 323 books in the starter catalogue. A rating of 4 or 5 counts as liked. Each reader's liked
books are split at random: 3 to 8 go on the shelf, the rest (about 20) are held out, and a ranker is scored on
finding them. 500 readers are for development and 500 for testing. `build_fixture.py` rebuilds the split.

**Method.** The constants in `lexical.py` and `ranking.py` (field weights, blend, popularity prior, diversity) and
the choice of model were made on the development split. The test split was first run after they were
fixed, and rerun only to confirm that a later refactor left the numbers identical.
Intervals are 95% bootstraps over readers.

**Metrics.** Besides hit rate and nDCG:

- *Genre miscalibration* is the divergence, in bits, between the genre mix of the shelf and of the six shown (Steck,
  2018). 0 is a match. It uses catalogue genres only, so it does not depend on how the ranker groups tastes.
- *Shelf coverage* is the share of shelf books that are the closest one to at least one of the six. Random scores
  about 0.76 on it, so it shows domination by one book, not quality.

**Second look at the test split.** On mixed shelves one book could supply most of the suggestions, so the ranker was
changed to split a shelf into tastes and share the slots between them. That is a design change made after the test
split had been seen, so the test numbers are now a second look and slightly less independent than the first. The new
settings (`SAME_TASTE`, `TASTE_FOCUS`, `SPECIFIC_BONUS`) were chosen on the development split and on one reported example
shelf (Dune, The Night Circus, Beloved), and the test split was run once afterwards. Every setting tried
that split tastes lost some nDCG on the development split. The one kept gives up 0.021 there (0.014 on test) for
miscalibration down from 1.37 to 0.99 (1.36 to 0.91 on test) and shelf coverage up from 0.76 to 0.86 (0.77 to 0.87).

Held-out ratings favour widely read books, whichever taste they serve, so they reward spending more slots on the taste
with the more popular neighbours. Whether readers prefer the proportional list can only be settled with real users.
The first run is kept in `results/2026-12-23_test.json`, the second in `results/2026-12-23_test_tastes.json`; the
"before" row reproduces the first exactly.

**The learned engine** was added later. None of these 1,000 readers were used to train it. It was first run on the
development split, then once on the test split, which made that the third time the test split was looked at and the first
for this engine. Here it may only choose among the 323 books, though it was trained to choose among 6,800 works. Its genre
miscalibration (1.70) is worse than the local engine's (0.91): it follows readers across genres, and
six places are few. The result is in `results/2026-12-23_test_learned.json`.

**Limits**

- These are not BookVe users, and there are no web novels in the data.
- The catalogue is small and made of famous books, which makes "liked by many" a strong predictor.
- The titles, genres, themes and descriptions being ranked were written for this catalogue with AI assistance, by
  the same author as the ranker. The labels are independent of both. Books fetched from Google have coarser genres
  and no themes, so expect less from them.
- The popularity counts come from goodbooks readers who are in neither split.
- A held-out book the reader never rated counts as a miss even if they would have liked it.

`fixtures/goodbooks_seed.json`, and the `readers` counts in `app/seed/catalog.json`, are derived from goodbooks-10k
and stay under its licence, CC BY-SA 4.0. Page counts and years in the catalogue were taken from
[goodbooks-10k-extended](https://github.com/malcolmosh/goodbooks-10k-extended) and corrected by hand where they were
wrong or gave the date of a serial; page counts are for one common edition.
