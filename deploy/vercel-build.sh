#!/bin/sh
# What Vercel runs to build the site (see vercel.json). The API is built separately, from api/index.py.
set -eu

# "/" puts the API at the site's own address.
VITE_API_URL=/ npm run build --prefix frontend

# Store the library's 20,000 titles now, so that no visitor waits for it.
cd backend
uv run --no-project --python 3.12 --with-requirements requirements-core.txt python -m app.seed ||
  echo "Could not store the titles now. The app will do it when it first starts."
