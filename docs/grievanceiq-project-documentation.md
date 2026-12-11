# GrievanceIQ

## Multilingual Consumer Grievance Management System

**Academic Project Documentation**

---

## 1. Abstract

GrievanceIQ is a multilingual consumer grievance management system designed to receive complaints, detect their language, translate text into English, identify organizations and issue categories, assign priority, route complaints to responsible departments, and provide role-based tracking through central authority, organization, and agent workspaces.

The system combines modern web technologies with language detection, neural machine translation, machine-learning classification, named-entity recognition, sentiment analysis, and semantic duplicate detection. It uses a human-in-the-loop design: NLP provides recommendations and structured evidence, while central reviewers and organization staff make or confirm final routing decisions.

The main goal is to reduce delays and inconsistency caused by manual grievance triage while preserving original multilingual text and auditability.

---

## 2. Problem Statement

Consumers frequently submit grievances in English, Hindi, Kannada, Tamil, Telugu, Hinglish, or informal mixed-language text. Manual handling creates several problems:

- Time-consuming classification and routing
- Difficulty understanding regional-language complaints
- Incorrect organization or department selection
- Inconsistent priority assignment
- Limited tracking across citizen, organization, and central staff
- Duplicate complaints and repeated work
- Poor access control and weak audit trails
- Loss of the original text when staff translate it informally

A traditional complaint system also cannot reliably determine whether text is in English or Hindi, whether it concerns a damaged product or internet outage, or which organization is mentioned.

## 3. Proposed Solution

GrievanceIQ provides a complete complaint-processing workflow:

1. A citizen submits a complaint and preferred language.
2. The original text is preserved in MongoDB.
3. The API creates a durable analysis job.
4. A separate worker performs NLP processing.
5. Language, translation, organization, category, sentiment, priority, entities, and duplicates are analyzed.
6. High-confidence cases can be automatically routed to an organization and department.
7. Ambiguous cases are sent to central review.
8. Human staff review, update, route, transfer, and resolve complaints.
9. Citizens track public replies and status while private notes remain staff-only.
10. Administrative actions remain available in an audit log.

---

## 4. Objectives

- Build a multilingual complaint submission interface.
- Preserve original complaint text.
- Detect and translate supported languages.
- Identify referenced organizations and aliases.
- Predict issue category and priority.
- Route complaints to the correct department.
- Implement citizen, central, organization, and agent roles.
- Provide SLA, escalation, notification, and audit capabilities.
- Prevent unauthorized cross-citizen or cross-organization access.
- Keep uncertain AI decisions under human review.

---

## 5. Scope

### Included

- User registration and login
- Multilingual complaint submission
- Ticket tracking and progress display
- NLP analysis and model metadata
- Organization and department routing
- Agent claim and assignment workflows
- Private notes and public replies
- Resolution and citizen confirmation
- Escalation and reopening
- Organization transfer
- Audit events
- SVM and optional neural issue classification
- SVM urgency classification

### Not Included

- Physical payment or refund processing
- Real SMS or telephone integration
- Live external organization systems
- Fully autonomous final decision-making
- Storage or processing of sensitive payment credentials
- Guaranteed support for every world language

---

## 6. Roles and Use Cases

| Role | Responsibilities |
|---|---|
| Citizen | Submit grievances, track status, read public replies, confirm resolution, reopen cases, and request escalation |
| Central administrator | Review ambiguous tickets, route or transfer organizations, manage organizations and staff, clear escalations, retry NLP, and audit decisions |
| Organization administrator | Manage departments, agents, routing rules, organization tickets, assignments, and department movement |
| Organization agent | Claim eligible tickets, add private notes, send public replies, correct classification, process escalations, and resolve complaints |

---

## 7. System Architecture

```text
+------------------+
| Citizen Browser  |
+--------+---------+
         |
         v
+------------------+       +----------------------+
| React Frontend   |<----->| FastAPI REST API     |
+--------+---------+       +----------+-----------+
         |                            |
         |                    +-------v--------+
         |                    | MongoDB        |
         |                    | Tickets, users |
         |                    | jobs, sessions |
         |                    +-------+--------+
         |                            |
         |                    +-------v--------+
         +--------------------| Background     |
                              | Worker         |
                              +-------+--------+
                                      |
                              +-------v--------+
                              | NLP and ML     |
                              | detector       |
                              | translator     |
                              | SVM/ONNX       |
                              | embeddings     |
                              +----------------+
```

### Submission Path

1. The frontend sends complaint data to `/api/v1/tickets`.
2. FastAPI validates the request and creates a ticket.
3. MongoDB stores the original text and ticket state.
4. The ticket receives a public ID and queued analysis job.
5. The API immediately responds; the user does not wait for slow model processing.

