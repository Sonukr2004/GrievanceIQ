import argparse
import os

from backend.app.db import database, indexes, now
from backend.app.security import passwords
from backend.app.registry import seed_departments

ORGS = [
    ("shopkart", "ShopKart", "ecommerce", ["shop kart", "शॉपकार्ट", "ಶಾಪ್‌ಕಾರ್ಟ್"]),
    ("quickbuy", "QuickBuy", "ecommerce", ["quick buy", "क्विकबाय"]),
    ("novabank", "NovaBank", "banking", ["nova bank", "नोवा बैंक"]),
    ("connecttel", "ConnectTel", "telecom", ["connect tel", "कनेक्टटेल", "ಕನೆಕ್ಟ್‌ಟೆಲ್",
                                           "கனெக்ட்டெல்", "కనెక్ట్‌టెల్"]),
    ("citypower", "CityPower", "utilities", ["city power", "सिटी पावर"]),
]


def seed(db, password, central_email="central@example.com", central_password=None):
    indexes(db)
    orgs = {}
    for code, name, sector, aliases in ORGS:
        row = db.organizations.find_one_and_update({"code": code}, {"$setOnInsert": {
            "name": name, "sector": sector, "status": "APPROVED", "aliases": aliases,
            "sla_hours": {"high": 24, "medium": 72, "low": 120}, "created_at": now()}},
            upsert=True, return_document=True)
        seed_departments(db, row)
        orgs[code] = row
    users = [("citizen@example.com", "Demo Citizen", "CITIZEN", None, None),
             ("citizen2@example.com", "Second Citizen", "CITIZEN", None, None),
             (central_email, "Central Reviewer", "CENTRAL_ADMIN", None, None)]
    for code in ("shopkart", "connecttel"):
        org_id = orgs[code]["_id"]
        main_category = "DAMAGED_PRODUCT" if code == "shopkart" else "INTERNET_OUTAGE"
        dept = db.routing_rules.find_one({"organization_id": org_id, "category": main_category})["department_id"]
        users += [(f"{code}.admin@example.com", f"{code} Admin", "ORG_ADMIN", org_id, None),
                  (f"{code}.agent@example.com", f"{code} Agent", "AGENT", org_id, dept)]

    shopkart_id = orgs["shopkart"]["_id"]
    department_agents = (
        ("shopkart.logistics.agent@example.com", "ShopKart Logistics Agent", "logistics"),
        ("shopkart.payments.agent@example.com", "ShopKart Payments Agent", "payments"),
        ("shopkart.general.agent@example.com", "ShopKart General Support Agent", "general-support"),
    )
    for email, name, department_code in department_agents:
        department = db.departments.find_one({"organization_id": shopkart_id, "code": department_code})
        users.append((email, name, "AGENT", shopkart_id, department["_id"] if department else None))
    encoded = passwords.hash(password)
    for email, name, role, org_id, dept in users:
        db.users.update_one({"email": email.lower()}, {"$setOnInsert": {
            "name": name, "password_hash": passwords.hash(central_password) if role == "CENTRAL_ADMIN"
            and central_password else encoded, "role": role, "organization_id": org_id,
            "department_id": dept, "active": True, "preferred_language": "auto", "created_at": now()}}, upsert=True)
    return orgs


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--demo-password", default=os.getenv("DEMO_PASSWORD"))
    args = parser.parse_args()
    if not args.demo_password or len(args.demo_password) < 12:
        parser.error("set DEMO_PASSWORD to at least 12 characters")
    seed(database(), args.demo_password, os.getenv("CENTRAL_ADMIN_EMAIL") or "central@example.com",
         os.getenv("CENTRAL_ADMIN_PASSWORD") or None)
    print("Created missing demo organizations and users.")
