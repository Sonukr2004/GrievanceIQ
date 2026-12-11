# Architecture and implementation checklist

1. Create MongoDB indexes, seed the five simulated organizations, and implement authentication and tenant-scoped queries.
2. Deliver receipt, central routing, atomic claim, conversation, resolution, transfers, escalation, notifications, and audit.
3. Run analysis in a separately leased MongoDB worker. Persist original text before analysis and surface model failures in central review.
4. Pin source revisions, map and redact training data, build one split, train and compare classifiers, export calibrated CPU artifacts.
5. Connect the role dashboards, administration screens, and metrics to the REST API.
6. Verify cross-tenant and concurrency cases, build the frontend, and document runtime and model limitations.

```mermaid
flowchart LR
  Browser --> API["FastAPI"]
  API --> DB["MongoDB"]
  Worker["NLP worker"] --> DB
  Worker --> Models["Local models"]
  Training["Training scripts"] --> Models
```

| Folder | Responsibility |
|---|---|
| backend/app | API, authorization, persistence, analysis worker |
| frontend/src | Role dashboards and complaint workflow |
| ml | Data preparation, training, and evaluation |
| scripts | Setup and demo seeding |
| tests | API integration and browser workflow |
| docs | Requirements, architecture, API, evidence and limitations |
