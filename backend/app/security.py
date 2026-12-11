import hashlib
import os
import secrets
from datetime import timedelta

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from bson import ObjectId
from fastapi import HTTPException, Request
from pymongo import ReturnDocument

from .db import now

passwords = PasswordHasher()


def fail(status, code, message):
    raise HTTPException(status, {"code": code, "message": message, "details": {}})


def oid(value):
    if not isinstance(value, str) or not ObjectId.is_valid(value):
        fail(422, "invalid_id", "Expected a valid identifier.")
    return ObjectId(value)


def secret():
    key = os.environ.get("JWT_SECRET", "")
    if len(key) < 32:
        raise RuntimeError("JWT_SECRET must contain at least 32 characters.")
    return key


def verify(stored, supplied):
    try:
        return passwords.verify(stored, supplied)
    except VerificationError:
        return False


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def session(db, user, response):
    refresh, csrf = secrets.token_urlsafe(40), secrets.token_urlsafe(24)
    db.sessions.insert_one({"digest": digest(refresh), "user_id": user["_id"],
                            "csrf": digest(csrf), "expires_at": now() + timedelta(days=7)})
    response.set_cookie("grv_refresh", refresh, httponly=True, samesite="strict",
                        secure=os.getenv("COOKIE_SECURE") == "true", max_age=604800,
                        path="/api/v1/auth")
    return {"access_token": jwt.encode({"sub": str(user["_id"]), "aud": "grievanceiq",
                                        "sid": digest(refresh), "exp": now() + timedelta(minutes=15)},
                                       secret(), algorithm="HS256"), "csrf": csrf}


def take_session(db, request):
    token = request.cookies.get("grv_refresh")
    csrf = request.headers.get("x-csrf-token")
    if not token or not csrf:
        fail(401, "session_required", "Sign in again.")
    current = db.sessions.find_one_and_delete({"digest": digest(token), "csrf": digest(csrf),
                                               "expires_at": {"$gt": now()}})
    if not current:
        fail(401, "session_expired", "Sign in again.")
    return current


def actor(request: Request):
    auth = request.headers.get("authorization", "")
    try:
        if not auth.startswith("Bearer "):
            raise jwt.InvalidTokenError()
        payload = jwt.decode(auth[7:], secret(), algorithms=["HS256"], audience="grievanceiq")
    except jwt.InvalidTokenError:
        fail(401, "authentication_required", "Sign in to continue.")
    db = request.app.state.db
    if not db.sessions.find_one({"digest": payload["sid"], "expires_at": {"$gt": now()}}, {"_id": 1}):
        fail(401, "session_expired", "Sign in again.")
    user = db.users.find_one({"_id": ObjectId(payload["sub"]), "active": True})
    if not user:
        fail(401, "account_unavailable", "Account unavailable.")
    if user.get("organization_id") and not db.organizations.find_one(
        {"_id": user["organization_id"], "status": "APPROVED"}
    ):
        fail(403, "organization_unavailable", "Organization access is suspended.")
    return user


def allow(user, *roles):
    if user["role"] not in roles:
        fail(403, "forbidden", "This action requires a different role.")


def rate(db, key, maximum, seconds):
    stamp = int(now().timestamp()) // seconds
    row = db.rate_limits.find_one_and_update(
        {"key": f"{key}:{stamp}"}, {"$inc": {"count": 1}, "$setOnInsert": {
            "expires_at": now() + timedelta(seconds=seconds)}},
        upsert=True, return_document=ReturnDocument.AFTER)
    if row["count"] > maximum:
        fail(429, "rate_limit", "Try again later.")
