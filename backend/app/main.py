import json
import os
from collections import Counter
from contextlib import asynccontextmanager
from datetime import timedelta
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, FastAPI, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pymongo.errors import DuplicateKeyError, PyMongoError
from starlette.exceptions import HTTPException

from . import schemas as s
from .db import database, indexes, now, serialize
from .dependencies import DB, User, page, profile
from .security import allow, fail, oid, passwords, rate, secret, session, take_session, verify
from .taxonomy import categories
from .tickets import (STAFF, TERMINAL, admins, approved, can_work, change, create_ticket, enqueue,
                      event, notify, route, scope, ticket)

api = APIRouter(prefix="/api/v1")


def ticket_view(row, user):
    fields = dict(row)
    fields.pop("analysis_requested", None)
    fields.pop("analysis_token", None)
    if user["role"] == "CITIZEN":
        for key in ("citizen_id", "human_override_fields", "assigned_agent_id"):
            fields.pop(key, None)
    else:
        fields.pop("duplicate_candidates", None)
    return serialize(fields)


@api.post("/auth/register", status_code=201)
def register(data: s.Registration, request: Request, db: DB):
    rate(db, f"register:{request.client.host}", 10, 3600)
    row = {"name": data.name, "email": data.email.lower(), "password_hash": passwords.hash(data.password),
           "role": "CITIZEN", "organization_id": None, "department_id": None,
           "active": True, "preferred_language": "auto", "created_at": now()}
    row["_id"] = db.users.insert_one(row).inserted_id
    return profile(row)


@api.post("/auth/login")
def login(data: s.Login, request: Request, response: Response, db: DB):
    rate(db, f"login:{request.client.host}", 30, 900)
    rate(db, f"login-address:{data.email.lower()}", 10, 900)
    user = db.users.find_one({"email": data.email.lower(), "active": True})
    stored = user["password_hash"] if user else request.app.state.dummy_hash
    if not verify(stored, data.password) or not user:
        fail(401, "invalid_credentials", "Email or password is incorrect.")
    if user.get("organization_id") and not db.organizations.find_one(
        {"_id": user["organization_id"], "status": "APPROVED"}
    ):
        fail(403, "organization_unavailable", "Organization access is suspended.")
    return {**session(db, user, response), "user": profile(user)}


@api.post("/auth/refresh")
def refresh(request: Request, response: Response, db: DB):
    previous = take_session(db, request)
    user = db.users.find_one({"_id": previous["user_id"], "active": True})
    if not user:
        fail(401, "account_unavailable", "Account unavailable.")
    return {**session(db, user, response), "user": profile(user)}


@api.post("/auth/logout")
def logout(request: Request, response: Response, db: DB):
    take_session(db, request)
    response.delete_cookie("grv_refresh", path="/api/v1/auth", httponly=True, samesite="strict",
                           secure=os.getenv("COOKIE_SECURE") == "true")
    return {"signed_out": True}


@api.get("/auth/me")
def me(user: User):
    return profile(user)


@api.patch("/auth/me")
def edit_profile(data: s.Profile, user: User, db: DB):
    db.users.update_one({"_id": user["_id"]}, {"$set": data.model_dump()})
    return profile({**user, **data.model_dump()})


@api.get("/organizations/public")
def public_orgs(db: DB):
    rows = db.organizations.find({"status": "APPROVED"}, {"name": 1, "sector": 1}).sort("name", 1)
    return {"items": serialize(list(rows))}


@api.post("/tickets", status_code=201)
def submit(data: s.Complaint, user: User, db: DB):
    allow(user, "CITIZEN")
    rate(db, f"submission:{user['_id']}", 15, 3600)
    selected = approved(db, oid(data.organization_id))["_id"] if data.organization_id else None
    row = create_ticket(db, user, data, selected)
    return {k: row[k] for k in ("public_id", "status", "analysis_status")}


@api.post("/text-preview")
def text_preview(data: s.TextPreview, user: User):
    allow(user, "CITIZEN")
    from .nlp import detect, translate

    try:
        language, confidence, source = detect(data.text, data.language)
        english = data.text if language == "en" else (translate(data.text, "hi" if language == "hinglish" else language, "en")
                                                    if language in {"hi", "kn", "ta", "te", "hinglish"} else None)
        return {"detected_language": language, "confidence": confidence, "source": source,
                "english_text": english, "available": english is not None}
    except Exception:
        return {"detected_language": None, "confidence": 0, "source": "model_unavailable",
                "english_text": None, "available": False}


