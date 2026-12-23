# Offline recommendation quality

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
