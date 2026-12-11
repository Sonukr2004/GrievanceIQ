import os
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from uuid import uuid4

import mongomock
import pytest
from fastapi.testclient import TestClient
from pymongo import MongoClient

from backend.app.db import now
from backend.app.main import create_app
from backend.app.nlp import chunks, identify, normalize
from backend.app.worker import run_once, overdue
from scripts.seed_demo import seed

PASSWORD = "Testing-demo-2026!"
API = "/api/v1"


@pytest.fixture
def system(monkeypatch):
    monkeypatch.setenv("JWT_SECRET", "integration-only-secret-at-least-32-characters")
    mongo_uri = os.getenv("TEST_MONGODB_URI")
    client_db = MongoClient(mongo_uri, tz_aware=True) if mongo_uri else mongomock.MongoClient(tz_aware=True)
    db = client_db["grv_test_" + uuid4().hex]
    orgs = seed(db, PASSWORD)
    with TestClient(create_app(db)) as client:
        yield client, db, orgs
    client_db.drop_database(db.name)


def sign_in(client, account):
    response = client.post(API + "/auth/login", json={"email": account + "@example.com", "password": PASSWORD})
    assert response.status_code == 200, response.text
    return {"Authorization": "Bearer " + response.json()["access_token"], "X-CSRF-Token": response.json()["csrf"]}


def submit(client, headers, complaint="My ShopKart package arrived damaged and I need help.", **kwargs):
    response = client.post(API + "/tickets", headers=headers,
                           json={"subject": "Package problem", "complaint": complaint, **kwargs})
    assert response.status_code == 201, response.text
    return API + "/tickets/" + response.json()["public_id"]