### Analysis Path

1. The worker claims a queued job with a lease and token.
2. The worker invokes the analyzer.
3. Models detect and translate text.
4. Organization, category, sentiment, priority, entities, and duplicates are calculated.
5. The worker atomically updates the ticket.
6. Ticket status and notifications are generated.

---

## 8. Technology Stack

### Frontend

- React 19
- TypeScript
- Vite 6
- React Router 7
- TanStack React Query
- Recharts
- Tailwind CSS
- Lucide React
- Vitest
- Playwright

### Backend

- Python 3.11
- FastAPI
- Uvicorn
- Pydantic
- PyMongo
- MongoDB
- PyJWT
- Argon2

### NLP and Machine Learning

- Lingua language detector
- Unicode script detection
- NLLB-200 CTranslate2 int8 translation
- TF-IDF and linear SVM
- ONNX sentiment model
- ONNX named-entity recognition model
- MiniLM sentence embeddings
- Sentence Transformers
- Hugging Face Transformers
- PyTorch
- ONNX Runtime
- CTranslate2
- Optional BiLSTM or DistilBERT issue classifier

---

## 9. NLP Pipeline

```text
Original complaint
       |
       v
Unicode normalization
       |
       v
Language detection
       |
       v
Hinglish handling or neural translation
       |
       v
Clean standardized English text
       |
       v
Organization alias matching
       |
       v
Sector issue classifier
       |
       v
Sentiment and urgency classifiers
       |
       v
NER and duplicate analysis
       |
       v
Human review or routed result
```

---

## 10. Text Normalization

The first step normalizes Unicode and whitespace. It:

- Applies Unicode NFC normalization
- Removes accidental extra line breaks
- Collapses repeated whitespace
- Preserves original complaint text separately
- Prevents separate representations of the same character sequence

Normalization does not silently replace the source complaint.

## 11. Language Detection

### Supported Languages

- English
- Hindi
- Kannada
- Tamil
- Telugu
- Hinglish
- Automatic detection

### Detection Methods

1. User-selected language receives highest confidence.
2. Unicode scripts detect Kannada, Tamil, and Telugu text.
3. Lingua detects common languages and returns confidence.
4. Romanized Hindi hints identify Hinglish patterns.
5. Mixed scripts or unsupported text produce an uncertain result.

Example:

```text
मेरा ShopKart फोन नहीं आया
```

The detected language is Hindi, while `ShopKart` is preserved as an organization alias.

## 12. Machine Translation

GrievanceIQ uses the NLLB-200 distilled 600-million-parameter model through CTranslate2 int8 runtime.

### Translation Process

1. Split text into safe chunks.
2. Identify source language code.
3. Select English as target language.
4. Tokenize text.
5. Run CTranslate2 translation.
6. Decode generated tokens.
7. Join translated chunks.
8. Correct known apostrophe spacing.
9. Store raw and normalized English values.

Example:

```text
मेरा ShopKart फोन नहीं आया और मुझे refund चाहिए
```

produces:

```text
My ShopKart phone didn't come and I need a refund
```

### Design Advantage

Translation runs locally on CPU. It does not require complaint text to leave the application server.

## 13. Hinglish Handling

Hinglish is experimentally detected from Romanized Hindi patterns.

Examples include words such:

- `mera`
- `meri`
- `mujhe`
- `nahi`
- `abhi`
- `aaya`

Because Hinglish is ambiguous, it is transliterated or translated through the fallback review path and marked as experimental.

## 14. Organization Linking

The system compares complaint text against:

- Registered organization names
- Organization aliases
- English, Hindi, and regional-script aliases
- Hyphenated variants
- Compact variants
- Named organizations detected by NER
- Fuzzy character similarity

Examples:

| Input | Linked Organization |
|---|---|
| ShopKart | ShopKart |
| Shop-Kart | ShopKart |
| Nova Bank | NovaBank |
| Quick-Buy | QuickBuy |
| शॉपकार्ट | ShopKart |

Exact alias matches receive score `1.0`. Fuzzy matches receive review-only status.

## 15. Sector and Category Classification

Each organization belongs to a sector:

- E-commerce
- Banking
- Telecom
- Utilities

The issue classifier uses sector-specific TF-IDF features and calibrated linear SVM models.

### E-Commerce Categories

- Damaged Product
- Wrong Product
- Refund Delay
- Return Request
- Delivery Delay
- Missing Order
- Payment Failure
- Duplicate Charge
- Other

### Banking Categories

- Failed Transfer
- Unauthorized Transaction
- ATM Failure
- Account Access
- Card Issue
- Other

### Telecom Categories

- Network Issue
- Internet Outage
- Recharge Failure
- Billing Issue
- Other

