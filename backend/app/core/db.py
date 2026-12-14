"""
MongoDB: who the users are and which styles belong to whom.

Two collections:
    users   {_id: ObjectId, email, password_hash, created_at}
    styles  {_id: style_id, owner_id: str(user _id), name, created_at}

The heavy style data (glyph PNGs, meta.json, the AI model) stays on disk under
storage/styles/<style_id>/ exactly as before. MongoDB only records the owner,
so listing "my styles" is one indexed query.

Tests swap in an in-memory fake (mongomock) with `use_database()`.
"""
from __future__ import annotations

from datetime import datetime, timezone

from bson import ObjectId
from bson.errors import InvalidId
from pymongo import ASCENDING, MongoClient
from pymongo.database import Database
from pymongo.errors import DuplicateKeyError

from app import config

_db: Database | None = None


def use_database(db: Database) -> None:
    """Use this database object from now on (tests pass a mongomock one)."""
    global _db
    _db = db
    db.users.create_index([("email", ASCENDING)], unique=True)
    db.styles.create_index([("owner_id", ASCENDING)])


def get_db() -> Database:
    """The app's database, connecting on first use."""
    if _db is None:
        client = MongoClient(config.MONGO_URL, serverSelectionTimeoutMS=config.MONGO_TIMEOUT_MS)
        use_database(client[config.MONGO_DB_NAME])
    return _db


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


# ---------------------------------------------------------------------------
# users
# ---------------------------------------------------------------------------
class EmailTakenError(Exception):
    """Raised when registering an email that already has an account."""


def create_user(email: str, password_hash: str) -> dict:
    """Insert a new user and return it. Raises EmailTakenError on duplicates."""
    user = {"email": email, "password_hash": password_hash, "created_at": _now()}
    try:
        user["_id"] = get_db().users.insert_one(user).inserted_id
    except DuplicateKeyError:
        raise EmailTakenError(email)
    return user


def find_user_by_email(email: str) -> dict | None:
    """The user with this (already lower-cased) email, or None."""
    return get_db().users.find_one({"email": email})


def find_user_by_id(user_id: str) -> dict | None:
    """The user with this id, or None (also for malformed ids)."""
    try:
        return get_db().users.find_one({"_id": ObjectId(user_id)})
    except InvalidId:
        return None


# ---------------------------------------------------------------------------
# style ownership
# ---------------------------------------------------------------------------
def add_style(style_id: str, owner_id: str, name: str) -> None:
    """Record that `owner_id` owns this style (or update its name)."""
    get_db().styles.update_one({"_id": style_id},
                               {"$set": {"owner_id": owner_id, "name": name},
                                "$setOnInsert": {"created_at": _now()}},
                               upsert=True)


def owns_style(owner_id: str, style_id: str) -> bool:
    """True if this user owns this style."""
    return get_db().styles.count_documents({"_id": style_id, "owner_id": owner_id}, limit=1) == 1


def style_ids_of(owner_id: str) -> list[str]:
    """Ids of every style this user owns."""
    return [d["_id"] for d in get_db().styles.find({"owner_id": owner_id}, {"_id": 1})]


def owned_style_ids() -> set[str]:
    """Ids of every style that has an owner (used by the claim script)."""
    return {d["_id"] for d in get_db().styles.find({}, {"_id": 1})}


def remove_style(style_id: str) -> None:
    """Forget a style's owner record (after it was deleted from disk)."""
    get_db().styles.delete_one({"_id": style_id})
