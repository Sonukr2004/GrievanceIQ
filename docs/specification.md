# GrievanceIQ — Master implementation specification
Version 2.0 | Centralized multi-organization consumer grievance platform | Academic prototype

## 1. Mission and boundaries
Build a working full-stack platform inspired by India's National Consumer Helpline, not affiliated with it. A fictional Central Consumer Grievance Authority operates the platform. Citizens submit complaints against participating organizations in their preferred language. NLP translates into standard English, identifies the organization and sector, extracts multiple issues, estimates urgency and recommends a department. Organization staff resolve tickets; central staff oversee routing and escalation. No actual complaint is filed with Flipkart, Amazon, banks, government or other external entities. Use fictional organizations by default; any real brand examples must be clearly marked simulated. No official logos, real payment processing or paid LLM APIs. Preserve original text and label AI suggestions.

## 2. Coding agent mandate
Read this entire specification before implementation. Build actual working code, not a UI mockup. Work in milestones, run tests, maintain README and progress log. Never fabricate predictions, training results, dataset availability or test success. Distinguish real inference, rules and demo fixtures. If model access fails, retain manual triage and report the incomplete requirement. Use Python 3.11, CPU-compatible inference and optional Colab training. Do not commit secrets, private data or large weights.

## 3. Roles and tenancy
- CITIZEN: public registration, own complaints, public replies, status, resolution confirmation, reopening and escalation request.
- CENTRAL_ADMIN: approve/suspend organizations, manage sector taxonomy and global routing, review ambiguous complaints, transfer with reason, monitor all grievances and escalations. Access audited.
- ORG_ADMIN: manage departments and agents within own organization; view own organization tickets only, assign and reassign internally, view analytics, respond to escalations.
- AGENT: view assigned/eligible department tickets within own organization; claim, correct NLP fields, reply, add private notes, resolve. Cannot change organization.
Public signup always CITIZEN. Central admin provisions organization admins; organization admins provision agents. Every staff query must enforce organization scope server-side; department scope for agents. Never trust organization ID supplied by browser. Central review queue is inaccessible to organization staff until routing confirmed.

## 4. Participating organizations and taxonomy
Seed fictional organizations: ShopKart and QuickBuy (e-commerce), NovaBank (banking), ConnectTel (telecom), CityPower (utilities). Each has aliases, sector, active/approved status, departments and SLA settings. Example routing taxonomy:
| Sector | Issue codes | Department |
|---|---|---|
| E-commerce | DAMAGED_PRODUCT, WRONG_PRODUCT, REFUND_DELAY, RETURN_REQUEST | Returns & Refunds |
| E-commerce | DELIVERY_DELAY, MISSING_ORDER | Logistics |
| E-commerce | PAYMENT_FAILURE, DUPLICATE_CHARGE | Payments |
| Banking | FAILED_TRANSFER, UNAUTHORIZED_TRANSACTION, ATM_FAILURE | Transaction Support |
| Banking | ACCOUNT_ACCESS, CARD_ISSUE | Account & Card Support |
| Telecom | NETWORK_ISSUE, INTERNET_OUTAGE | Technical Support |
| Telecom | RECHARGE_FAILURE, BILLING_ISSUE | Billing |
| Utilities | POWER_OUTAGE, SERVICE_INTERRUPTION | Service Operations |
| Utilities | BILLING_ISSUE | Billing |
| All | OTHER | General Support |
Routing rules keyed by organization and category, not category alone. Primary issue drives initial assignment; secondary issues visible and optionally referred internally. Never silently assign an unregistered organization.

## 5. End-to-end workflow
1. Citizen enters subject, complaint, preferred language/auto, optional organization selection and reference ID. Warn against passwords, OTPs and card numbers. Validate complaint 10–4000 characters.
2. Persist immediately with unique public ID GRV-<random suffix>, status RECEIVED, analysis PENDING. Durable job record; HTTP 201 even when NLP unavailable.
3. Detect language, translate, normalize, identify organization candidates, sector, primary/secondary issues, sentiment, urgency and reference entities. Save scores, provenance and warnings.
4. Show suggested organization to citizen for confirmation where practical. Explicit selection conflicting with extracted organization, multiple organizations, unknown organization, low confidence or missing routing rule goes to CENTRAL_REVIEW. Never send to guessed organization. Central admin can resolve ambiguity or ask citizen for clarification.
5. Once confirmed, assign to organization and department, status OPEN. Agent claims atomically, reviews original and English, corrects fields and responds. Reply translation preview before sending.
6. Citizen sees timeline and replies; organization resolves; citizen confirms or requests reopening. Central authority monitors overdue tickets and escalation requests. No automated financial or legal action.
7. Cross-organization transfer requires central approval, reason and audit. Revoke previous organization's access immediately; do not expose prior private notes to new organization. Preserve central audit history. Notify affected users without leaking complaint content.

