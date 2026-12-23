"""The starter catalogue: what search and recommendations work from before any network call."""
from __future__ import annotations

import hashlib
import json
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List

from pymongo import UpdateOne

CATALOG = Path(__file__).parent / "catalog.json"


def load_catalog() -> List[Dict[str, Any]]:
    return json.loads(CATALOG.read_text(encoding="utf-8"))


async def seed_database(db) -> int:
    """Upsert the catalogue if this version of it is not in the database yet."""
    version = hashlib.sha256(CATALOG.read_bytes()).hexdigest()
    if await db.meta.find_one({"_id": "seed", "version": version}):
        return 0
    now = datetime.utcnow()
    operations = []
    for book in load_catalog():
        fields = {key: value for key, value in book.items() if key != "id"}
        fields.update(source="seed", is_webnovel=False, last_api_update=now)
        operations.append(UpdateOne({"_id": book["id"]}, {"$set": fields}, upsert=True))
    await db.global_book_metadata.bulk_write(operations, ordered=False)
    await db.meta.update_one({"_id": "seed"}, {"$set": {"version": version}}, upsert=True)
    return len(operations)
