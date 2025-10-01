from motor.motor_asyncio import AsyncIOMotorClient, AsyncIOMotorDatabase
from typing import Optional
import logging

logger = logging.getLogger(__name__)

class MongoDB:
    client: Optional[AsyncIOMotorClient] = None
    database: Optional[AsyncIOMotorDatabase] = None

mongodb = MongoDB()

async def connect_to_mongo(db_url: str, db_name: str):
    """Create database connection."""
    try:
        mongodb.client = AsyncIOMotorClient(db_url)
        mongodb.database = mongodb.client[db_name]
        
        # Test the connection
        await mongodb.client.server_info()
        logger.info("Connected to MongoDB successfully")
        
        # Create indexes
        await create_indexes()
        
    except Exception as e:
        logger.error(f"Could not connect to MongoDB: {e}")
        raise

async def close_mongo_connection():
    """Close database connection."""
    if mongodb.client:
        mongodb.client.close()
        logger.info("Disconnected from MongoDB")

async def create_indexes():
    """Create database indexes for better performance."""
    # Index for user_books collection
    user_books_collection = mongodb.database.user_books
    await user_books_collection.create_index([("user_id", 1)])
    await user_books_collection.create_index([("book_ref_id", 1)])
    await user_books_collection.create_index([("user_id", 1), ("book_ref_id", 1)], unique=True)
    
    # Index for global_book_metadata collection
    book_metadata_collection = mongodb.database.global_book_metadata
    await book_metadata_collection.create_index([("_id", 1)])  # ISBN as _id
    await book_metadata_collection.create_index([("last_api_update", 1)])
    
    logger.info("Database indexes created successfully")

def get_database() -> AsyncIOMotorDatabase:
    """Get database instance."""
    return mongodb.database 