## 6. Ticket state machine and SLA
RECEIVED → CENTRAL_REVIEW or OPEN → IN_PROGRESS → WAITING_FOR_CITIZEN → IN_PROGRESS → RESOLVED → CLOSED. IN_PROGRESS may resolve directly. CENTRAL_REVIEW may request clarification and then OPEN. Citizen can reopen RESOLVED within configurable 7 days; central admin can reopen CLOSED with reason. Invalid transitions return 409. Escalation is separate flag/status (NONE, REQUESTED, OVERDUE, UNDER_REVIEW, CLEARED), not a substitute for ticket status. Configurable demo SLA targets: high 24h, medium 72h, low 120h; clearly not statutory deadlines. Scheduled worker marks overdue and notifies central and org admins, no automatic resolution. Store UTC timestamps and append-only audit events. Separate analysis status PENDING/RUNNING/SUCCEEDED/NEEDS_REVIEW/FAILED.

## 7. NLP implementation
### Language and translation
MVP English, Hindi, Kannada, Tamil, Telugu; Hinglish experimental but include explicit demo and tests. Use IndicLID https://github.com/ai4bharat/indiclid ; IndicXlit https://github.com/AI4Bharat/IndicXlit for romanized segments; IndicTrans2 https://huggingface.co/ai4bharat/indictrans2-indic-en-dist-200M and reverse https://huggingface.co/ai4bharat/indictrans2-en-indic-dist-200M . Verify model access and current preprocessing instructions. Preserve Unicode, normalize NFC/whitespace, chunk long inputs without silent truncation. English bypasses translation. Mixed language detection uncertain cases go to review; never claim unsupported language accuracy.
### Standard English normalization
Use FLAN-T5 https://huggingface.co/google/flan-t5-base or validated equivalent. Rewrite clearly without changing facts. Protect organization names, IDs, amounts, dates and negation; validate preservation; if failure use raw translation and flag. Store original, raw translation and normalized English separately. Never generate a response in place of complaint.
### Organization identification and sector
Combine alias dictionary (case-insensitive Unicode matching, transliterated aliases), NER and fuzzy matching with calibrated thresholds. Extract from original and translated text. Link to approved organization registry; output candidates, evidence spans and ambiguity. Explicit citizen confirmation overrides suggestions; conflict goes to review. Sector comes from registry, not hallucinated text. Evaluate entity linking precision/recall and unknown rejection. Multiple organizations require central review; do not broadcast complaint.
### Issue classification
Train TF-IDF word/character n-grams + linear SVM, BiLSTM and DistilBERT https://huggingface.co/distilbert/distilbert-base-uncased on mapped English data. Compare same held-out split. Optional XLM-RoBERTa direct multilingual comparison. Primary classifier sector-aware; secondary labels via separately validated multilabel model or clearly labeled rule suggestions. Do not infer secondary labels from single-label data without validation. Save artifacts, label map, model versions and preprocessing. Calibrate confidence on validation; initial threshold 0.65 only if calibrated, tune with data. Low confidence manual review.
### Sentiment, priority, entities and duplicates
Use verified sentiment model or fine-tune IndicSentiment; only supported labels. Train urgency separately on mapped labels; distinguish urgency from negativity. Configurable safety/unauthorized transaction rules trigger high-priority human review. Store reason and source. Regex/NER extract reference IDs, amounts, dates, products. Sentence-BERT https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2 for duplicate suggestions within same citizen/organization; never reveal another citizen's text or auto-merge. Optional BERTopic on de-identified organization-scoped data. Reply translation requires staff preview.