@api.get("/tickets")
def tickets(user: User, db: DB, status: str | None = None, q: str = "",
            limit: Annotated[int, Query(ge=1, le=100)] = 50,
            offset: Annotated[int, Query(ge=0)] = 0):
    import re
    filt = scope(user)
    if status:
        filt["status"] = status
    if q:
        filt["$and"] = [{"$or": [{k: {"$regex": re.escape(q[:100]), "$options": "i"}}
                                for k in ("subject", "public_id")]}]
    if user["role"] == "CENTRAL_ADMIN":
        event(db, {"_id": None}, user["_id"], "CENTRAL_TICKET_LIST")
    projection = {k: 1 for k in ("public_id", "subject", "status", "priority", "analysis_status",
                                  "escalation_status", "created_at", "due_at")}
    return page(db.tickets, filt, limit, offset, projection)


def visible_messages(user, row):
    filters = [{"visibility": "PUBLIC"}]
    role = user["role"]
    if role == "CENTRAL_ADMIN":
        filters.append({"visibility": {"$in": ["CENTRAL_ONLY", "INTERNAL"]}})
    elif role != "CITIZEN":
        filters.append({"visibility": "INTERNAL", "organization_id_at_creation": row["organization_id"]})
    return {"ticket_id": row["_id"], "$or": filters}


@api.get("/tickets/{public_id}")
def detail(public_id: str, user: User, db: DB):
    row = ticket(db, user, public_id)
    if user["role"] == "CENTRAL_ADMIN":
        event(db, row, user["_id"], "CENTRAL_TICKET_VIEW")
    result = ticket_view(row, user)
    result["messages"] = serialize(list(db.messages.find(visible_messages(user, row), {"author_id": 0,
                                            "organization_id_at_creation": 0}).sort("_id", 1)))
    return result


@api.get("/tickets/{public_id}/events")
def timeline(public_id: str, user: User, db: DB):
    row = ticket(db, user, public_id)
    if user["role"] == "CENTRAL_ADMIN":
        event(db, row, user["_id"], "CENTRAL_TIMELINE_VIEW")
        return page(db.events, {"ticket_id": row["_id"]})
    return page(db.events, {"ticket_id": row["_id"], "action": {"$in": [
        "RECEIVED", "ROUTED", "TRANSFERRED", "CLAIMED", "STATUS_CHANGED", "ESCALATED",
        "REOPENED", "ANALYZED", "OVERDUE"]}}, projection={"action": 1, "created_at": 1})


@api.post("/tickets/{public_id}/confirm-organization")
def confirm(public_id: str, data: s.Confirm, user: User, db: DB):
    allow(user, "CITIZEN")
    row = ticket(db, user, public_id)
    org = approved(db, oid(data.organization_id))
    candidates = row.get("organization_candidates", [])
    if (row["status"] != "CENTRAL_REVIEW" or row.get("review_reasons") != ["confirm_organization"]
            or len(candidates) != 1 or candidates[0]["organization_id"] != org["_id"]):
        fail(409, "central_review_required", "Central review must confirm this routing.")
    return ticket_view(route(db, user, row, data.version, org, row["primary_category"],
                             row["priority"], "Citizen confirmed the suggested organization."), user)


@api.post("/tickets/{public_id}/route")
def central_route(public_id: str, data: s.Route, user: User, db: DB):
    allow(user, "CENTRAL_ADMIN")
    row = ticket(db, user, public_id)
    return ticket_view(route(db, user, row, data.version, approved(db, oid(data.organization_id)),
                             data.category, data.priority, data.reason), user)


@api.post("/tickets/{public_id}/claim")
def claim(public_id: str, data: s.Change, user: User, db: DB):
    allow(user, "AGENT")
    row = ticket(db, user, public_id)
    department = db.departments.find_one({"_id": user["department_id"], "organization_id": user["organization_id"],
                                          "active": True})
    if not department:
        fail(403, "department_unavailable", "Department unavailable.")
    return ticket_view(change(db, user, row, data.version, {
        "assigned_agent_id": user["_id"], "status": "IN_PROGRESS"}, "CLAIMED",
        constraints={"assigned_agent_id": None, "department_id": user["department_id"], "status": "OPEN"}), user)


