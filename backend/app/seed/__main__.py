"""Fill the database before the app needs it. Vercel runs this in the build; it does nothing the second time.

    MONGODB_URL=... python -m app.seed
"""
from __future__ import annotations

import asyncio
import os

from app.config import settings
from app.db.mongodb import close_mongo_connection, connect_to_mongo, get_database
from app.seed import seed_database, seed_library


async def main() -> None:
    if not (os.environ.get("MONGODB_URL") or os.environ.get("MONGODB_URI")):
        print("No MONGODB_URL or MONGODB_URI yet: the app will fill the database when it first starts.")
        return
    await connect_to_mongo(settings.MONGODB_URL, settings.DATABASE_NAME)
    try:
        added = await seed_database(get_database()) + await seed_library(get_database())
        print(f"Stored {added} titles" if added else "Every title is already stored")
    finally:
        await close_mongo_connection()


asyncio.run(main())
