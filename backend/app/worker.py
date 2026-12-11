import logging
import secrets
import time
from datetime import timedelta

from pymongo import ReturnDocument
from pymongo.errors import PyMongoError

from .db import database, indexes, now
from .nlp import analyze
from .tickets import TERMINAL, admins, enqueue, event, notify

LOG = logging.getLogger(__name__)
LEASE = timedelta(minutes=12)
MAX_ATTEMPTS = 3


def overdue(db, clock=now):
    stamp = clock()
    query = {"organization_id": {"$ne": None}, "due_at": {"$lt": stamp}, "status": {"$nin": list(TERMINAL)},
             "escalation_status": "NONE"}
    for row in db.tickets.find(query):
        updated = db.tickets.find_one_and_update({**query, "_id": row["_id"], "version": row["version"]},
            {"$set": {"escalation_status": "OVERDUE", "updated_at": stamp}, "$inc": {"version": 1}},
            return_document=ReturnDocument.AFTER)
        if updated:
            event(db, updated, None, "OVERDUE")
            notify(db, admins(db), updated, "SLA_OVERDUE")
            notify(db, admins(db, row["organization_id"]), updated, "SLA_OVERDUE", tenant_scoped=True)


def recover(db, stamp):
    for row in db.tickets.find({"analysis_requested": True}):
        enqueue(db, row, stamp)
    for job in db.jobs.find({"state": "RUNNING", "lease_until": {"$lte": stamp},
                             "attempts": {"$gte": MAX_ATTEMPTS}}):
        matched = db.jobs.update_one({"_id": job["_id"], "state": "RUNNING", "token": job["token"]},
                                     {"$set": {"state": "FAILED", "last_error": "lease_exhausted"}})
        if matched.modified_count:
            db.tickets.update_one({"_id": job["ticket_id"], "analysis_status": {"$in": ["PENDING", "RUNNING"]}},
                                 {"$set": {"analysis_requested": False, "analysis_status": "FAILED",
                                           "review_reasons": ["worker_lease_exhausted"]}})
            db.tickets.update_one({"_id": job["ticket_id"], "status": "RECEIVED"},
                                  {"$set": {"status": "CENTRAL_REVIEW"}, "$inc": {"version": 1}})


def run_once(db, analyzer=analyze, clock=now):
    stamp = clock()
    recover(db, stamp)
    token = secrets.token_hex(16)
    job = db.jobs.find_one_and_update({
        "attempts": {"$lt": MAX_ATTEMPTS}, "$or": [
            {"state": "QUEUED", "next_run_at": {"$lte": stamp}},
            {"state": "RUNNING", "lease_until": {"$lte": stamp}}]},
        {"$set": {"state": "RUNNING", "lease_until": stamp + LEASE, "token": token}, "$inc": {"attempts": 1}},
        sort=[("next_run_at", 1)], return_document=ReturnDocument.AFTER)
    if not job:
        return False
    row = db.tickets.find_one_and_update({"_id": job["ticket_id"]},
        {"$set": {"analysis_token": token, "analysis_status": "RUNNING"}}, return_document=ReturnDocument.AFTER)
    ownership = {"_id": job["_id"], "token": token, "state": "RUNNING"}
    if not row:
        db.jobs.update_one(ownership, {"$set": {"state": "FAILED", "last_error": "ticket_missing"}})
        return True
    try:
        fields = analyzer(db, row)
    except Exception as exc:
        LOG.warning("Analysis raised %s", type(exc).__name__)
        fields = {"analysis_status": "FAILED", "review_reasons": ["analysis_error"]}
    failed = fields["analysis_status"] == "FAILED"
    retry = failed and job["attempts"] < MAX_ATTEMPTS and fields["review_reasons"] != ["manual_mode"]
    if not db.jobs.find_one({**ownership, "lease_until": {"$gt": clock()}}):
        return True
    for _ in range(8):
        current = db.tickets.find_one({"_id": row["_id"], "analysis_token": token})
        if not current:
            return True
        update = {k: v for k, v in fields.items() if k not in current["human_override_fields"]}
        if "primary_category" in current["human_override_fields"]:
            update.pop("secondary_categories", None)
        update.update(analysis_requested=False, updated_at=clock())
        if retry:
            update["analysis_status"] = "PENDING"
        if current["status"] == "RECEIVED" or (
            current["status"] == "CENTRAL_REVIEW" and not current["human_override_fields"]
        ):
            update["status"] = "CENTRAL_REVIEW"
            if fields["analysis_status"] == "SUCCEEDED" and current.get("selected_organization_id"):
                from .tickets import department_for
                org = db.organizations.find_one({"_id": current["selected_organization_id"], "status": "APPROVED"})
                try:
                    department = department_for(db, org, update["primary_category"]) if org else None
                except Exception:
                    department = None
                if department:
                    update.update(status="OPEN", organization_id=org["_id"], department_id=department,
                                  due_at=clock() + timedelta(hours=org["sla_hours"][update["priority"]]))
                else:
                    update.update(analysis_status="NEEDS_REVIEW", review_reasons=["routing_rule_missing"])
        if current["organization_id"]:
            update.pop("sector", None)
        latest = db.tickets.find_one_and_update(
            {"_id": row["_id"], "version": current["version"], "analysis_token": token},
            {"$set": update, "$inc": {"version": 1}}, return_document=ReturnDocument.AFTER)
        if latest:
            event(db, latest, None, "ANALYZED", after={"analysis_status": latest["analysis_status"]})
            if latest["status"] == "OPEN" and current["organization_id"] is None:
                notify(db, admins(db, latest["organization_id"]), latest, "NEW_TICKET", tenant_scoped=True)
            if not retry:
                notify(db, [latest["citizen_id"]], latest, "ANALYSIS_FINISHED")
            break
    else:
        return True
    db.jobs.update_one(ownership, {"$set": {
        "state": "QUEUED" if retry else "FAILED" if failed else "DONE",
        "next_run_at": clock() + timedelta(seconds=30 * job["attempts"]), "lease_until": None,
        "last_error": fields["review_reasons"][0] if failed else None}})
    return True


def main():
    logging.basicConfig(level=logging.INFO)
    db = database()
    indexes(db)
    while True:
        try:
            overdue(db)
            if not run_once(db):
                time.sleep(2)
        except PyMongoError:
            LOG.warning("Database unavailable. Worker will retry.")
            time.sleep(5)


if __name__ == "__main__":
    main()