## 8. Datasets and reproducible training
Candidate sources; verify actual schema, revisions, license and access before use:
- https://huggingface.co/datasets/LatentAILabs/nandi-grievance-synthetic — multilingual synthetic grievance categories and urgency; primary candidate across sectors; inspect labels and map.
- https://huggingface.co/datasets/bitext/Bitext-customer-support-llm-chatbot-training-dataset — English support intents, useful e-commerce subset; includes non-complaints.
- https://huggingface.co/datasets/ai4bharat/IndicSentiment — verify exact official repository and license; sentiment data not necessarily complaints.
- https://www.consumerfinance.gov/foia-requests/foia-electronic-reading-room/cfpb-consumer-complaint-database-narratives-archive/ — optional real financial complaint evaluation; not Indian data.
Create organization alias registry manually for fictional companies, and annotated entity-linking examples including misspellings, ambiguous aliases, no organization and multiple organizations. Do not claim public datasets contain these labels unless inspected. Create mapping CSV with original label, mapped sector/category/urgency, inclusion reason. Keep source/revision/license/synthetic flag/language/group ID. Remove PII and duplicates. Group translations/paraphrases before 70/15/15 split; fit vocabulary/vectorizer/calibration only on appropriate training/validation splits. Build manually reviewed multilingual test set (target 20 per language), including code-mixed, unknown organizations, multi-issue, negation, amounts and IDs. Clearly label newly authored examples. Train baseline locally; optional Colab for neural models; export CPU artifacts. Save seed, hyperparameters, class counts and training logs. No fabricated metrics.

## 9. Evaluation
Report language accuracy by language; translation chrF/BLEU only with references plus human adequacy; normalization factual preservation; organization linking precision/recall and unknown rejection; primary macro/weighted F1, confusion matrices; secondary micro/macro F1 if annotated; urgency high-priority recall and macro F1; routing accuracy, manual review rate, CPU p50/p95 latency. Separate synthetic and human-reviewed results. Compare SVM/BiLSTM/DistilBERT on same split and optionally direct multilingual vs translation. Report actual results even below aspirational 0.80 macro F1. Model evaluation page must show not trained if no artifacts. Document limitations and error analysis.

## 10. Architecture and stack
React + TypeScript + Vite + Tailwind CSS, React Router, TanStack Query, Recharts; FastAPI + Pydantic + PyMongo; MongoDB; Python 3.11; PyTorch, Transformers, scikit-learn, pandas; pytest, Vitest, Playwright. Browser → REST API → MongoDB tickets/jobs → NLP worker → model artifacts → ticket update. Durable atomic job claim with lease, bounded retries (3), idempotent writes, stale recovery. Human overrides survive retries. Load models once, CPU default; optional MPS/CUDA after testing. Docker Compose for web/API/worker/MongoDB; native Mac startup supported. Pin compatible dependencies after testing. No paid API required.

## 11. Frontend pages
Professional responsive accessible UI; sidebar for staff, mobile citizen navigation, Unicode Indian scripts, clear demo banner. Loading/empty/error/retry states; no inert controls.
- Public landing: purpose, supported languages, how routing works, independent academic prototype disclaimer; login/register.
- Citizen dashboard: own ticket counts, recent tickets, create complaint; /citizen/new language, organization optional, subject, text, reference; /citizen/tickets/:id original and translated text, organization confirmation, status timeline, public conversation, escalation/reopen.
- Central dashboard: global totals, sectors, organizations, languages, urgency, SLA and backlog charts; /central/review candidate organizations, confidence/evidence, correction and routing; /central/organizations approve/manage registry, aliases and sector; /central/escalations; /central/tickets; /central/audit; /central/model-evaluation actual metrics.
- Organization dashboard: own ticket counts and SLA, department/category trends; /org/departments, /org/agents, /org/tickets, /org/escalations; assignment and internal routing.
- Agent queue: department-scoped filters and atomic claim; /agent/tickets/:id side-by-side original/raw/normalized English, primary/secondary issues, sentiment, urgency reason, model provenance, editable suggestions, private notes, reply translation preview, status controls.
- Notifications and profile for all roles. All charts derive from scoped database queries; demo data clearly labeled.

