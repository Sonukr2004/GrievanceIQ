# REST API

All routes use /api/v1. Interactive documentation and request schemas are available at /docs and /openapi.json on the API server.

| Capability | Endpoints |
|---|---|
| Identity | POST auth/register, auth/login, auth/refresh, auth/logout. GET and PATCH auth/me |
| Complaint submission | GET organizations/public. POST tickets |
| Scoped tickets | GET tickets and tickets/{public_id}. Filter by q/status and use limit/offset |
| Routing | POST tickets/{id}/confirm-organization, route, assign, move-department, claim |
| Conversation and workflow | POST tickets/{id}/messages, notes, translate-reply, escalate, reopen. PATCH status, classification, escalate |
| Timeline and recovery | GET tickets/{id}/events. POST tickets/{id}/retry-analysis |
| Central workspace | GET central/review, escalations, analytics, audit, model-metrics. GET/POST/PATCH central/organizations and org-admins |
| Organization workspace | GET org/analytics and escalations. GET/POST/PATCH org/departments, agents and routing-rules |
| Notifications | GET notifications. PATCH notifications/{id}/read |
| Health | GET health/live and health/ready |

Bearer access tokens expire in 15 minutes and reference a revocable refresh session. Refresh and logout require the session cookie and X-CSRF-Token. The browser keeps access tokens in memory and the CSRF value in session storage. Set COOKIE_SECURE=true behind HTTPS.

Ticket state writes use a version precondition. A stale version returns 409. Reads outside the caller's data scope return 404, staff operations outside the caller's role return 403, malformed fields return 422. Errors include code, message and details.

MongoDB collections and indexes are created by backend/app/db.py. Organization, department, route, and account seed values are in scripts/seed_demo.py and backend/app/taxonomy.py. The worker polls the persisted jobs collection, reconciles missing jobs for persisted receipts, leases jobs with a unique token, and retries transient analysis failures up to three attempts. Ticket changes and audit records are separate MongoDB writes in this standalone deployment. A crash between these writes can leave an audit or notification gap.
