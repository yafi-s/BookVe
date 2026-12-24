"""Fill the database before the app needs it. Vercel runs this when it builds the backend. Once done, it does nothing.

    MONGODB_URL=... python -m app.seed
"""
from __future__ import annotations

import asyncio
import os

from pymongo.errors import PyMongoError

import app.main  # noqa: F401  so that an app that cannot start fails the build, not the first visitor
from app.config import settings
from app.db.mongodb import close_mongo_connection, connect_to_mongo, get_database
from app.seed import seed_database, seed_library

LATER = "the app will store the titles when it first starts"


async def main() -> None:
    if not (os.environ.get("MONGODB_URL") or os.environ.get("MONGODB_URI")):
        print(f"No MONGODB_URL or MONGODB_URI yet: {LATER}.")
        return
    try:
        await connect_to_mongo(settings.MONGODB_URL, settings.DATABASE_NAME)
        added = await seed_database(get_database()) + await seed_library(get_database())
        print(f"Stored {added} titles" if added else "Every title is already stored")
    except PyMongoError as exc:
        # The name only: the message can hold the address of the database.
        print(f"The database did not answer ({type(exc).__name__}): {LATER}.")
    finally:
        await close_mongo_connection()


asyncio.run(main())