## 12. Database schema
ObjectId internal IDs, public ticket IDs, UTC timestamps, version for optimistic concurrency.
- organizations: id, code unique, name, aliases[], sector, status, sla_hours, created_at.
- users: id, name, email unique normalized, password_hash, role, organization_id nullable, department_id nullable, preferred_language, active, created_at.
- departments: id, organization_id, code, name, active; unique(org,code).
- routing_rules: organization_id, category, department_id, active; unique(org,category).
- tickets: id, public_id unique, citizen_id, subject, original_text, reference_id, preferred_language, detected_language, raw_translation, normalized_english, organization_candidates[], selected_organization_id, organization_id nullable, sector, primary_category, secondary_categories[], sentiment, priority, priority_reason, department_id, assigned_agent_id, status, analysis_status, review_reasons[], model_metadata, human_override_fields[], escalation_status, due_at, created_at, updated_at, resolved_at, closed_at, version.
- messages: id, ticket_id, author_id, organization_id_at_creation, original_body, translated_body, language, visibility PUBLIC/INTERNAL/CENTRAL_ONLY, created_at.
- events: id, ticket_id, actor_id, action, before, after, reason, created_at; append-only, role-filtered views.
- jobs: id, ticket_id, type, state, attempts, next_run_at, lease_until, last_error, idempotency_key unique.
- notifications: id, user_id, ticket_id, type, read_at, created_at.
- feedback: ticket_id, actor_id, field, predicted_value, corrected_value, model_version, created_at.
Indexes: citizen/date; organization/status/priority/date; organization/department/status; assigned_agent/status; escalation/due_at; messages/events ticket/date; jobs state/next_run/lease; notifications user/read. Validate all foreign IDs and same-organization relationships. Atomic claim and version checks.

## 13. REST API contract
Prefix /api/v1; pagination max 100; consistent error {code,message,details}; 401/403/404/409/422. Every endpoint checks object scope.
| Method/path | Access |
|---|---|
| POST /auth/register, /auth/login | public; citizen registration only |
| POST /auth/refresh, /auth/logout; GET /auth/me | session |
| GET /organizations/public | approved names/sectors only |
| POST /tickets; GET /tickets; GET /tickets/{id} | citizen create; scoped reads |
| POST /tickets/{id}/confirm-organization | citizen owner; validate candidate/selection |
| POST /tickets/{id}/messages | authorized public reply |
| POST /tickets/{id}/notes | scoped staff private note |
| POST /tickets/{id}/claim | eligible agent, atomic |
| PATCH /tickets/{id}/classification | scoped staff correction/version/reason |
| PATCH /tickets/{id}/status | allowed transitions |
| POST /tickets/{id}/assign | org admin within organization |
| POST /tickets/{id}/route | central admin, confirm/transfer with reason |
| POST /tickets/{id}/escalate, /reopen | owner or authorized staff |
| POST /tickets/{id}/retry-analysis | central admin; idempotent |
| POST /tickets/{id}/translate-reply | scoped staff preview |
| GET /tickets/{id}/events | role-filtered timeline |
| GET/POST/PATCH /central/organizations | central admin (PATCH /{id}) |
| GET/POST/PATCH /central/org-admins | central admin |
| GET /central/review, /central/escalations, /central/analytics, /central/audit, /central/model-metrics | central admin |
| GET/POST/PATCH /org/departments, /org/agents, /org/routing-rules | org admin scoped |
| GET /org/analytics | org admin scoped |
| GET /notifications; PATCH /notifications/{id}/read | owner |
| GET /health/live, /health/ready | no secrets |
Create payload example: {"subject":"Refund delay","complaint":"Mera refund abhi tak nahi aaya","language":"auto","organization_id":null,"reference_id":"ORD-123"}. Response 201: {"public_id":"GRV-ABC123","status":"RECEIVED","analysis_status":"PENDING"}. Never expose internal notes, hashes or unrelated citizen data.

## 14. Security and privacy
Argon2id password hashing; short-lived access tokens, rotating refresh sessions in HttpOnly SameSite cookies, Secure in HTTPS, CSRF protection for mutations, strict CORS. Rate-limit login/submission. Enforce tenant and department authorization in API/repository, not just UI. Scope analytics, search, exports, messages and notifications. Escape user content; never execute complaint text as instructions. No attachments or payment credentials in MVP. Minimize PII, avoid logging text/tokens, configurable retention and deletion/anonymization. Audit central access and transfers. Do not expose prior organization private notes after transfer. No AI-generated replies sent without approval. No automatic legal, refund or financial action.

