import secrets
from datetime import timedelta

from pymongo import ReturnDocument

from .db import now
from .security import fail
from .taxonomy import categories

TERMINAL = {"RESOLVED", "CLOSED"}
STAFF = ("CENTRAL_ADMIN", "ORG_ADMIN", "AGENT")


def scope(user):
    role = user["role"]
    if role == "CENTRAL_ADMIN":
        return {}
    if role == "CITIZEN":
        return {"citizen_id": user["_id"]}
    tenant = {"organization_id": user["organization_id"]}
    if role == "AGENT":
        tenant["$or"] = [
            {"assigned_agent_id": user["_id"]},
            {"assigned_agent_id": None, "department_id": user["department_id"]},
        ]
    return tenant


def ticket(db, user, public_id):
    row = db.tickets.find_one({**scope(user), "public_id": public_id})
    if not row:
        fail(404, "ticket_missing", "Ticket not found.")
    return row


def event(db, row, actor_id, action, **fields):
    db.events.insert_one({"ticket_id": row["_id"], "actor_id": actor_id,
                          "action": action, "created_at": now(), **fields})


def notify(db, user_ids, row, kind, *, tenant_scoped=False):
    for user_id in set(user_ids):
        if user_id:
            db.notifications.insert_one({"user_id": user_id, "ticket_id": row["_id"],
                                         "type": kind, "read_at": None, "created_at": now(),
                                         "organization_id": row.get("organization_id") if tenant_scoped else None})


def admins(db, organization_id=None):
    query = {"active": True, "role": "CENTRAL_ADMIN" if organization_id is None else "ORG_ADMIN"}
    if organization_id is not None:
        query["organization_id"] = organization_id
    return [u["_id"] for u in db.users.find(query, {"_id": 1})]


def create_ticket(db, user, data, selected):
    timestamp = now()
    row = {"public_id": f"GRV-{secrets.token_hex(6).upper()}", "citizen_id": user["_id"],
           "subject": data.subject, "original_text": data.complaint, "reference_id": data.reference_id,
           "preferred_language": data.language, "selected_organization_id": selected,
           "organization_id": None, "department_id": None, "assigned_agent_id": None,
           "status": "RECEIVED", "analysis_status": "PENDING", "analysis_requested": True,
           "escalation_status": "NONE", "version": 0, "created_at": timestamp, "updated_at": timestamp,
           "human_override_fields": []}
    row["_id"] = db.tickets.insert_one(row).inserted_id
    enqueue(db, row)
    event(db, row, user["_id"], "RECEIVED")
    return row


def enqueue(db, row, stamp=None):
    db.jobs.update_one({"ticket_id": row["_id"]}, {"$setOnInsert": {
        "state": "QUEUED", "attempts": 0, "next_run_at": stamp or now(), "lease_until": None,
        "idempotency_key": f"analysis:{row['_id']}"}}, upsert=True)


def change(db, user, row, version, fields, action, *, reason=None, constraints=None):
    updated = db.tickets.find_one_and_update(
        {**scope(user), "_id": row["_id"], "version": version, **(constraints or {})},
        {"$set": {**fields, "updated_at": now()}, "$inc": {"version": 1}},
        return_document=ReturnDocument.AFTER)
    if not updated:
        fail(409, "ticket_changed", "Refresh the ticket and try again.")
    event(db, row, user["_id"], action, before={k: row.get(k) for k in fields},
          after=fields, reason=reason)
    return updated


def approved(db, org_id):
    org = db.organizations.find_one({"_id": org_id, "status": "APPROVED"})
    if not org:
        fail(422, "invalid_organization", "Choose an approved organization.")
    return org


def department_for(db, org, category):
    if category not in categories(org["sector"]):
        fail(422, "invalid_category", "Category does not belong to this sector.")
    rule = db.routing_rules.find_one({"organization_id": org["_id"], "category": category, "active": True})
    department = rule and db.departments.find_one({"_id": rule["department_id"],
                                                   "organization_id": org["_id"], "active": True})
    if not department:
        fail(409, "routing_rule_missing", "Set an active routing rule for this category.")
    return department["_id"]


def route(db, user, row, version, org, category, priority, reason):
    if row["status"] in TERMINAL:
        fail(409, "invalid_transition", "Reopen the ticket before routing.")
    department_id = department_for(db, org, category)
    previous = row["organization_id"]
    fields = {"organization_id": org["_id"], "department_id": department_id,
              "sector": org["sector"], "primary_category": category, "priority": priority,
              "status": "OPEN", "assigned_agent_id": None,
              "due_at": now() + timedelta(hours=org["sla_hours"][priority]),
              "human_override_fields": sorted(set(row["human_override_fields"]) | {"primary_category", "priority"})}
    updated = change(db, user, row, version, fields, "TRANSFERRED" if previous and previous != org["_id"]
                     else "ROUTED", reason=reason)
    notify(db, [row["citizen_id"]], updated, "ROUTED")
    notify(db, admins(db, org["_id"]), updated, "NEW_TICKET", tenant_scoped=True)
    if previous and previous != org["_id"]:
        for uid in admins(db, previous):
            db.notifications.insert_one({"user_id": uid, "type": "TICKET_TRANSFERRED_AWAY",
                                         "created_at": now(), "read_at": None})
    return updated


def can_work(user, row):
    if user["role"] == "AGENT" and row.get("assigned_agent_id") != user["_id"]:
        fail(409, "claim_required", "Claim the ticket first.")
