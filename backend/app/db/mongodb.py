import asyncio
import logging
from datetime import timedelta
from typing import Optional

from motor.motor_asyncio import AsyncIOMotorClient, AsyncIOMotorDatabase

logger = logging.getLogger(__name__)

ENRICHMENT_TTL = timedelta(days=7)


class MongoDB:
    client: Optional[AsyncIOMotorClient] = None
    database: Optional[AsyncIOMotorDatabase] = None


mongodb = MongoDB()


async def connect_to_mongo(db_url: str, db_name: str) -> None:
    mongodb.client = AsyncIOMotorClient(db_url, serverSelectionTimeoutMS=8_000)
    mongodb.database = mongodb.client[db_name]
    try:
        await mongodb.client.server_info()
        await create_indexes()
    except Exception:
        await close_mongo_connection()
        raise
    logger.info("Connected to MongoDB")


async def close_mongo_connection() -> None:
    if mongodb.client:
        mongodb.client.close()
    mongodb.client = mongodb.database = None


async def create_indexes() -> None:
    db = mongodb.database
    await asyncio.gather(
        # Also serves lookups by user_id alone.
        db.user_books.create_index([("user_id", 1), ("book_ref_id", 1)], unique=True),
        db.global_book_metadata.create_index([("author", 1)]),
        db.global_book_metadata.create_index([("categories", 1)]),
        db.global_book_metadata.create_index([("last_api_update", 1)]),
        db.enrichment_log.create_index([("at", 1)], expireAfterSeconds=int(ENRICHMENT_TTL.total_seconds())),
    )


def get_database() -> AsyncIOMotorDatabase:
    return mongodb.database
