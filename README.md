# BookVe

BookVe is a full-stack web app for tracking reading progress without user accounts, with recommendations driven by the reader's own shelf. It uses a session ID to persist a bookshelf, progress, and notes.

**It needs no API key.** Recommendations come from a small embedding model running on the CPU, a TF-IDF ranker, and a starter catalogue of 323 books, so it works with every outside service down. Google Books and AniList add more books when reachable. An LLM is optional and can only reorder the result.

```
docker compose up --build      # then open http://localhost:3000
```

## Does it recommend well?

Scored on finding books that 500 public Goodreads readers liked and the ranker had not seen (six shown per reader, held-out split, 95% intervals):

| ranker | hit rate@6 | nDCG@6 | share of catalogue shown |
|---|---|---|---|
| random | 0.330 (0.290 to 0.372) | 0.067 (0.057 to 0.077) | 100% |
| BookVe v1 heuristic | 0.654 (0.612 to 0.694) | 0.216 (0.199 to 0.236) | 62% |
| most popular | 0.770 (0.732 to 0.808) | 0.302 (0.281 to 0.325) | 3% |
| lexical engine (no model file) | 0.790 (0.756 to 0.824) | 0.292 (0.272 to 0.314) | 88% |
| **local engine (default)** | **0.808 (0.774 to 0.844)** | **0.309 (0.289 to 0.330)** | **72%** |

- The local engine clearly beats the v1 heuristic (nDCG +0.093, 95% interval +0.074 to +0.111).
- It does **not** clearly beat "show everyone the most popular books" (+0.007, -0.017 to +0.030). It matches that while drawing on 72% of the catalogue instead of 3%.
- Embeddings alone did worse than v1 (0.180). They help only when combined with the lexical score.

These are not BookVe users, and the catalogue is small and full of famous books. [backend/evals](backend/evals/README.md) has the method, the full table and the limits. To reproduce, from `backend/`:

```
pip install -r requirements-dev.txt
python -m app.recommender.embedder          # downloads the model once (34 MB, pinned and checksummed)
python -m evals.run --split test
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
  |-- Local recommender (onnxruntime, TF-IDF, starter catalogue)
  `-- Optional: Google Books, AniList, one LLM provider
```

## Backend (FastAPI)
- Entry point: `backend/app/main.py` wires up lifespan hooks, CORS, and API routers.
- Routers: `session`, `books`, `dashboard`, and `recommendations` under `/api/v1`.
- Session model: `POST /api/v1/session` issues a random UUID; the client sends it on every request via `X-Session-ID`. It is the only credential: anyone who has it can read and edit that shelf, and there is no recovery if it is lost. Anything that is not a UUID4 is refused, and IDs are never logged.
- Storage: `backend/app/db/mongodb.py` manages the Motor client and creates indexes at startup. `backend/app/seed` loads the starter catalogue once.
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
- `GET /api/v1/books/search` queries the local catalogue, Google Books and AniList at the same time and merges them. If a source fails, the rest still answer.
- `GET /api/v1/books/search/predictive` does the same and ranks the result for a search box.
- Results are normalized and cached into `global_book_metadata` with a TTL. The cache is a fallback and a source of candidates; it does not skip the live search.
- Adding a book (`POST /api/v1/books`) reuses cached metadata when fresh, otherwise it refreshes from the source. If the source is down, the old copy is kept.

## Recommendations Pipeline
The code is in `backend/app/recommender`; `ranking.py` and `lexical.py` are pure functions.
- **Load** the shelf and up to 1,200 candidates, preferring the reader's authors and genres. Owned works are dropped in any edition.
- **Compare** every shelf book with every candidate, by embedding (`bge-small-en-v1.5`) and by TF-IDF over author, genre, theme and description. Each shelf book's scores are standardized, so one with a generic description does not dominate.
- **Score** by the shelf average, weighted by status (Completed, Reading, To Read), plus a small prior for how widely liked a book is.
- **Diversify** with maximal marginal relevance and at most two books per author.
- **Explain** from the evidence: the closest shelf book and the themes or author the two share. No text is generated.
- **Rerank** (optional) with Gemini, OpenAI, Anthropic or Ollama. The model sees the top 12 and returns IDs, which are checked against that list. It gets 4 seconds; on any failure the local order stands and the provider is left alone for five minutes.

`engine` in the response says what ran: `local`, `lexical` (no model file, or still loading) or `llm`. After the response is sent, a background task looks up more books by the reader's top authors and genres, and missing covers, for next time.

### What it costs per request
Median of three runs of 50 requests, one at a time, in process against a local MongoDB with 1,200 cached books, no LLM key, and Google Books and AniList faked with a 100 ms delay. This is not a deployment.

| endpoint | books on shelf | Mongo reads, v1 → now | p50 ms, v1 → now | p95 ms, v1 → now |
|---|---|---|---|---|
| dashboard | 10 | 11 → 2 | 10 → 3 | 14 → 4 |
| dashboard | 50 | 51 → 2 | 52 → 4 | 58 → 5 |
| dashboard | 200 | 202 → 4 | 198 → 9 | 217 → 12 |
| recommendations | 10 | 23 → 6 | 59 → 47 | 146 → 70 |
| recommendations | 50 | 103 → 7 | 135 → 53 | 220 → 78 |
| recommendations | 200 | 404 → 9 | 406 → 60 | 492 → 90 |
| search | any | 2 → 1 | 247 → 106 | 253 → 107 |

v1 is commit `caf3b48` with its own pinned dependencies and no key, so its times leave out any LLM call. Search is faster because its two sources are now queried together. With a small shelf, recommendations cost about the same as v1; they no longer slow down as the shelf grows.

Reproduce from `backend/` with `python benchmarks/api_latency.py`; raw output is in `backend/benchmarks/results`.

## Frontend (React)
- `frontend/src/App.js` defines routes for Home, Search, and Recommendations.
- `frontend/src/services/sessionService.js` creates or reuses the session ID and injects `X-Session-ID` into Axios.
- `frontend/src/services/apiService.js` provides request helpers to keep components focused on UI logic.
- Components and pages are organized under `frontend/src/components` and `frontend/src/pages`.

## Request Flows
- Session bootstrap
  - App loads -> `sessionService.getOrCreateSession()` -> server returns `session_id`.
  - Session ID is stored in `localStorage` and sent on all subsequent API calls.
- Search to library
  - User searches -> `/api/v1/books/search` -> results shown -> `POST /api/v1/books` adds a title.
  - Backend writes `user_books` and caches metadata into `global_book_metadata`.
- Recommendations
  - User opens recommendations -> `/api/v1/recommendations` -> backend builds a profile and returns cards.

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
- `GET /api/v1/recommendations?limit=6` Get personalized recommendations (up to 12) with reasons.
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
|-- backend/   # FastAPI app, recommender, seed catalogue, tests, evals, benchmarks
|-- docker/    # Images used by docker-compose.yml
`-- frontend/  # React app (components, pages, services, styles)
```

## Scope
This repository covers the application and a local Docker setup. Production deployment assets are intentionally excluded. There is no rate limiting.

## License
MIT - see LICENSE. The reader counts in the starter catalogue and the evaluation fixture derive from goodbooks-10k and are CC BY-SA 4.0 (see `backend/evals/README.md`).
