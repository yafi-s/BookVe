# BookVe

BookVe is a full-stack web app for tracking reading progress without user accounts. It uses a client-generated session ID to persist a reader's bookshelf, progress, and notes.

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
  |-- MongoDB (user_books, global_book_metadata)
  `-- External APIs (Google Books, AniList, Novgo) + LLM provider
```

## Backend (FastAPI)
- Entry point: `backend/app/main.py` wires up lifespan hooks, CORS, and API routers.
- Routers: `session`, `books`, `dashboard`, and `recommendations` under `/api/v1`.
- Session model: `POST /api/v1/session` issues a UUID; the client sends it on every request via `X-Session-ID`.
- Storage: `backend/app/db/mongodb.py` manages the Motor client and creates indexes at startup.
- Configuration: `backend/app/config.py` loads environment settings for MongoDB, external APIs, and LLM providers.

## Data Model
- `user_books` collection
  - `user_id` is the session ID from `X-Session-ID`.
  - `book_ref_id` points to `global_book_metadata._id`.
  - Tracks `pages_read`, `status`, timestamps, and embedded notes.
- `global_book_metadata` collection
  - Stores normalized book metadata keyed by ISBN or a source-specific ID.
  - Includes cache fields like `last_api_update` and `ttl_days` to control freshness.

## Search and Metadata Caching
- `GET /api/v1/books/search` combines cached metadata with live calls to Google Books and AniList.
- `GET /api/v1/books/search/predictive` focuses on fast suggestions using cached data plus light external queries.
- Results are normalized and cached into `global_book_metadata` with a TTL so repeated searches are fast.
- Adding a book (`POST /api/v1/books`) reuses cached metadata when fresh, otherwise it refreshes via the source API.

## Recommendations Pipeline
The recommendation service lives in `backend/app/core/llm_service.py` and returns concise book cards.
- Build a taste profile from the reader's library (authors, categories, status weights).
- Expand candidates using external tools (Google Books, AniList, Novgo scraping).
- Rank candidates using embeddings when available, with a heuristic fallback if retrieval fails.
- Select and summarize a small set of recommendations, then ensure cover metadata is present.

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
- `POST /api/v1/books` Add a book to the user's library.
- `PUT /api/v1/books/{book_id}` Update pages read and status.
- `DELETE /api/v1/books/{book_id}` Remove a book.
- `POST /api/v1/books/{book_id}/notes` Add a note to a book.
- `GET /api/v1/books/{book_id}/notes` List notes for a book.
- `DELETE /api/v1/books/{book_id}/notes/{note_id}` Delete a note.
- `GET /api/v1/dashboard` Fetch library and summary stats.
- `GET /api/v1/recommendations` Get personalized recommendations.
- `GET /health` Basic service health check.

## Configuration
Core environment variables (see `backend/app/config.py` for defaults):
- `MONGODB_URL`
- `DATABASE_NAME`
- `GOOGLE_BOOKS_API_KEY`
- `LLM_PROVIDER` (`gemini`, `openai`, or `ollama`)
- `OPENAI_API_KEY`
- `GEMINI_API_KEY`
- `OLLAMA_BASE_URL`
- `BACKEND_CORS_ORIGINS`

## Project Structure
```
bookve/
|-- backend/   # FastAPI app (API, models, schemas, core services)
`-- frontend/  # React app (components, pages, services, styles)
```

## Scope
This repository focuses on application code and architecture. Deployment and ops assets are intentionally excluded.

## License
MIT - see LICENSE.