@api.post("/tickets/{public_id}/assign")
def assign(public_id: str, data: s.Assign, user: User, db: DB):
    allow(user, "ORG_ADMIN")
    row = ticket(db, user, public_id)
    target = db.users.find_one({"_id": oid(data.agent_id), "organization_id": user["organization_id"],
                                "department_id": row["department_id"], "role": "AGENT", "active": True})
    if not target:
        fail(422, "invalid_agent", "Choose an active agent in the ticket department.")
    if row["status"] in TERMINAL:
        fail(409, "invalid_transition", "Reopen before assignment.")
    updated = change(db, user, row, data.version, {"assigned_agent_id": target["_id"],
                     "status": "IN_PROGRESS" if row["status"] == "OPEN" else row["status"]}, "ASSIGNED")
    notify(db, [target["_id"]], updated, "ASSIGNED", tenant_scoped=True)
    return ticket_view(updated, user)


@api.post("/tickets/{public_id}/move-department")
def move_department(public_id: str, data: s.Reroute, user: User, db: DB):
    allow(user, "ORG_ADMIN")
    row = ticket(db, user, public_id)
    if row["status"] in TERMINAL:
        fail(409, "invalid_transition", "Reopen before moving the ticket.")
    target = db.departments.find_one({"_id": oid(data.department_id), "active": True,
                                      "organization_id": user["organization_id"]})
    if not target or target["_id"] == row["department_id"]:
        fail(422, "invalid_department", "Choose a different active department in your organization.")
    updated = change(db, user, row, data.version, {"department_id": target["_id"], "status": "OPEN",
                     "assigned_agent_id": None}, "DEPARTMENT_MOVED", reason=data.reason)
    return ticket_view(updated, user)


@api.patch("/tickets/{public_id}/classification")
def classify(public_id: str, data: s.Classification, user: User, db: DB):
    allow(user, *STAFF)
    row = ticket(db, user, public_id)
    can_work(user, row)
    if row.get("sector") and data.category not in categories(row["sector"]):
        fail(422, "invalid_category", "Category does not belong to this sector.")
    fields = {"primary_category": data.category, "priority": data.priority,
              "priority_reason": "Staff correction", "human_override_fields":
              sorted(set(row["human_override_fields"]) | {"primary_category", "priority", "priority_reason"})}
    updated = change(db, user, row, data.version, fields, "CLASSIFICATION_CORRECTED", reason=data.reason)
    for field in ("primary_category", "priority"):
        if row.get(field) != fields[field]:
            db.feedback.insert_one({"ticket_id": row["_id"], "actor_id": user["_id"], "field": field,
                                    "predicted_value": row.get(field), "corrected_value": fields[field],
                                    "model_version": row.get("model_metadata", {}).get(field), "created_at": now()})
    return ticket_view(updated, user)


@api.patch("/tickets/{public_id}/status")
def transition(public_id: str, data: s.Transition, user: User, db: DB):
    row = ticket(db, user, public_id)
    allowed = {"IN_PROGRESS": {"WAITING_FOR_CITIZEN", "RESOLVED"},
               "WAITING_FOR_CITIZEN": {"IN_PROGRESS"}}
    role = user["role"]
    old, new = row["status"], data.status
    if role == "CITIZEN":
        valid = old == "RESOLVED" and new == "CLOSED"
    else:
        can_work(user, row)
        valid = new in allowed.get(old, set())
    if not valid:
        fail(409, "invalid_transition", "This status change is unavailable.")
    fields = {"status": new}
    if new in TERMINAL:
        fields[f"{new.lower()}_at"] = now()
    updated = change(db, user, row, data.version, fields, "STATUS_CHANGED")
    notify(db, [row["citizen_id"]] if role != "CITIZEN" else [row["assigned_agent_id"]], updated, new,
           tenant_scoped=role == "CITIZEN")
    return ticket_view(updated, user)