### Utilities Categories

- Power Outage
- Service Interruption
- Billing Issue
- Other

## 16. Sentiment Analysis

A local ONNX sentiment model analyzes translated complaint text and assigns:

- Positive
- Neutral
- Negative

Sentiment is a supporting signal. It is not the final legal or operational decision.

## 17. Priority Classification

Priority values are:

- Low
- Medium
- High

Priority is generated using an urgency SVM calibrated by held-out data.

Safety patterns can force high priority, including:

- Unauthorized transaction
- Electric shock
- Sparking wire
- Gas leak

A low-confidence result creates a manual review reason.

## 18. Named Entity Recognition

NER extracts organization entities and attributes. The system separately identifies:

- Amounts
- Dates
- References
- Order identifiers
- Organization entities

References are only extracted when a complaint clearly provides an order, reference, or tracking indicator. This prevents ordinary words from becoming false reference IDs.

## 19. Semantic Duplicate Detection

MiniLM embeddings convert complaint text into vector representations.

### Process

1. Encode current complaint text.
2. Encode recent normalized complaints.
3. Calculate vector similarity.
4. Return duplicates above threshold.
5. Display potentially related ticket IDs.

This finds meaning-related complaints rather than only exact keyword matches.

## 20. Human-in-the-Loop Review

NLP cannot silently force every decision.

Central review is triggered by:

- Multiple organization candidates
- Unknown organization
- Low-confidence category prediction
- Low-confidence priority prediction
- Uncertain language
- Unsupported language
- Translation failure
- Missing routing rule
- Category `OTHER`
- Conflicting organization selection
- Translation fact mismatch

Human staff can correct category and priority, route to a department, or transfer the ticket.

## 21. Ticket Lifecycle

```text
RECEIVED
   |
   v
CENTRAL_REVIEW
   |
   v
OPEN
   |
   v
IN_PROGRESS
   |
   v
RESOLVED
   |
   v
CLOSED
```

Additional states:

- Waiting for citizen
- Escalation requested
- Escalation under review
- Escalation cleared or overdue

---

## 22. Complaint Status and SLA

When a ticket is routed, the system assigns:

- Organization
- Department
- Priority
- Due date
- SLA deadline
- Assigned department rule

SLA deadlines are based on organization priority values:

- High priority: shorter deadline
- Medium priority: intermediate deadline
- Low priority: longer deadline

---

## 23. Authentication and Authorization

### Authentication

- Argon2 password hashing
- JWT access tokens
- Refresh cookies
- CSRF token verification
- Seven-day session refresh limit
- Fifteen-minute access-token lifetime

### Authorization

- Citizens see only their own complaints.
- Organization staff see only their organization tickets.
- Agents see assigned or eligible-department tickets.
- Central administrators see all tickets.
- Private notes are not returned to citizens.
- Unauthorized IDs return `Ticket not found`.

---

## 24. Security Measures

- Origin allowlist
- CORS restrictions
- CSRF protection
- Secure cookies where configured
- Password hashing with Argon2
- JWT audience and signature validation
- Session token hash storage
- Account suspension checks
- Versioned updates
- Audit events
- Rate limiting
- Cache-control and content-type headers

---

## 25. Database Design

MongoDB collections include:

- `users`
- `organizations`
- `departments`
- `routing_rules`
- `tickets`
- `jobs`
- `messages`
- `events`
- `notifications`
- `sessions`
- `rate_limits`
- `reply_previews`

### Important Ticket Fields

- Public ticket ID
- Citizen ID
- Subject
- Original text
- Preferred language
- Detected language
- Raw translation
- Standardized English
- Organization candidate
- Selected organization
- Sector
- Category
- Sentiment
- Priority
- Priority reason
- Department
- Assigned agent
- Status
- Escalation status
- SLA due date
- Analysis status
- Analysis metadata
- Version

---

## 26. Complete API Areas

### Authentication

- Register citizen
- Login
- Refresh session
- Logout
- Update profile
- Retrieve current user

### Tickets

- Submit complaint
- List authorized tickets
- View ticket
- Route ticket
- Claim ticket
- Assign agent
- Move department
- Change status
- Correct classification
- Reopen ticket
- Escalate ticket
- Retry analysis
- Preview reply translation

### Administration

- Organization directory
- Organization administrators
- Departments
- Agents
- Routing rules
- Notifications
- Analytics
- Audit log
- Model metrics

---

## 27. Frontend User Experience

### Citizen Workspace

- Overview and statistics
- Complaint submission
- Language selection
- Live text preview
- Complaint list and search
- Ticket detail
- Translation display
- Progress timeline
- Public replies
- Resolution confirmation

### Central Workspace

