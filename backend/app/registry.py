from fastapi import APIRouter

from . import schemas as s
from .db import now, serialize
from .dependencies import DB, User, page, profile
from .security import allow, fail, oid, passwords
from .taxonomy import TAXONOMY, categories

registry = APIRouter(prefix="/api/v1")


def seed_departments(db, org, *, reset_rules=False):
    import re
    for name, labels in {**TAXONOMY[org["sector"]], "General Support": "OTHER"}.items():
        code = re.sub(r"[^a-z0-9]+", "-", name.lower())
        department = db.departments.find_one_and_update(
            {"organization_id": org["_id"], "code": code},
            {"$setOnInsert": {"name": name, "active": True}}, upsert=True, return_document=True)
        for label in labels.split():
            update = "$set" if reset_rules else "$setOnInsert"
            db.routing_rules.update_one({"organization_id": org["_id"], "category": label},
                                        {update: {"department_id": department["_id"], "active": True}},
                                        upsert=True)


def org_fields(data):
    fields = data.model_dump()
    if set(data.sla_hours) != {"high", "medium", "low"} or any(
        h < 1 or h > 8760 for h in data.sla_hours.values()
    ):
        fail(422, "invalid_sla", "Set SLA hours from 1 to 8760 for each priority.")
    fields["aliases"] = list(dict.fromkeys(a.strip() for a in data.aliases if a.strip()))[:40]
    if any(len(a) > 100 for a in fields["aliases"]):
        fail(422, "invalid_alias", "Aliases must contain at most 100 characters.")
    return fields


@registry.get("/central/organizations")
def organizations(user: User, db: DB):
    allow(user, "CENTRAL_ADMIN")
    return page(db.organizations, {})


@registry.post("/central/organizations", status_code=201)
def add_org(data: s.Org, user: User, db: DB):
    allow(user, "CENTRAL_ADMIN")
    row = {**org_fields(data), "created_at": now()}
    row["_id"] = db.organizations.insert_one(row).inserted_id
    seed_departments(db, row)
    return serialize(row)


@registry.patch("/central/organizations/{identifier}")
def edit_org(identifier: str, data: s.Org, user: User, db: DB):
    allow(user, "CENTRAL_ADMIN")
    current = db.organizations.find_one({"_id": oid(identifier)})
    if not current:
        fail(404, "organization_missing", "Organization not found.")
    if current["sector"] != data.sector and db.tickets.count_documents({"organization_id": current["_id"]}):
        fail(409, "sector_in_use", "Transfer existing tickets before changing the sector.")
    fields = org_fields(data)
    db.organizations.update_one({"_id": current["_id"]}, {"$set": fields})
    if current["sector"] != data.sector:
        db.routing_rules.update_many({"organization_id": current["_id"]}, {"$set": {"active": False}})
        seed_departments(db, {**current, **fields}, reset_rules=True)
    return serialize({**current, **fields})


def organization(db, identifier):
    row = db.organizations.find_one({"_id": oid(identifier)})
    if not row:
        fail(422, "invalid_organization", "Organization does not exist.")
    return row


def department(db, org_id, raw):
    row = db.departments.find_one({"_id": oid(raw), "organization_id": org_id, "active": True})
    if not row:
        fail(422, "invalid_department", "Choose an active department in your organization.")
    return row


def provision(db, data, role, org_id, department_id=None):
    row = {"name": data.name, "email": data.email.lower(), "password_hash": passwords.hash(data.password),
           "role": role, "organization_id": org_id, "department_id": department_id, "active": True,
           "created_at": now(), "preferred_language": "auto"}
    row["_id"] = db.users.insert_one(row).inserted_id
    return profile(row)


@registry.get("/central/org-admins")
def org_admins(user: User, db: DB):
    allow(user, "CENTRAL_ADMIN")
    return page(db.users, {"role": "ORG_ADMIN"}, projection={"password_hash": 0})


@registry.post("/central/org-admins", status_code=201)
def add_org_admin(data: s.Staff, user: User, db: DB):
    allow(user, "CENTRAL_ADMIN")
    org = organization(db, data.organization_id)
    return provision(db, data, "ORG_ADMIN", org["_id"])


