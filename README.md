# BookVe

BookVe is a full-stack web app for tracking what you read, books and manga alike, without an account. It learns from your shelf and suggests what to read next, always with a reason: *"45% of readers who loved Dune loved this too."*

**It needs no API key.** The recommender was trained on the ratings of 46,000 public Goodreads readers and runs inside the app: 9,200 books and 11,300 manga, manhwa, manhua and light novels, about 60 ms per request on a CPU, with every outside service down. Google Books adds more titles to search when reachable. An LLM is optional and can only reorder the result.

**[Try it live](https://bookve-omega.vercel.app)**: the full app, on Vercel and MongoDB Atlas. There is also a [demo without a server](https://yafi-s.github.io/BookVe/), with about 500 titles. To run it yourself:

```
docker compose up --build      # then open http://localhost:3000
```

![Home](frontend/docs/home-light.png)

## Does it recommend well?

Scored on finding books that 500 public Goodreads readers loved and no model had seen (six shown per reader, 323 books to choose from, 95% intervals):

| ranker | readers with a hit | nDCG@6 |
|---|---|---|
| random | 33.0% (29.0 to 37.2) | 0.067 |
| BookVe v1 heuristic | 65.4% (61.2 to 69.4) | 0.216 |
| most popular | 77.0% (73.2 to 80.8) | 0.302 |
| content engine (embeddings and TF-IDF, now the fallback) | 79.6% (76.2 to 83.0) | 0.295 |
| **learned engine** | **90.4% (87.6 to 93.0)** | **0.430** |

And on its real job, with 4,000 other readers and 6,800 works to choose from, where a whole series counts as one work and one already started does not count at all:

| ranker | readers with a hit | nDCG@6 | different works shown |
|---|---|---|---|
| most popular | 73.4% | 0.282 | 12 |
| readers also loved (item neighbours) | 89.5% | 0.467 | 1,331 |
| the trained ranker alone | 94.3% | 0.537 | 1,985 |
| **what the app shows** | **93.0%** | **0.472** | **3,187** |

- The app gives up some of the ranker's score on purpose. The score rewards suggesting what everyone has read, so fame counts against a book and every taste on the shelf gets its share. [training/README.md](backend/training/README.md) has the trade-off in numbers.
- For manga, the model puts a title that fans really recommend among its first six for 75.9% of series it knew nothing about, against 50.6% for matching genres and themes. Hardly any of those votes are about manhwa, so its quality there is inferred, not measured.
- These are not BookVe users. A loved book the reader never rated counts as a miss.

To reproduce, from `backend/`:

```
pip install -r requirements-dev.txt
python -m app.recommender.embedder          # downloads the fallback model once (34 MB, pinned and checksummed)
python -m evals.run --split test            # the first table; training/README.md has the second
```

## Goals
- Lightweight onboarding (no sign-ups)
- Unified search across multiple book sources
- Recommendations driven by the reader's own library

## Architecture Overview
BookVe is a React SPA backed by a FastAPI service and MongoDB.

```
Browser (React)
  |
  | REST + X-Session-ID
  v
FastAPI (Python)
  |-- MongoDB (user_books, global_book_metadata, book_vectors)
  |-- Learned recommender (numpy; trained files in the repo)
  |-- Content recommender for unknown titles (onnxruntime, TF-IDF)
  `-- Optional: Google Books, one LLM provider
```

## Backend (FastAPI)
- Entry point: `backend/app/main.py` wires up lifespan hooks, CORS, and API routers.
- Routers: `session`, `books`, `dashboard`, and `recommendations` under `/api/v1`.
- Session model: `POST /api/v1/session` issues a random UUID; the client sends it on every request via `X-Session-ID`. It is the only credential: anyone who has it can read and edit that shelf, and there is no recovery if it is lost. Anything that is not a UUID4 is refused, and IDs are never logged.
- Storage: `backend/app/db/mongodb.py` manages the Motor client and creates indexes at startup. `backend/app/seed` loads the starter catalogue and the library of 20,000 titles once.
- Configuration: `backend/app/config.py` loads environment settings for MongoDB, external APIs, the model, and LLM providers.

## Data Model
- `user_books` collection
  - `user_id` is the session ID from `X-Session-ID`.
  - `book_ref_id` points to `global_book_metadata._id`.
  - Tracks `pages_read`, `status`, timestamps, and embedded notes.
- `global_book_metadata` collection
  - Stores normalized book metadata keyed by ISBN or a source-specific ID.
  - Includes cache fields like `last_api_update` and `ttl_days` to control freshness.
  - A book typed in by hand is stored under an ID private to its session and never appears in anyone else's search or recommendations.
- `book_vectors` collection
  - One embedding per book, keyed by the model and the book's text, so a text is embedded once.

## Search and Metadata Caching
- `GET /api/v1/books/search` queries the local catalogue and Google Books at the same time and merges them. If Google fails, the catalogue still answers.
- `GET /api/v1/books/search/predictive` does the same and ranks the result for a search box.
- Results are normalized and cached into `global_book_metadata` with a TTL. The cache is a fallback and a source of candidates; it does not skip the live search.
- Adding a book (`POST /api/v1/books`) reuses cached metadata when fresh, otherwise it refreshes from the source. If the source is down, the old copy is kept.

## Recommendations Pipeline
The code is in `backend/app/recommender`.

### Titles the models know: `learned/`
- **Match** each shelf entry to the library, by ID, by title and author, or for a volume of a manga by its series.
- **Propose**: item neighbours, EASE and a small transformer that reads the whole shelf each name 120 works.
- **Decide**: boosted trees (XGBoost, run with numpy) order them from 25 features.
- **Choose**: fame counts against a work, each taste on the shelf gets its share of the places, no author gets more than two, and a series already started is out.
- **Series** come from links learned from fan recommendations, and a bridge of readers who love both leads from books to manga and back: `?kind=comics` or `?kind=books`.
- **Explain** with the share of readers who loved both, and the themes the two share.

A mixed shelf gets books and series in proportion. How it was trained, and on what: [training/README.md](backend/training/README.md).

### Everything else: `ranking.py`, `lexical.py`
A new release or a book typed in by hand has no readers in the data. It is compared by content and gets its share of the places too.
- **Load** the shelf and up to 1,200 candidates, preferring the reader's authors and genres. Owned works are dropped in any edition.
- **Compare** every shelf book with every candidate, by embedding (`bge-small-en-v1.5`) and by TF-IDF over author, genre, theme and description. Each shelf book's scores are standardized, so one with a generic description does not dominate.
- **Score** by the shelf average, weighted by status (Completed, Reading, To Read), plus a small prior for how widely liked a book is.
- **Split** the shelf into tastes: books that rank the candidates alike are grouped, and each suggestion goes to the taste furthest below its share of the shelf. For a taste resting on one book, sharing a genre *and* a theme or author counts for more than either alone.
- **Diversify** within that with maximal marginal relevance and at most two books per author.
- **Explain** from the evidence: the closest shelf book and the themes or author the two share. No text is generated.
- **Rerank** (optional) with Gemini, OpenAI, Anthropic or Ollama. The model sees the top 12 and returns IDs, which are checked against that list. It gets 4 seconds; on any failure the local order stands and the provider is left alone for five minutes.

`engine` in the response says what ran: `learned`, `local` (no shelf title is in the library), `lexical` (no embedding model either) or `llm`. After the response is sent, a background task looks up more books by the reader's top authors and genres, and missing covers, for next time.

### What it costs per request
Median of three runs of 50 requests, one at a time, in process against a local MongoDB with 1,200 cached books, no LLM key, and Google Books (for v1, AniList too) faked with a 100 ms delay. This is not a deployment.

| endpoint | books on shelf | Mongo reads, v1 → now | p50 ms, v1 → now | p95 ms, v1 → now |
|---|---|---|---|---|
| dashboard | 10 | 11 → 2 | 10 → 3 | 14 → 4 |
| dashboard | 50 | 51 → 2 | 52 → 4 | 58 → 5 |
| dashboard | 200 | 202 → 4 | 198 → 9 | 217 → 10 |
| recommendations | 10 | 23 → 6 | 59 → 48 | 146 → 63 |
| recommendations | 50 | 103 → 7 | 135 → 63 | 220 → 95 |
| recommendations | 200 | 404 → 9 | 406 → 91 | 492 → 122 |
| search | any | 2 → 1 | 247 → 105 | 253 → 105 |

Those recommendations are the content engine's. The learned one, with all 20,000 titles loaded and shelves of random well-known titles (the slowest case, up to six tastes each):

| books on shelf | Mongo reads | p50 ms | p95 ms |
|---|---|---|---|
| 10 | 4 | 52 | 67 |
| 50 | 4 | 58 | 76 |
| 200 | 6 | 62 | 97 |

v1 is commit `caf3b48` with its own pinned dependencies and no key, so its times leave out any LLM call. Search is faster because v1 asked Google Books and then AniList, and this version asks Google Books only. With a small shelf, recommendations cost about the same as v1; they now slow down far less as the shelf grows.

Reproduce from `backend/` with `python benchmarks/api_latency.py` (`--learned` for the second table); raw output is in `backend/benchmarks/results`.

## Frontend (React)
Real covers are the only decoration: the book being read is shown large in front of its own blurred cover, then suggestions with their reasons, then the library. Covers for the starter catalogue load from Open Library in the browser.

React, TypeScript and Vite. `frontend/src/app/client` has one typed client interface with two implementations: the API, and a demo mode that runs with no backend from `localStorage` and an exported catalogue (`npm run dev:demo`). See [frontend/README.md](frontend/README.md).

The session ID comes from `POST /session`, is kept in `localStorage`, and is sent as `X-Session-ID` on every call.

## API Surface
- `POST /api/v1/session` Create a session ID.
- `GET /api/v1/books/search` Search books from cache and external APIs.
- `GET /api/v1/books/search/predictive` Quick suggestions for search inputs.
- `POST /api/v1/books` Add a book to the user's library (409 if it is already there).
- `PUT /api/v1/books/{book_id}` Update pages read and status.
- `DELETE /api/v1/books/{book_id}` Remove a book.
- `POST /api/v1/books/{book_id}/notes` Add a note to a book.
- `GET /api/v1/books/{book_id}/notes` List notes for a book.
- `DELETE /api/v1/books/{book_id}/notes/{note_id}` Delete a note.
- `GET /api/v1/dashboard` Fetch library and summary stats.
- `GET /api/v1/recommendations?limit=6&kind=all` Get personalized recommendations (up to 12) with reasons. `kind=books` or `kind=comics` asks for one of them.
- `GET /health` Basic service health check, with the active engine.

## Configuration
Everything has a default; see `backend/app/config.py` and `backend/.env.example`. The ones you may want:
- `MONGODB_URL`, `DATABASE_NAME`
- `GOOGLE_BOOKS_API_KEY` raises Google's anonymous quota
- `LLM_PROVIDER` (`none`, `gemini`, `openai`, `anthropic`, or `ollama`) with `GEMINI_API_KEY`, `OPENAI_API_KEY`, `ANTHROPIC_API_KEY` or `OLLAMA_BASE_URL`
- `MODEL_DIR`, `MODEL_DOWNLOAD`
- `BACKEND_CORS_ORIGINS`

## Development
```
docker run -d -p 27017:27017 mongo:7.0
cd backend && pip install -r requirements-dev.txt && python -m app.recommender.embedder
pytest                             # real MongoDB, everything else faked; no network
uvicorn app.main:app --reload
```
The LLM adapters are tested against faked HTTP responses only, never a live provider.

## Project Structure
```
bookve/
|-- backend/   # FastAPI app, recommender, seed catalogue, training, tests, evals, benchmarks
|-- docker/    # Images used by docker-compose.yml
`-- frontend/  # React app, unit tests, end-to-end and accessibility tests
```

## Deploying to Vercel
The whole app runs as one Vercel project with two [services](https://vercel.com/docs/services), set up in `vercel.json`: `backend` answers `/api/*` and `/health`, and `frontend` serves everything else. Neither calls the other on the server; the browser calls `/api` on the same address. It fits the free plan, with a free MongoDB Atlas cluster.

1. Import the repository at [vercel.com/new](https://vercel.com/new). Leave every setting as it is; `vercel.json` has them. The API has no database yet, so it does not answer until step 3.
2. In the project, open **Storage**, add **MongoDB Atlas** with the free plan, in **N. Virginia (us-east-1)** next to the function, and connect it to the project. That sets `MONGODB_URI`.
3. Redeploy. The build stores the library's 20,000 titles, once.
4. Add a free `GOOGLE_BOOKS_API_KEY` under **Settings, Environment Variables**, and redeploy. Without a key Google counts everyone's anonymous searches together, and that daily quota is usually used up, so search finds only the library's own titles.

`/health` should then say `"engine": "learned"`; if the database is the problem, it says what to do. The text model is left out there to keep the function small, so a title the library does not know is compared by words alone.

## Scope
Each address may make 240 requests a minute, 60 of them searches (`RATE_LIMIT_PER_MINUTE`, `RATE_LIMIT_SEARCH_PER_MINUTE`), counted per running process. A shelf holds up to 2,000 books. There are no accounts: a session ID is all that protects a shelf.

## License
MIT - see LICENSE. The files in `backend/app/recommender/learned/trained`, the demo catalogue in `frontend/src/demo`, the reader counts in the starter catalogue and the evaluation fixture derive from [goodbooks-10k](https://github.com/zygmuntz/goodbooks-10k) and are CC BY-SA 4.0. `backend/training/README.md` lists every source and its licence.
