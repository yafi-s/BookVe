# BookVe frontend

The shelf is the interface: each spine is as thick as the book is long, fills with colour up to the page reached, and takes its colour from the genre. Suggestions stand next to the shelf books that caused them.

![Shelf with suggestions](docs/shelf-light.png)

On a phone: picking liked books on the first visit, a book's page, and the dark theme.

![Three phone screens](docs/phone.png)

React, TypeScript and Vite. The only runtime dependencies are React, [wouter](https://github.com/molefrog/wouter) for routing, and two self-hosted fonts (Besley and Archivo, SIL OFL, licences in `static/licenses`).

```sh
npm ci
npm run dev:demo     # no backend: catalog file + localStorage
npm run dev          # uses VITE_API_URL, default http://localhost:8000
npm run build        # dist/
npm run build:demo -- --outDir dist-demo   # static files for any host
npm run typecheck && npm run lint && npm test
npm run test:e2e     # Playwright + axe, both themes, 360/820/1440 px
```

Where things are, under `src/app`:

- `client/types.ts`: the `BookveClient` interface. `apiClient.ts` and `demoClient.ts` implement it, and nothing else knows which one is running.
- `client/library.tsx`: shelf state, undo, and the saved copy shown when the server can't be reached. A removed book is deleted on the server only once the undo time is over.
- `lib/cloth.ts`: genre colours. A test checks that lettering passes WCAG AA on both halves of a spine in both themes.
- `lib/binding.ts`: spine thickness and title fitting.
- `lib/recommend.ts`: the demo's recommender, a small stand-in for the backend's that works from precomputed neighbours in `src/demo/catalog.json`.

Page counts are drawn to scale between 30 px and 150 px, so very short and very long books are not exact. Differences in height are decoration.