@api.post("/tickets/{public_id}/reopen")
def reopen(public_id: str, data: s.Reason, user: User, db: DB):
    allow(user, "CITIZEN", "CENTRAL_ADMIN")
    row = ticket(db, user, public_id)
    if user["role"] == "CITIZEN":
        valid = row["status"] == "RESOLVED" and row["resolved_at"] >= now() - timedelta(
            days=int(os.getenv("REOPEN_DAYS", "7")))
    else:
        valid = row["status"] in TERMINAL
    if not valid:
        fail(409, "reopen_unavailable", "This ticket cannot be reopened.")
    org = approved(db, row["organization_id"])
    fields = {"status": "IN_PROGRESS" if row["assigned_agent_id"] else "OPEN", "resolved_at": None,
              "closed_at": None, "escalation_status": "NONE",
              "due_at": now() + timedelta(hours=org["sla_hours"][row["priority"]])}
    return ticket_view(change(db, user, row, data.version, fields, "REOPENED", reason=data.reason), user)


@api.post("/tickets/{public_id}/escalate")
def escalate(public_id: str, data: s.Reason, user: User, db: DB):
    row = ticket(db, user, public_id)
    if row["status"] == "CLOSED" or row["escalation_status"] not in {"NONE", "CLEARED"}:
        fail(409, "escalation_unavailable", "An escalation already exists or the ticket is closed.")
    updated = change(db, user, row, data.version, {"escalation_status": "REQUESTED"},
                     "ESCALATED", reason=data.reason)
    notify(db, admins(db), updated, "ESCALATION_REQUESTED")
    if row["organization_id"]:
        notify(db, admins(db, row["organization_id"]), updated, "ESCALATION_REQUESTED", tenant_scoped=True)
    return ticket_view(updated, user)


@api.patch("/tickets/{public_id}/escalate")
def review_escalation(public_id: str, data: s.Transition, user: User, db: DB):
    allow(user, "CENTRAL_ADMIN", "ORG_ADMIN")
    row = ticket(db, user, public_id)
    allowed = {"REQUESTED": {"UNDER_REVIEW"}, "OVERDUE": {"UNDER_REVIEW"},
               "UNDER_REVIEW": {"CLEARED"}}
    if data.status not in allowed.get(row["escalation_status"], set()):
        fail(409, "invalid_transition", "This escalation transition is unavailable.")
    return ticket_view(change(db, user, row, data.version, {"escalation_status": data.status},
                              "ESCALATION_UPDATED"), user)


@api.post("/tickets/{public_id}/retry-analysis")
def retry(public_id: str, user: User, db: DB):
    allow(user, "CENTRAL_ADMIN")
    row = ticket(db, user, public_id)
    enqueue(db, row)
    job = db.jobs.find_one_and_update({"ticket_id": row["_id"], "state": {"$in": ["FAILED", "DONE"]}},
                                     {"$set": {"state": "QUEUED", "attempts": 0, "next_run_at": now(),
                                               "lease_until": None}})
    if job:
        event(db, row, user["_id"], "ANALYSIS_RETRY")
    return {"accepted": True}


@api.post("/tickets/{public_id}/translate-reply")
def preview(public_id: str, data: s.Preview, user: User, db: DB):
    from .nlp import translate
    allow(user, *STAFF)
    row = ticket(db, user, public_id)
    can_work(user, row)
    try:
        translated = translate(data.body, "en", data.language)
    except Exception:
        fail(503, "translation_unavailable", "The local reply translation model is unavailable.")
    preview_id = db.reply_previews.insert_one({"ticket_id": row["_id"], "author_id": user["_id"],
        "body": data.body, "translated_body": translated, "language": data.language,
        "expires_at": now() + timedelta(minutes=20)}).inserted_id
    return {"preview_id": str(preview_id), "translated_body": translated, "language": data.language}