def view(client, path, headers):
    response = client.get(path, headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


def route(client, path, central, organization, category="DAMAGED_PRODUCT"):
    version = view(client, path, central)["version"]
    response = client.post(path + "/route", headers=central, json={
        "organization_id": str(organization["_id"]), "category": category, "priority": "high",
        "reason": "Confirmed by the simulated central reviewer.", "version": version})
    assert response.status_code == 200, response.text
    return response.json()


def unavailable(db, row):
    return {"analysis_status": "FAILED", "review_reasons": ["model_unavailable"]}


def test_citizen_to_resolution_and_transfer(system):
    client, db, orgs = system
    citizen = sign_in(client, "citizen")
    other = sign_in(client, "citizen2")
    central = sign_in(client, "central")
    org_admin = sign_in(client, "shopkart.admin")
    agent = sign_in(client, "shopkart.agent")
    foreign_agent = sign_in(client, "connecttel.agent")
    foreign_admin = sign_in(client, "connecttel.admin")
    path = submit(client, citizen)
    assert client.get(path, headers=other).status_code == 404
    assert client.get(path, headers=org_admin).status_code == 404
    assert run_once(db, unavailable)
    assert view(client, path, citizen)["status"] == "CENTRAL_REVIEW"
    opened = route(client, path, central, orgs["shopkart"])
    assert client.get(path, headers=foreign_agent).status_code == 404
    assert client.get(path, headers=foreign_admin).status_code == 404
    assert view(client, API + "/org/analytics", org_admin)["total"] == 1
    assert view(client, API + "/org/analytics", foreign_admin)["total"] == 0
    assert client.patch(path + "/status", headers=citizen, json={
        "version": opened["version"], "status": "RESOLVED"}).status_code == 409
    with ThreadPoolExecutor(max_workers=2) as pool:
        statuses = list(pool.map(lambda _: client.post(path + "/claim", headers=agent,
                            json={"version": opened["version"]}).status_code, range(2)))
    assert sorted(statuses) == [200, 409]
    assert client.post(path + "/notes", headers=agent, json={"body": "ShopKart internal review"}).status_code == 201
    assert client.post(path + "/messages", headers=agent, json={"body": "We reviewed your package."}).status_code == 201
    assert [m["original_body"] for m in view(client, path, citizen)["messages"]] == ["We reviewed your package."]
    version = view(client, path, agent)["version"]
    response = client.patch(path + "/status", headers=agent, json={"version": version, "status": "RESOLVED"})
    assert response.status_code == 200
    version = response.json()["version"]
    closed = client.patch(path + "/status", headers=citizen, json={"version": version, "status": "CLOSED"})
    assert closed.status_code == 200
    assert client.post(path + "/reopen", headers=central, json={
        "version": closed.json()["version"], "reason": "Transfer following a central review."}).status_code == 200
    route(client, path, central, orgs["connecttel"], "INTERNET_OUTAGE")
    assert client.get(path, headers=org_admin).status_code == 404
    assert client.get(path, headers=agent).status_code == 404
    assert len(view(client, path, foreign_admin)["messages"]) == 1
    assert len(view(client, path, central)["messages"]) == 2
    assert view(client, API + "/tickets?q=Package", org_admin)["total"] == 0
    assert all(item.get("public_id") is None for item in view(client, API + "/notifications", org_admin)["items"])
    audit = view(client, API + "/central/audit", central)["items"]
    assert any(e["action"] == "TRANSFERRED" for e in audit)


def test_department_scope_and_retry_preserve_human_correction(system):
    client, db, orgs = system
    citizen, central, agent = [sign_in(client, name) for name in ("citizen", "central", "shopkart.agent")]
    path = submit(client, citizen)
    row = route(client, path, central, orgs["shopkart"], "MISSING_ORDER")
    assert client.get(path, headers=agent).status_code == 404
    assert client.post(path + "/claim", headers=agent, json={"version": row["version"]}).status_code == 404

    def analysis(db, ticket):
        return {"analysis_status": "SUCCEEDED", "review_reasons": [], "primary_category": "REFUND_DELAY",
                "priority": "low", "sector": "banking"}

    assert run_once(db, analysis)
    updated = view(client, path, central)
    assert updated["primary_category"] == "MISSING_ORDER"
    assert updated["priority"] == "high"
    assert updated["sector"] == "ecommerce"
    assert client.post(path + "/retry-analysis", headers=central).status_code == 200
    assert client.post(path + "/retry-analysis", headers=central).status_code == 200
    assert db.jobs.count_documents({}) == 1


def test_durable_receipt_leases_sla_and_escalation(system):
    client, db, orgs = system
    citizen, central = [sign_in(client, name) for name in ("citizen", "central")]
    path = submit(client, citizen, "ನನಗೆ ಮೂರು ದಿನಗಳಿಂದ ಇಂಟರ್ನೆಟ್ ಸೇವೆ ಸಿಗುತ್ತಿಲ್ಲ.", language="kn")
    row = view(client, path, citizen)
    timestamp = now()
    db.jobs.delete_many({})
    assert view(client, path, citizen)["analysis_status"] == "PENDING"
    for minutes in (0, 2, 5):
        assert run_once(db, unavailable, clock=lambda: timestamp + timedelta(minutes=minutes))
    assert db.jobs.find_one()["attempts"] == 3
    assert not run_once(db, unavailable, clock=lambda: timestamp + timedelta(minutes=15))
    failed = view(client, path, citizen)
    assert failed["original_text"] == row["original_text"]
    assert failed["analysis_status"] == "FAILED"
    opened = route(client, path, central, orgs["connecttel"], "INTERNET_OUTAGE")
    overdue(db, clock=lambda: timestamp + timedelta(days=2))
    assert view(client, path, citizen)["escalation_status"] == "OVERDUE"
    overdue(db, clock=lambda: timestamp + timedelta(days=3))
    assert db.events.count_documents({"action": "OVERDUE"}) == 1
    assert client.post(path + "/escalate", headers=citizen, json={
        "reason": "Still waiting", "version": opened["version"]}).status_code == 409


def test_security_and_validation(system):
    client, db, _ = system
    citizen = sign_in(client, "citizen")
    assert client.post(API + "/auth/register", json={"email": "evil@example.com", "name": "Applicant",
        "password": PASSWORD, "role": "CENTRAL_ADMIN"}).status_code == 422
    assert client.get(API + "/central/analytics", headers=citizen).status_code == 403
    assert client.post(API + "/tickets", headers={**citizen, "Origin": "https://untrusted.example"},
                       json={}).status_code == 403
    assert client.post(API + "/auth/refresh").status_code == 401
    rotated = client.post(API + "/auth/refresh", headers=citizen)
    assert rotated.status_code == 200
    assert client.get(API + "/auth/me", headers=citizen).status_code == 401
    active = {"Authorization": "Bearer " + rotated.json()["access_token"], "X-CSRF-Token": rotated.json()["csrf"]}
    assert client.post(API + "/auth/logout", headers=active).status_code == 200
    assert client.get(API + "/auth/me", headers=active).status_code == 401
    assert db.users.count_documents({"role": "CENTRAL_ADMIN"}) == 1


def test_linking_unknown_multiple_and_unicode(system):
    _, db, _ = system
    orgs = list(db.organizations.find())
    assert [x["name"] for x in identify(["shop kart is late"], orgs)] == ["ShopKart"]
    assert {x["name"] for x in identify(["ShopKart and QuickBuy"], orgs)} == {"ShopKart", "QuickBuy"}
    assert identify(["UnknownStore failed me"], orgs) == []
    assert [x["name"] for x in identify(["ಕನೆಕ್ಟ್‌ಟೆಲ್ ಸೇವೆ ಸಿಗುತ್ತಿಲ್ಲ"], orgs)] == ["ConnectTel"]
    assert normalize("e\u0301\n   ₹50") == "é ₹50"
    text = " ".join(["word"] * 500)
    assert " ".join(chunks(text)) == text


def test_svm_real_artifacts():
    from backend.app.nlp import predict
    category, score, threshold = predict("A transaction I never authorized was debited from my bank account.", "banking")
    assert category == "UNAUTHORIZED_TRANSACTION"
    assert 0 <= score <= 1 and threshold > 0


def test_stale_job_reclaims_and_honors_confirmed_destination(system):
    client, db, orgs = system
    citizen = sign_in(client, "citizen")
    organization_id = orgs["shopkart"]["_id"]
    path = submit(client, citizen, organization_id=str(organization_id), language="en")
    stamp = now()
    db.jobs.update_one({}, {"$set": {"state": "RUNNING", "attempts": 1, "token": "dead-lease",
                                     "lease_until": stamp - timedelta(minutes=1)}})

    def confirmed(db, row):
        return {"analysis_status": "SUCCEEDED", "review_reasons": [], "primary_category": "DAMAGED_PRODUCT",
                "priority": "medium", "sector": "ecommerce"}

    assert run_once(db, confirmed, clock=lambda: stamp)
    result = view(client, path, citizen)
    assert result["status"] == "OPEN"
    assert result["organization_id"] == str(organization_id)
    assert db.jobs.find_one()["attempts"] == 2
    assert db.jobs.find_one()["state"] == "DONE"
    assert not run_once(db, confirmed, clock=lambda: stamp)
    assert db.events.count_documents({"action": "ANALYZED"}) == 1


def test_org_internal_move_requires_same_tenant(system):
    client, db, orgs = system
    citizen, central, org_admin, agent = [sign_in(client, name) for name in
        ("citizen", "central", "shopkart.admin", "shopkart.agent")]
    path = submit(client, citizen)
    row = route(client, path, central, orgs["shopkart"])
    foreign = db.departments.find_one({"organization_id": orgs["connecttel"]["_id"]})
    other = db.departments.find_one({"organization_id": orgs["shopkart"]["_id"], "code": "logistics"})
    def move(department):
        return client.post(path + "/move-department", headers=org_admin, json={
            "department_id": str(department["_id"]), "version": row["version"], "reason": "Internal reassignment"})
    assert move(foreign).status_code == 422
    assert move(other).status_code == 200
    assert client.get(path, headers=agent).status_code == 404


@pytest.mark.skipif(os.getenv("RUN_REAL_NLP") != "1", reason="requires downloaded pretrained NLP models")
def test_real_multilingual_worker_pipeline(system, monkeypatch):
    backend = os.getenv("TRANSLATION_MODEL", "nllb-ct2")
    monkeypatch.setenv("NLP_MODE", "real")
    monkeypatch.setenv("NLP_NORMALIZE", "false")
    monkeypatch.setenv("TRANSLATION_MODEL", backend)
    client, db, _ = system
    citizen = sign_in(client, "citizen")
    original = "ConnectTel ಇಂಟರ್ನೆಟ್ ಮೂರು ದಿನಗಳಿಂದ ಕೆಲಸ ಮಾಡುತ್ತಿಲ್ಲ. ನನ್ನ ದೂರು ಸಂಖ್ಯೆ NET-451."
    path = submit(client, citizen, original)
    assert run_once(db)
    result = view(client, path, citizen)
    assert result["original_text"] == original
    assert result["detected_language"] == "kn"
    assert "internet" in result["raw_translation"].lower()
    assert result["model_metadata"]["translation"]["runtime"] == {
        "nllb-onnx": "onnx-int8", "nllb-ct2": "ctranslate2-int8",
    }[backend]
    assert "ConnectTel" in [candidate["name"] for candidate in result["organization_candidates"]]
    assert result["status"] == "CENTRAL_REVIEW"
    central = sign_in(client, "central")
    body = "We received your request."
    preview = client.post(path + "/translate-reply", headers=central,
                          json={"body": body, "language": "kn"})
    assert preview.status_code == 200, preview.text
    translated = preview.json()["translated_body"]
    assert any("\u0c80" <= character <= "\u0cff" for character in translated)
    reply = client.post(path + "/messages", headers=central,
                        json={"body": body, "preview_id": preview.json()["preview_id"]})
    assert reply.status_code == 201
    assert view(client, path, citizen)["messages"][-1]["translated_body"] == translated
