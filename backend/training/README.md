# How the recommender is trained

```
pip install -r training/requirements.txt          # from backend/; torch and xgboost are not needed to run the app
python -m training.books_data                     # download goodbooks-10k, split its readers
python -m training.books_transformer              # about 25 minutes on 4 CPU cores
python -m training.books_ranker                   # neighbours, EASE, boosted trees -> books.npz
python -m training.series_data                    # download the series sets, embed the synopses
python -m training.series_model evaluate          # held-out series
python -m training.series_model final             # link all titles
python -m training.bridge                         # books <-> series -> series.npz
python -m training.library                        # titles and checksums -> library.json.gz
```

The results are three files in `app/recommender/learned/trained`. The app runs them with numpy alone.

## Books

Three models look at the shelf and each proposes 120 works. Boosted trees order what they propose.

| model | what it knows |
|---|---|
| neighbours | for each book on the shelf, what readers who loved it also loved |
| [EASE](https://arxiv.org/abs/1905.03375) | the same, but two books that say the same thing about a reader are not counted twice |
| shelf transformer | reads up to 20 books as a set; a book enters with its author and how readers shelve it, so rare books still land near their kind |
| boosted trees (LambdaMART) | 25 facts about the shelf and the candidate: the three scores and ranks, how many shelf books back it, author, year, rating, popularity |

**Data.** 6 million ratings of 10,000 books by 53,424 public Goodreads readers
([goodbooks-10k](https://github.com/zygmuntz/goodbooks-10k)). Four or five stars counts as loved. Readers are split, not ratings:

| readers | used for |
|---|---|
| 38,424 | the three models |
| 8,000 | the trees |
| 2,000 | every choice |
| 4,000 | the result below, scored once |

**The task.** 3 to 20 random loved books are the shelf; the other loved books are the answers. A whole series counts as
one work, shown as its first volume, and a series already on the shelf is out: being told about book five of a series
you are reading is no discovery. With sequels left in, every system scores about 0.1 higher and looks better than it is.

**Result**, 4,000 readers no model had seen, six works each:

| system | readers with a hit | nDCG@6 | nDCG@6, lesser-known works only | different works shown |
|---|---|---|---|---|
| most popular | 73.4% | 0.282 | 0.031 | 12 |
| same topics as the shelf | 69.1% | 0.247 | 0.176 | 3,537 |
| neighbours | 89.5% | 0.467 | 0.305 | 1,331 |
| EASE | 91.8% | 0.457 | 0.326 | 2,176 |
| transformer | 93.0% | 0.503 | 0.343 | 2,804 |
| **boosted trees** | **94.3%** | **0.537** | **0.376** | 1,985 |
| what the app shows | 93.0% | 0.472 | | 3,187 |

"Lesser-known" leaves out the 300 most loved works, from the lists and the answers.

**Why the app does not show the top of that table.** The score rewards a safe guess: *Harry Potter* is a hit for half of
all readers and news to none. So two rules follow the trees, both chosen on the validation readers:

- *Fame counts against a work* (`FAME`). Without it, 74% of the works shown were among the 300 best known; now about half are.
- *Every taste on the shelf gets its share.* Books are grouped by their vectors in the transformer, and each place goes to
  the group furthest below its share. Without this, *Dune*, *The Night Circus* and *Beloved* together led to *Harry
  Potter*, *The Hunger Games* and *To Kill a Mockingbird*; with it, to *Ender's Game*, *The Bluest Eye* and *The Color Purple*.

They cost 0.065 nDCG (95% interval 0.059 to 0.070) and 1.3 points of hit rate. In nDCG that puts the app level with plain
neighbours (+0.005, -0.003 to +0.012), with more readers served and more than twice as many different works. Whether readers
prefer it is a question for readers, not for this data.

## Manga, manhwa, manhua and light novels

No open data set says what readers of manhwa like. What exists is what people recommend to each other on
MyAnimeList for *anime*, and most anime adapt a manga or novel. So:

1. Votes between two shows are moved to the works they come from, matched by title: 18,138 pairs between 1,603 titles.
2. A two-tower network learns from them where a title belongs, looking only at labels, authors, an embedding of the
   synopsis, and numbers such as year and length. It can place a title nobody has voted on.
3. Boosted trees turn that and 20 other facts about a pair into the expected strength of a recommendation.
4. The strongest 50 links of all 11,254 titles are stored.

**The test** hides every vote of a fifth of the titles, so they are as unknown as a new manhwa, and asks for the
titles people really recommend with them.

**Result**, 320 titles, choosing among 1,603:

| system | titles with a hit in six | nDCG@10 |
|---|---|---|
| most read | 18.8% | 0.022 |
| synopsis alone | 48.4% | 0.106 |
| shared genres and themes | 50.6% | 0.132 |
| two-tower network | 67.2% | 0.232 |
| **boosted trees** | **75.9%** | **0.288** |

This set was scored twice: once before these scripts were tidied up and once after, with the same design.

**What this does not show.** Only a handful of manhwa have votes, so the quality for manhwa is inferred from manga, not
measured. Links between two manhwa are raised by 40%, by hand, because people who read them mostly want more of them.

## From one to the other

Goodreads readers also rated about a hundred manga volumes. Those who loved both sides are the bridge.

Checked on 399 readers of both who had taught it nothing: one side of their shelf has to find the other.

| direction | most read | bridge |
|---|---|---|
| books to series (65 rated ones) | 68.4% | **74.9%** |
| series to books | **87.2%** | 76.9% |

From manga to books, recommending the best sellers finds more: nearly everyone has read them. The bridge is kept
because its picks have something to do with the shelf, and `TOPIC_WEIGHT` was set by hand towards that, at a cost in this score.

## Sources and licences

| what | from | licence |
|---|---|---|
| ratings, reader shelves, titles | [goodbooks-10k](https://github.com/zygmuntz/goodbooks-10k) | CC BY-SA 4.0 |
| page counts | [goodbooks-10k-extended](https://github.com/malcolmosh/goodbooks-10k-extended) | facts only; none of its text |
| series titles, labels, numbers | [LeData/media-metadata-jikan-manga](https://huggingface.co/datasets/LeData/media-metadata-jikan-manga) | CC0 |
| votes | [ayan4m1/myanimelist-recommendations](https://huggingface.co/datasets/ayan4m1/myanimelist-recommendations) | MIT |
| cover numbers | [Open Library](https://openlibrary.org/developers/licensing) | open data; images load from their server |

`books.npz`, `series.npz` and `library.json.gz` are derived from goodbooks-10k and are therefore CC BY-SA 4.0, not MIT.

AniList's API would have been the obvious source for manga. Its terms forbid collecting its data in bulk and using it in
list or tracker services, so nothing here comes from it, and the app does not search it.

Titles with sexually explicit labels, shelves or synopses are left out of the library.
