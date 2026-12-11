import os
from datetime import datetime, timezone
from functools import lru_cache

from bson import ObjectId
from pymongo import MongoClient


def now():
    return datetime.now(timezone.utc)


@lru_cache
def database():
    return MongoClient(os.getenv("MONGODB_URI", "mongodb://localhost:27017"),
                       tz_aware=True, serverSelectionTimeoutMS=4000)[os.getenv("DB_NAME", "grievanceiq")]


def indexes(db):
    for collection, keys in {
        "users": ["email"], "organizations": ["code"], "tickets": ["public_id"],
        "departments": [("organization_id", "code")],
        "routing_rules": [("organization_id", "category")],
        "jobs": ["ticket_id"], "sessions": ["digest"], "rate_limits": ["key"],
    }.items():
        for key in keys:
            db[collection].create_index(key if isinstance(key, str) else [(x, 1) for x in key], unique=True)
    for collection, fields in {
        "tickets": [("citizen_id", "created_at"), ("organization_id", "status", "priority", "created_at"),
                    ("organization_id", "department_id", "status"), ("assigned_agent_id", "status"),
                    ("escalation_status", "due_at")],
        "jobs": [("state", "next_run_at", "lease_until")],
        "messages": [("ticket_id", "created_at")], "events": [("ticket_id", "created_at")],
        "notifications": [("user_id", "read_at")],
    }.items():
        for key in fields:
            db[collection].create_index([(x, 1) for x in key])
    for name in ("sessions", "rate_limits"):
        db[name].create_index("expires_at", expireAfterSeconds=0)


def serialize(value):
    if isinstance(value, ObjectId):
        return str(value)
    if isinstance(value, list):
        return [serialize(item) for item in value]
    if isinstance(value, dict):
        return {("id" if k == "_id" else k): serialize(v) for k, v in value.items()}
    return value