def add_message(db, user, row, data, private):
    can_work(user, row)
    if row["status"] == "CLOSED":
        fail(409, "closed", "The ticket is closed.")
    translated, language = None, None
    if data.preview_id:
        prior = db.reply_previews.find_one({"_id": oid(data.preview_id), "ticket_id": row["_id"],
            "author_id": user["_id"], "body": data.body, "expires_at": {"$gt": now()}})
        if not prior or private:
            fail(422, "invalid_preview", "Preview the current reply again.")
        translated, language = prior["translated_body"], prior["language"]
    visibility = ("CENTRAL_ONLY" if user["role"] == "CENTRAL_ADMIN" else "INTERNAL") if private else "PUBLIC"
    msg = {"ticket_id": row["_id"], "author_id": user["_id"], "author_role": user["role"],
           "organization_id_at_creation": row["organization_id"],
           "original_body": data.body, "translated_body": translated, "language": language,
           "visibility": visibility, "created_at": now()}
    msg["_id"] = db.messages.insert_one(msg).inserted_id
    if not private:
        if user["role"] == "CITIZEN":
            if row["status"] == "WAITING_FOR_CITIZEN":
                db.tickets.update_one({"_id": row["_id"], "version": row["version"]},
                                      {"$set": {"status": "IN_PROGRESS", "updated_at": now()},
                                       "$inc": {"version": 1}})
            if row["organization_id"]:
                recipients = [row["assigned_agent_id"]] if row["assigned_agent_id"] else admins(db, row["organization_id"])
                notify(db, recipients, row, "CITIZEN_REPLY", tenant_scoped=True)
            else:
                notify(db, admins(db), row, "CITIZEN_REPLY")
        else:
            notify(db, [row["citizen_id"]], row, "STAFF_REPLY")
    event(db, row, user["_id"], "NOTE_ADDED" if private else "MESSAGE_POSTED")
    return {"id": str(msg["_id"])}


@api.post("/tickets/{public_id}/messages", status_code=201)
def message(public_id: str, data: s.Message, user: User, db: DB):
    return add_message(db, user, ticket(db, user, public_id), data, False)


@api.post("/tickets/{public_id}/notes", status_code=201)
def note(public_id: str, data: s.Message, user: User, db: DB):
    allow(user, *STAFF)
    return add_message(db, user, ticket(db, user, public_id), data, True)


def queue(user, db, filter_by):
    event(db, {"_id": None}, user["_id"], "CENTRAL_QUEUE_VIEW")
    return page(db.tickets, filter_by, projection={"public_id": 1, "subject": 1, "status": 1,
                                                  "escalation_status": 1, "analysis_status": 1})


@api.get("/central/review")
def review_queue(user: User, db: DB):
    allow(user, "CENTRAL_ADMIN")
    return queue(user, db, {"status": {"$in": ["CENTRAL_REVIEW", "RECEIVED"]}})


@api.get("/central/escalations")
def central_escalations(user: User, db: DB):
    allow(user, "CENTRAL_ADMIN")
    return queue(user, db, {"escalation_status": {"$nin": ["NONE", "CLEARED"]}})


@api.get("/org/escalations")
def org_escalations(user: User, db: DB):
    allow(user, "ORG_ADMIN")
    return page(db.tickets, {**scope(user), "escalation_status": {"$nin": ["NONE", "CLEARED"]}},
                projection={"public_id": 1, "subject": 1, "status": 1, "escalation_status": 1})


@api.get("/central/audit")
def audit(user: User, db: DB, offset: Annotated[int, Query(ge=0)] = 0):
    allow(user, "CENTRAL_ADMIN")
    event(db, {"_id": None}, user["_id"], "CENTRAL_AUDIT_VIEW")
    return page(db.events, {}, offset=offset)


def statistics(db, user):
    fields = ["status", "sector", "priority", "detected_language", "primary_category", "organization_id",
              "department_id", "escalation_status"]
    rows = list(db.tickets.find(scope(user), {k: 1 for k in [*fields, "due_at"]}))
    result = {"total": len(rows), "overdue": sum(
        bool(r.get("due_at") and r["due_at"] < now() and r["status"] not in TERMINAL) for r in rows)}
    for key in fields:
        result[key] = dict(Counter(str(r.get(key) or "Unassigned") for r in rows))
    for field, collection in [("organization_id", "organizations"), ("department_id", "departments")]:
        result[field] = {db[collection].find_one({"_id": oid(key)}, {"name": 1}).get("name", key)
                         if key != "Unassigned" else key: value for key, value in result[field].items()}
    return result


@api.get("/analytics")
def common_analytics(user: User, db: DB):
    if user["role"] == "CENTRAL_ADMIN":
        event(db, {"_id": None}, user["_id"], "CENTRAL_ANALYTICS_VIEW")
    return statistics(db, user)


@api.get("/central/analytics")
def central_analytics(user: User, db: DB):
    allow(user, "CENTRAL_ADMIN")
    return common_analytics(user, db)