- Overview analytics
- Central review queue
- Organization management
- Staff management
- Escalations
- Model evaluation
- Audit log
- Routing and transfer controls

### Organization Workspace

- Organization overview
- Ticket queue
- Departments
- Agents
- Routing rules
- Escalations

### Agent Workspace

- Assigned and eligible complaints
- Claim action
- Private notes
- Public replies
- Classification correction
- Status updates
- Resolution

---

## 28. Testing Strategy

### Backend Tests

- Citizen and central login
- Access isolation
- Ticket creation
- NLP retries
- Routing
- Transfer
- SLA and overdue processing
- Escalation
- Agent claim and resolution
- Private/public message filtering
- Organization department movement
- Security and validation
- Organization linking
- Unicode handling
- Real artifact classification

### Frontend Tests

- State label formatting
- Role route mapping
- Fallback category values

### Browser Tests

- Mobile citizen submission
- Central routing
- Tenant isolation
- Agent claim
- Private note
- Public reply
- Resolution
- Citizen confirmation

---

## 29. Demonstration Procedure

### Preparation

1. Start MongoDB.
2. Start the FastAPI API.
3. Start the NLP worker.
4. Start the Vite frontend.
5. Open separate Incognito windows or Chrome profiles.
6. Verify the health endpoint.

### Citizen Window

Sign in as `citizen@example.com`.

Submit:

```text
मेरा ShopKart फोन नहीं आया और मुझे refund चाहिए
```

Explain the detected language, English translation, organization candidate, category, and progress panel.

### Central Window

Sign in as `central@example.com`.

Open Central Review, route to ShopKart, choose the category and priority, enter a routing reason, and verify the SLA.

### Agent Window

Sign in as `shopkart.agent@example.com`.

Claim the ticket, add a private note, send a public reply, and resolve it.

### Citizen Window Again

Confirm the public reply is visible and private note is hidden, then confirm resolution.

### Isolation Test

Sign in as `citizen2@example.com` and verify the ticket is not visible.

Sign in as `connecttel.admin@example.com` and verify the ShopKart ticket is not visible.

### Transfer Test

As central admin, reopen or route the ticket to ConnectTel and verify:

- ShopKart loses access
- ConnectTel gains access
- The audit log records transfer

---

## 30. Viva Questions and Answers

### What is the project title?

GrievanceIQ: A Multilingual Consumer Grievance Management System.

### Which NLP tasks are used?

Language detection, machine translation, text preprocessing, organization recognition, category classification, sentiment analysis, priority detection, named entity recognition, and semantic duplicate detection.

### Why is translation necessary?

It gives central and organization systems a common English representation for model analysis and classification.

### Does the system store the original language?

Yes. Original text and preferred language are stored separately from translation and English-normalized text.

### Does NLP make final decisions?

No. High-confidence predictions can route automatically, but uncertain predictions or conflicting evidence require central review.

### Why is there a worker?

Translation and machine-learning analysis can be slow. The worker prevents submission requests from waiting for model processing and allows retry recovery.

### Why use MongoDB?

MongoDB stores changing document structures and ticket audit data effectively, with separate collections for users, tickets, jobs, messages, events, sessions, and notifications.

### How does the system prevent unauthorized access?

It uses role-based access checks and scope filters. Citizen, organization, agent, and central roles receive different ticket visibility.

### How are private messages protected?

Messages include a visibility field and backend filtering. Staff-only messages are not included in citizen queries.

### What is a confidence threshold?

It is the minimum model score considered reliable enough for automatic prediction. Lower scores trigger human review.

### What are main limitations?

- Hinglish remains experimental.
- Translation quality varies with dialect and informal spelling.
- Synthetic training data may not represent every real complaint.
- Rare categories may receive low confidence.
- Organization names with no alias can remain unlinked.
- Browser speech recognition is not yet a core feature.

---

## 31. Future Enhancements

- Browser or offline voice-to-text
- Complaint summarization
- Hindi and Hinglish normalization
- Semantically searchable complaint archive
- Automatic reply drafting
- Additional regional languages
- Topic modeling
- Real-time notification delivery
- Mobile application
- Multi-worker horizontal scaling
- Department load balancing
- Fine-tuned DistilBERT deployment
- Human-feedback retraining pipeline
- Image or PDF complaint attachments
- External organization API integration

---

## 32. Conclusion

GrievanceIQ demonstrates how NLP can improve consumer grievance handling rather than replace human judgment. It combines language detection, neural translation, organization linking, model-based category and priority prediction, sentiment analysis, duplicate detection, role-based access control, and a complete complaint lifecycle.

The project is suitable for demonstrating NLP concepts, machine-learning integration, REST backend architecture, database design, asynchronous processing, security, and human-in-the-loop AI behavior.