## 15. Repository and configuration
```
grievanceiq/
  frontend/src/{pages,components,api,hooks,types}/
  backend/app/{api,core,schemas,repositories,services,nlp,worker}/
  backend/tests/
  ml/{scripts,notebooks,configs,artifacts,reports}/
  data/{raw,processed}/
  tests/e2e/
  scripts/{seed_demo.py,download_models.py}/
  docs/{architecture.md,api.md,dataset_card.md,model_card.md,progress.md}/
  docker-compose.yml
  .env.example
  .gitignore
  README.md
```
Env: MONGODB_URI, DB_NAME, JWT_SECRET, FRONTEND_ORIGIN, MODEL_DIR, NLP_DEVICE=cpu, NLP_MODE=real, HF_TOKEN optional, CENTRAL_ADMIN_EMAIL/PASSWORD, REVIEW_THRESHOLD. Explicit demo/fallback mode; no secrets in template. Gitignore data, artifacts, caches, .env, node_modules.

## 16. Milestones
1. Scaffold/auth/tenant isolation, seed fictional organizations and departments; test startup.
2. Citizen, central review, organization and agent workflow with manual routing, audit, escalation, notifications; E2E tests.
3. Integrate language detection, translation, normalization, organization linking and durable worker.
4. Verify datasets, map labels, train/evaluate classifiers and urgency/sentiment, integrate actual artifacts.
5. Analytics, feedback, reply translation, optional duplicates/topic discovery; UI polish.
6. Security and integration tests, reproducible setup, model cards and final demo. Report blockers; fallback-only is not full completion.

## 17. Acceptance tests
- Citizen A cannot access citizen B ticket; organization A cannot access B tickets, search, metrics, notes or notifications; agent cannot access other department; public signup cannot create staff.
- Hindi/Kannada/Tamil/Telugu complaints preserve original and meaning or flag; English bypasses translation; Hinglish uncertain cases review.
- Organization aliases link to registry; unknown/multiple/conflicting organization goes central review; no external dispatch. Sector-specific category routes correct department. Secondary issues visible; low confidence review.
- Amounts, IDs and negation preserved or flagged. Human corrections survive retries. Missing model produces explicit failure, not invented prediction.
- Transfer revokes old organization access and hides its private notes from new organization; audit retained centrally.
- Concurrent claim exactly one winner; invalid transitions rejected; citizen sees only public messages. Escalation and SLA worker tested with controlled clock.
- Worker crash leaves ticket persisted; bounded retries and idempotency. Central manual routing works without models.
- End-to-end citizen → central review/confirmed routing → organization agent → reply → resolution → citizen confirmation/reopen. Dashboard counts match database.
- Responsive UI, accessibility labels, no inert primary controls; run browser tests. README exact verified commands for venv, npm, MongoDB, model access, training, seeding, worker/API/web, Docker and tests. Include Mac Apple Silicon troubleshooting and Colab export.
- Deliver source, reproducible scripts, actual metrics, dataset/model cards, API docs, demo guide and known limitations. Report which commands/tests actually ran.

## 18. Demonstration scenario
Citizen submits: “Maine ShopKart se phone order kiya tha lekin damaged product mila aur refund bhi nahi aaya.” Expected illustrative output: Hinglish; “I ordered a phone from ShopKart, but received a damaged product and have not received a refund.” Organization ShopKart, e-commerce, primary DAMAGED_PRODUCT, secondary REFUND_DELAY, negative sentiment, urgency according to validated policy (high may be suggested, not guaranteed), Returns & Refunds. Confirm organization, show ticket ID and timeline. Login as ShopKart agent, claim, review and reply, resolve; citizen views translated reply. Submit Kannada telecom complaint to ConnectTel and demonstrate tenant isolation. Submit ambiguous complaint to central review. Show SLA escalation and actual evaluation dashboard. These are test expectations, not measured model predictions.

## 19. Scope decisions and limitations
Fictional central authority and organizations, four sectors, five native-script languages plus experimental Hinglish, React/FastAPI/MongoDB, CPU inference and optional Colab are chosen implementation defaults. Dataset/model links are candidates from earlier research, not newly downloaded or tested. Synthetic data may not generalize; multi-label and entity-linking annotations may require manual creation. No guaranteed accuracy, translation fidelity, free GPU availability or real company integration. Real deployment requires authorized integrations, legal/privacy review, representative data and operational security. Do not represent prototype as official government service.