@api.get("/org/analytics")
def org_analytics(user: User, db: DB):
    allow(user, "ORG_ADMIN")
    return statistics(db, user)


@api.get("/central/model-metrics")
def model_metrics(user: User):
    allow(user, "CENTRAL_ADMIN")
    path = Path(os.getenv("MODEL_DIR", "ml/artifacts")) / "metrics.json"
    result = json.loads(path.read_text()) if path.exists() else {"status": "not trained", "models": {}}
    reports = Path(os.getenv("EVALUATION_REPORT_DIR", "ml/reports"))
    result["pipeline_reports"] = {}
    for name in ("language", "indiclid", "english-pipeline", "pipeline"):
        candidate = reports / f"{name}.json"
        if candidate.is_file():
            summary = json.loads(candidate.read_text())
            result["pipeline_reports"][name] = {key: value for key, value in summary.items() if key != "cases"}
    return result


@api.get("/notifications")
def notifications(user: User, db: DB):
    own = list(db.notifications.find({"user_id": user["_id"]}).sort("_id", -1).limit(100))
    output = []
    for row in own:
        link = row.get("ticket_id")
        active = db.tickets.find_one({**scope(user), "_id": link}, {"public_id": 1}) if link else None
        if link and not active:
            continue
        output.append({k: row[k] for k in ("_id", "type", "read_at", "created_at")} |
                      {"public_id": active["public_id"] if active else None})
    return {"items": serialize(output)}


@api.patch("/notifications/{identifier}/read")
def mark_read(identifier: str, user: User, db: DB):
    result = db.notifications.update_one({"_id": oid(identifier), "user_id": user["_id"]},
                                         {"$set": {"read_at": now()}})
    if not result.matched_count:
        fail(404, "notification_missing", "Notification not found.")
    return {"read": True}


@api.get("/health/live")
def live():
    return {"status": "up"}


@api.get("/health/ready")
def ready(db: DB):
    db.command("ping")
    return {"status": "ready"}


def create_app(db=None):
    @asynccontextmanager
    async def lifespan(app):
        secret()
        app.state.db = database() if db is None else db
        indexes(app.state.db)
        app.state.db.reply_previews.create_index("expires_at", expireAfterSeconds=0)
        app.state.dummy_hash = passwords.hash(os.urandom(32).hex())
        yield

    app = FastAPI(title="GrievanceIQ", version="1.0.0", lifespan=lifespan)
    configured_origins = os.getenv("FRONTEND_ORIGIN", "http://localhost:5173")
    origins = [item.strip() for item in configured_origins.split(",") if item.strip()] or ["http://localhost:5173"]
    app.add_middleware(CORSMiddleware, allow_origins=origins, allow_credentials=True,
                       allow_methods=["GET", "POST", "PATCH"], allow_headers=[
                           "Authorization", "Content-Type", "X-CSRF-Token"])

    @app.middleware("http")
    async def origin_guard(request, call_next):
        supplied = request.headers.get("origin")
        if request.method not in {"GET", "HEAD", "OPTIONS"} and supplied and supplied not in origins:
            return JSONResponse({"code": "origin_denied", "message": "Origin is not allowed.", "details": {}},
                                status_code=403)
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    @app.exception_handler(HTTPException)
    def http_error(request, exc):
        detail = exc.detail if isinstance(exc.detail, dict) else {
            "code": "http_error", "message": exc.detail, "details": {}}
        return JSONResponse(detail, status_code=exc.status_code)

    @app.exception_handler(RequestValidationError)
    def invalid(request, exc):
        details = [{"field": ".".join(map(str, e["loc"])), "message": e["msg"]} for e in exc.errors()]
        return JSONResponse({"code": "invalid_input", "message": "Check the submitted fields.", "details": details},
                            status_code=422)

    @app.exception_handler(DuplicateKeyError)
    def duplicate(request, exc):
        return JSONResponse({"code": "duplicate", "message": "That record already exists.", "details": {}},
                            status_code=409)

    @app.exception_handler(PyMongoError)
    def database_error(request, exc):
        return JSONResponse({"code": "database_error", "message": "The database is unavailable.", "details": {}},
                            status_code=503)

    from .registry import registry
    app.include_router(api)
    app.include_router(registry)
    return app


app = create_app()
