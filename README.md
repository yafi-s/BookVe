BookVe is a full-stack web app for logging and tracking reading progress without user accounts. It uses session-based IDs to persist a reader’s bookshelf, progress, and notes.

### What It Does
- Session-based reading tracker (no sign-ups)
- Book search and import via Google Books, Anilist, custom NovelGo Scraper
- Progress tracking with visual indicators
- Per-book notes
- AI-driven recommendations

### How It’s Built
- Backend: Python 3.11, FastAPI, Motor (MongoDB async)
- Frontend: React 18, React Spring, Framer Motion d
- Database: MongoDB Atlas
- Integrations: Google Books API, WebNovel scraping/integration
- Ops (project setup): Docker, Nginx, optional AWS EC2 deployment

### Project Structure 
```
bookve/
├── backend/      # FastAPI application (APIs, models, schemas)
├── frontend/     # React application (components, pages, services)
├── nginx/        # Reverse proxy configuration
├── scripts/      # Utility scripts (optional)
└── docker-compose*  # Local/prod composition files
```

### License
MIT — see LICENSE.