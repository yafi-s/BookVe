import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.endpoints import books, dashboard, recommendations, session
from app.config import settings
from app.core.http import close_client
from app.core.limits import rate_limit
from app.core.startup import require_start, startup
from app.db.mongodb import close_mongo_connection, connect_to_mongo, get_database
from app.recommender.embedder import embedder
from app.recommender.learned.engine import engine
from app.recommender.service import engine_name
from app.recommender.vectors import vectors_for
from app.seed import seed_database, seed_library

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(name)s - %(levelname)s - %(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)  # it logs every URL, which here means what people search for
logger = logging.getLogger(__name__)


async def warm_up(db) -> None:
    """Load the models. Until each is ready, recommendations come from the next simpler ranker."""
    try:
        await seed_library(db)  # first: the learned models suggest titles from it
        if await asyncio.to_thread(engine.load):
            logger.info("Learned recommender ready")
    except Exception:
        logger.exception("Loading the learned recommender failed")
    try:
        if await asyncio.to_thread(embedder.load):
            books = await db.global_book_metadata.find({"source": "seed"}).to_list(length=None)
            await vectors_for(db, books, len(books))
            logger.info("Embedding model ready, %d seed books embedded", len(books))
    except Exception:
        logger.exception("Warm-up failed")


async def connect() -> None:
    await connect_to_mongo(settings.MONGODB_URL, settings.DATABASE_NAME)
    added = await seed_database(get_database())
    if added:
        logger.info("Loaded %d books into the starter catalogue", added)


async def connect_and_warm_up() -> None:
    await connect()
    await warm_up(get_database())  # `python -m app.seed` has done the slow part


@asynccontextmanager
async def lifespan(app: FastAPI):
    if settings.SERVERLESS:
        # Everything before the first request: an instance is paused in between and would not get on with it.
        await startup.run(connect_and_warm_up)
        yield
    else:
        await connect()
        warming = asyncio.create_task(warm_up(get_database()))
        yield
        warming.cancel()
        await asyncio.gather(warming, return_exceptions=True)
    await close_client()
    await close_mongo_connection()


app = FastAPI(title=settings.APP_NAME, version=settings.APP_VERSION, lifespan=lifespan)

app.middleware("http")(require_start)
app.middleware("http")(rate_limit)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.BACKEND_CORS_ORIGINS.split(","),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

for name, module in {
    "session": session,
    "books": books,
    "dashboard": dashboard,
    "recommendations": recommendations,
}.items():
    app.include_router(module.router, prefix=f"{settings.API_V1_STR}/{name}", tags=[name])


@app.get("/")
async def root():
    return {"message": "Welcome to BookVe API", "version": settings.APP_VERSION, "docs": "/docs"}


@app.get("/health")
async def health_check():
    if problem := await startup.retry():
        return JSONResponse({"status": "no database", "problem": problem}, 503)
    return {"status": "healthy", "engine": engine_name()}
