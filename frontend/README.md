# BookVe frontend

Book covers are the only decoration. The book being read stands large in front of its own blurred cover, suggestions follow with the shelf book that led to each, and the library sits below. Manga and manhwa count in chapters. Everything else is black, white and two typefaces.

![Home](docs/home-light.png)

![A book's page in the dark theme](docs/home-dark.png)

React, TypeScript and Vite. The only runtime dependencies are React, [wouter](https://github.com/molefrog/wouter) for routing, and two self-hosted fonts (Newsreader and Instrument Sans, SIL OFL, licences in `static/licenses`).

Covers for the starter catalogue load from [Open Library](https://openlibrary.org/dev/docs/api/covers) in the reader's browser; none are stored here. A book without one, or a failed load, gets a plain typeset cover. The screenshots show other editions of some books.

```sh
npm ci
npm run dev:demo     # no backend: catalog file + localStorage
npm run dev          # uses VITE_API_URL, default http://localhost:8000
npm run build        # dist/
npm run build:demo -- --outDir dist-demo   # static files for any host; CI publishes them to yafi-s.github.io/BookVe
npm run typecheck && npm run lint && npm test
npm run test:e2e     # Playwright + axe, both themes, 360/820/1440 px
```

Where things are, under `src/app`:

- `client/types.ts`: the `BookveClient` interface. `apiClient.ts` and `demoClient.ts` implement it, and nothing else knows which one is running.
- `client/library.tsx`: shelf state, undo, and the saved copy shown when the server can't be reached. A removed book is deleted on the server only once the undo time is over.
- `ui/Cover.tsx`: covers at their true proportions, the plain fallback, and the blurred backdrop.
- `lib/recommend.ts`: the demo's recommender, a small stand-in for the backend's that works from the learned links between 500 well-known titles in `src/demo/catalog.json` (derived from goodbooks-10k, CC BY-SA 4.0).