def update_staff(db, filt, data, org_id=None):
    fields = {"active": data.active}
    if data.department_id:
        if not org_id:
            fail(422, "invalid_department", "Organization administrators do not belong to a department.")
        fields["department_id"] = department(db, org_id, data.department_id)["_id"]
    row = db.users.find_one_and_update(filt, {"$set": fields}, return_document=True)
    if not row:
        fail(404, "staff_missing", "Staff member not found.")
    if not row["active"]:
        db.sessions.delete_many({"user_id": row["_id"]})
    return profile(row)


@registry.patch("/central/org-admins/{identifier}")
def edit_org_admin(identifier: str, data: s.StaffUpdate, user: User, db: DB):
    allow(user, "CENTRAL_ADMIN")
    return update_staff(db, {"_id": oid(identifier), "role": "ORG_ADMIN"}, data)


@registry.get("/org/departments")
def departments(user: User, db: DB):
    allow(user, "ORG_ADMIN")
    return page(db.departments, {"organization_id": user["organization_id"]})


@registry.post("/org/departments", status_code=201)
def add_department(data: s.Department, user: User, db: DB):
    allow(user, "ORG_ADMIN")
    row = {**data.model_dump(), "organization_id": user["organization_id"]}
    row["_id"] = db.departments.insert_one(row).inserted_id
    return serialize(row)


@registry.patch("/org/departments/{identifier}")
def edit_department(identifier: str, data: s.Department, user: User, db: DB):
    allow(user, "ORG_ADMIN")
    row = db.departments.find_one_and_update({"_id": oid(identifier), "organization_id": user["organization_id"]},
        {"$set": data.model_dump()}, return_document=True)
    if not row:
        fail(404, "department_missing", "Department not found.")
    return serialize(row)


@registry.get("/org/agents")
def agents(user: User, db: DB):
    allow(user, "ORG_ADMIN")
    return page(db.users, {"organization_id": user["organization_id"], "role": "AGENT"},
                projection={"password_hash": 0})


@registry.post("/org/agents", status_code=201)
def add_agent(data: s.Staff, user: User, db: DB):
    allow(user, "ORG_ADMIN")
    org_id = user["organization_id"]
    return provision(db, data, "AGENT", org_id, department(db, org_id, data.department_id)["_id"])


@registry.patch("/org/agents/{identifier}")
def edit_agent(identifier: str, data: s.StaffUpdate, user: User, db: DB):
    allow(user, "ORG_ADMIN")
    return update_staff(db, {"_id": oid(identifier), "organization_id": user["organization_id"],
                             "role": "AGENT"}, data, user["organization_id"])


@registry.get("/org/routing-rules")
def rules(user: User, db: DB):
    allow(user, "ORG_ADMIN")
    return page(db.routing_rules, {"organization_id": user["organization_id"]})


def rule_fields(db, user, data):
    org_id = user["organization_id"]
    org = db.organizations.find_one({"_id": org_id})
    if data.category not in categories(org["sector"]):
        fail(422, "invalid_category", "Use a category from your organization's sector.")
    return {"category": data.category, "department_id": department(db, org_id, data.department_id)["_id"],
            "active": data.active}


@registry.post("/org/routing-rules", status_code=201)
def add_rule(data: s.Rule, user: User, db: DB):
    allow(user, "ORG_ADMIN")
    row = {**rule_fields(db, user, data), "organization_id": user["organization_id"]}
    row["_id"] = db.routing_rules.insert_one(row).inserted_id
    return serialize(row)


@registry.patch("/org/routing-rules/{identifier}")
def edit_rule(identifier: str, data: s.Rule, user: User, db: DB):
    allow(user, "ORG_ADMIN")
    row = db.routing_rules.find_one_and_update({"_id": oid(identifier), "organization_id": user["organization_id"]},
        {"$set": rule_fields(db, user, data)}, return_document=True)
    if not row:
        fail(404, "rule_missing", "Routing rule not found.")
    return serialize(row)
